"""How much one person can keep on the server, and what someone who sees only some titles can learn of the others."""
import hashlib
import io
import json
import os
import socket
import sqlite3
import subprocess
import threading
import time

import pytest
from epubs import book, epub
from fastapi.testclient import TestClient
from helpers import NEW, comic, give, make_comic, person, rows, send, sign_in, stored_rar
from PIL import Image

from panelglide import archive, contents, fetch, guard, people, store as stored
from panelglide.access import file_name
from panelglide.archive import ArchiveError, list_pages
from panelglide.exports import plain
from panelglide.guard import network
from panelglide.koreader import comic_of
from panelglide.log import one_line
from panelglide.scan import scan
from panelglide.store import Store
from panelglide.web import create_app

GOOD = "Good, Vol. 1"


def add(client, name, **profile):
    return client.post("/api/users", json={"name": name, "password": NEW, "tag_access": "all", **profile}).json()["id"]


def as_user(client, name, address="testclient"):
    c = TestClient(client.app, client=(address, 5000))
    assert sign_in(c, NEW, name) == 200
    return c


# --- files ---

def test_an_archive_with_too_many_pages(tmp_path, monkeypatch):
    make_comic(tmp_path / "x.cbz", pages=3)
    stored_rar(tmp_path / "x.cbr", {f"{n}.jpg": b"x" for n in range(3)})
    assert len(list_pages(tmp_path / "x.cbz")) == len(list_pages(tmp_path / "x.cbr")) == 3
    monkeypatch.setattr(archive, "MOST_PAGES", 2)
    for name in ("x.cbz", "x.cbr"):
        with pytest.raises(ArchiveError, match="more than 2 pages"):
            list_pages(tmp_path / name)


def test_a_rar_with_a_list_that_is_too_long(tmp_path, monkeypatch):
    stored_rar(tmp_path / "x.cbr", {f"{n}.jpg": b"x" for n in range(30)})
    monkeypatch.setattr(archive, "MAX_LIST", 1000)
    with pytest.raises(ArchiveError, match="too many files"):
        list_pages(tmp_path / "x.cbr")


@pytest.mark.skipif(os.name != "posix", reason="only Linux has this limit")
def test_unpacking_has_a_limit_on_memory(tmp_path, monkeypatch):
    started = []
    real = subprocess.Popen
    monkeypatch.setattr(archive.subprocess, "Popen", lambda args, **more: started.append(args) or real(args, **more))
    stored_rar(tmp_path / "x.cbr", {"0.jpg": b"x"})
    assert list_pages(tmp_path / "x.cbr") == ["0.jpg"] and "ulimit -v" in started[0][2]


def test_a_name_makes_no_line_of_its_own_in_the_log():
    assert one_line("a\nscan: fine\x1b[2J\u2028b é") == "a\\nscan: fine\\x1b[2J\\u2028b é"


# --- what one person can keep ---

def test_bookmarks(client, store, library, monkeypatch):
    sign_in(client)
    key = rows(store)[GOOD]["id"]
    mark = lambda page, note="": client.put(f"/api/comics/{key}/bookmarks/{page}/0", json={"note": note}).status_code
    monkeypatch.setattr(stored, "MOST_BOOKMARKS", 2)
    assert [mark(0), mark(1), mark(2), mark(1, "again")] == [204, 204, 422, 204]
    monkeypatch.setattr(stored, "MOST_BOOKMARKS", 9)
    monkeypatch.setattr(stored, "MOST_BOOKMARKS_IN_ALL", 2)
    assert mark(2) == 422


def test_collections_and_what_is_missing_in_them(client, monkeypatch):
    sign_in(client)
    new = lambda name: client.post("/api/collections", json={"name": name}).status_code
    gaps = [{"comic": None, "series": "Saga", "number": str(n), "volume": "", "year": ""} for n in range(3)]
    monkeypatch.setattr(stored, "MOST_GAPS", 2)
    with pytest.raises(ValueError, match="too many titles"):
        client.app.state.lookup.store.import_collection({"id": "admin"}, "List", gaps)
    monkeypatch.setattr(stored, "MOST_COLLECTIONS", 2)
    assert [new("One"), new("Two"), new("Three")] == [200, 200, 409]


def test_reading_reports_and_finishes(client, store, monkeypatch):
    key = rows(store)[GOOD]["id"]
    monkeypatch.setattr(stored, "MOST_COUNTED", 5)
    monkeypatch.setattr(stored, "MOST_FINISHES", 3)
    for n in range(9):
        store.add_reading("admin", key, 1, 1, None, f"report-{n}")
        store.set_finished("admin", key, True, 0)
        store.set_finished("admin", key, False, 0)
        time.sleep(.002)
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM counted").fetchone()[0] <= 6
        assert db.execute("SELECT count(*) FROM finishes").fetchone()[0] <= 3
        assert db.execute("SELECT 1 FROM counted WHERE id='report-8'").fetchone()


def test_sessions(client, store, monkeypatch):
    monkeypatch.setattr(guard, "MOST_SESSIONS", 3)
    devices = [TestClient(client.app) for _ in range(5)]
    for d in devices:
        assert sign_in(d) == 200
        time.sleep(.002)
    assert [d.get("/api/me").status_code for d in devices] == [401, 401, 200, 200, 200]


def test_right_passwords_are_counted_too(client, monkeypatch):
    monkeypatch.setattr(guard, "OFTEN", 3)
    assert [sign_in(client) for _ in range(4)] == [200, 200, 200, 429]


def test_guesses_for_one_name_from_everywhere(client, monkeypatch):
    monkeypatch.setattr(guard, "FOR_NAME", 4)
    home = TestClient(client.app, client=("10.0.0.1", 1))
    assert sign_in(home) == 200
    others = [TestClient(client.app, client=(f"203.0.113.{n}", 1)) for n in range(6)]
    monkeypatch.setattr(guard, "FOR_NAME_AT_ALL", 5)
    assert [sign_in(o, "wrong") for o in others] == [401] * 5 + [429]
    assert sign_in(others[5]) == 429 and sign_in(home) == 200       # who signed in there before still can


def test_where_a_password_was_right_is_known_after_a_restart(client, store, library, monkeypatch):
    monkeypatch.setattr(guard, "FOR_NAME", 2)
    monkeypatch.setattr(guard, "FOR_NAME_AT_ALL", 2)
    assert sign_in(client) == 200
    again = create_app(store, library.parent, "secret")
    home, *others = [TestClient(again, client=(name, 1)) for name in ("testclient", "203.0.113.1", "203.0.113.2", "203.0.113.3")]
    assert [sign_in(o, "wrong") for o in others] == [401, 401, 429] and sign_in(home) == 200


def test_those_places_follow_a_new_name_and_go_with_the_user(client, store):
    sign_in(client)
    key = add(client, "Ann")
    as_user(client, "Ann")

    def places():
        with store.db() as db:
            return [r[0] for r in db.execute("SELECT name FROM places WHERE name<>'admin'")]
    assert places() == ["ann"]
    assert client.put(f"/api/users/{key}", json={"name": "Zoë"}).status_code == 204 and places() == ["zoë"]
    assert client.delete(f"/api/users/{key}").status_code == 204 and places() == []


def test_addresses_of_one_home_count_as_one():
    assert network("2001:db8:1:2::1") == network("2001:db8:1:2:ffff::9") != network("2001:db8:1:3::1")
    assert network("::ffff:192.0.2.1") == network("192.0.2.1") == "192.0.2.1" and network("testclient") == "testclient"


def test_many_searches_for_authors_at_once(store):
    looked, go = threading.Barrier(people.ASKING + 1), threading.Event()

    def slow(*args, **more):
        looked.wait(10)
        go.wait(10)
        return b"{}", ""
    one = people.People(store, get=slow, wait=0)
    one._look = lambda name, titles: slow() and []
    one.turn(True)
    threads = [threading.Thread(target=one.search, args=({"id": "admin"}, "A")) for _ in range(people.ASKING)]
    for t in threads:
        t.start()
    looked.wait(10)
    with pytest.raises(people.Busy):
        one.search({"id": "admin"}, "A")
    go.set()
    for t in threads:
        t.join(10)
    one._look = lambda name, titles: []
    assert one.search({"id": "admin"}, "A") == []


# --- requests of other sites, and what stays in the browser ---

@pytest.mark.parametrize("headers, status", [
    ({"Sec-Fetch-Site": "same-site"}, 403), ({"Sec-Fetch-Site": "cross-site"}, 403), ({"Origin": "http://testserver:9000"}, 403), ({"Origin": "null"}, 403),
    ({"Sec-Fetch-Site": "same-origin"}, 204), ({"Origin": "http://testserver"}, 204), ({}, 204)])
def test_a_page_of_another_app_on_this_server(client, headers, status):
    sign_in(client)
    assert client.put("/api/me/preferences", json={"near_end": True}, headers=headers).status_code == status
    assert client.get("/api/me", headers=headers).status_code == 200


def test_the_app_itself_behind_a_proxy_that_changes_the_host(client):
    sign_in(client)
    assert client.put("/api/me/preferences", json={"near_end": True}, headers={"Origin": "https://comics.example", "PanelGlide-User": "admin"}).status_code == 204


def test_what_was_loaded_goes_when_signing_out(client, store):
    sign_in(client)
    assert "Cookie" in client.get(f"/api/comics/{rows(store)[GOOD]['id']}/cover").headers["Vary"]
    assert client.post("/api/logout").headers["Clear-Site-Data"] == '"cache"'


@pytest.mark.parametrize("change", [{"disabled": True}, {"edit": False}, {"tag_access": "only"}])
def test_a_cover_that_arrives_after_the_right_to_send_it_is_gone(client, store, change):
    sign_in(client)
    key, comic_id = add(client, "Ann", edit=True), rows(store)[GOOD]["id"]
    ann = as_user(client, "Ann")
    out = io.BytesIO()
    Image.new("RGB", (30, 40), "red").save(out, "JPEG")

    def slowly():
        yield out.getvalue()[:100]
        assert client.put(f"/api/users/{key}", json=change).status_code == 204
        yield out.getvalue()[100:]
    assert ann.put(f"/api/comics/{comic_id}/cover", content=slowly()).status_code in (401, 403, 404)
    assert not store.comic(comic_id)["own_cover"]


# --- titles that someone does not see ---

def test_the_number_of_an_upload_tells_only_who_sees_all(client):
    every = {"admin": 0, "all_libraries": 1, "tag_access": "all", "age_limit": None}
    ann, bob, admin = {"id": "ann", **every, "age_limit": 13}, {"id": "bob", **every}, {"id": "admin"}
    sent, found = {"path": "Saga (2)/Saga 1 (2).cbz", "uploaded": 1}, {"path": "Saga 1 (2).cbz", "uploaded": 0}
    assert file_name({"path": "Saga (2012)/Batman (1989).cbz", "uploaded": 1}, ann) == "Batman (1989).cbz"
    assert file_name(sent, ann) == "Saga 1.cbz" and file_name(sent, admin) == file_name(sent, bob) == file_name(found, ann) == "Saga 1 (2).cbz"


def test_a_download_does_not_tell_of_another_file_of_that_name(uploads_client):
    admin = uploads_client
    assert send(admin, "Night.cbz", comic(5)).status_code == 200
    ann = person(admin, download=True, edit=True, age_limit=13, unrated=True)
    assert admin.put("/api/ages", json={"comics": [c["id"] for c in admin.get("/api/comics").json()], "age": 18}).status_code == 204
    key = send(ann, "Night.cbz", comic(6)).json()["id"]
    said = ann.get(f"/api/comics/{key}/file").headers["Content-Disposition"]
    listed = ann.get(f"/api/comics/{key}/files").json()
    assert "(2)" not in said and "2" not in "".join(f["name"] for f in listed["files"]) and "(2)" not in listed["folder"]
    assert "%282%29" not in said and any("(2)" in f["name"] for f in admin.get(f"/api/comics/{key}/files").json()["files"])


def test_koreader_finds_a_file_by_the_name_it_was_downloaded_with(uploads_client, store):
    admin = uploads_client
    send(admin, "Night.cbz", comic(5))
    ann = person(admin, age_limit=13, unrated=True)
    assert admin.put("/api/ages", json={"comics": [c["id"] for c in admin.get("/api/comics").json()], "age": 18}).status_code == 204
    key = send(ann, "Night.cbz", comic(6)).json()["id"]
    me = next(u for u in store.users() if u["id"] == ann.id)
    of = lambda user, name: comic_of(store, user, hashlib.md5(name.encode()).hexdigest())
    assert of(me, "Night.cbz")["id"] == key and of(me, "Night (2).cbz") is None      # which would tell that there is another
    assert of(next(u for u in store.users() if u["id"] == "admin"), "Night (2).cbz")["id"] == key


def test_an_epub_beside_a_comic_that_is_a_title_of_its_own(client, store, library):
    make_comic(library / "C" / "Night.cbz")
    book(library / "C" / "Night.epub", metadata="<dc:title>Hidden night</dc:title>")
    scan(store, library.parent)
    sign_in(client)
    key = next(r["id"] for r in rows(store).values() if r["path"] == "C/Night.cbz")
    assert [f["name"] for f in client.get(f"/api/comics/{key}/files").json()["files"]] == ["Night.cbz"]


def test_a_filter_does_not_tell_the_new_name_of_an_author_one_does_not_see(client, store, kid):
    view = lambda name: {"filters": [{"kind": "author", "value": name}], "sort": "title", "descending": False, "grouped": False}
    author = client.get("/api/comics").json()[0]["authors"][0]
    assert client.post("/api/filters", json={"name": "Mine", "library": "main", "home": False, "view": view(author)}).status_code == 200
    with store.db() as db:      # as if it was saved while the library was open to them
        db.execute("CREATE TEMP TABLE one AS SELECT * FROM saved_filters WHERE user_id='admin'")
        db.execute("UPDATE one SET id='theirs', user_id=?", (kid.id,))
        db.execute("INSERT INTO saved_filters SELECT * FROM one")
    assert client.put("/api/names/authors", json={"name": author, "now": "Someone Else"}).status_code == 204
    with store.db() as db:
        values = {r["user_id"]: json.loads(r["view"])["filters"][0]["value"] for r in db.execute("SELECT user_id, view FROM saved_filters")}
    assert values == {"admin": "Someone Else", kid.id: author}


def test_an_author_that_someone_typed_shows_nothing_of_the_real_one(client, store, kid):
    good, other = (r["id"] for r in (rows(store)[GOOD], next(r for t, r in rows(store).items() if t != GOOD)))
    client.put(f"/api/comics/{other}/details", json={"authors": ["Hidden Name"]})
    client.put("/api/author", params={"name": "Hidden Name"}, json={"text": "A secret", "years": "", "words": None, "found": None, "photo": "keep"})
    assert client.get("/api/author", params={"name": "Hidden Name"}).json()["text"] == "A secret"
    client.put(f"/api/users/{kid.id}", json={"edit": True})
    give(client, kid, good)
    assert [c["id"] for c in kid.get("/api/comics").json()] == [good]
    own = kid.get("/api/comics").json()[0]["authors"][0]
    write = lambda name: kid.put("/api/author", params={"name": name}, json={"text": "Mine", "years": "", "words": None, "found": None, "photo": "keep"}).status_code
    assert write(own) == 204
    assert kid.put(f"/api/comics/{good}/details", json={"authors": ["Hidden Name"]}).status_code == 204
    about = kid.get("/api/author", params={"name": "Hidden Name"})
    assert about.status_code == 200 and about.json()["text"] == "" and write("Hidden Name") == 403
    assert client.get("/api/author", params={"name": "Hidden Name"}).json()["text"] == "A secret"


def test_the_chapters_of_a_copy_are_its_own(store):
    one, two = {"id": "a", "fingerprint": "f"}, {"id": "b", "fingerprint": "f"}
    store.keep_contents(one, [{"title": "1"}])
    assert store.made_contents(two) is None
    store.keep_contents(two, [])
    assert store.made_contents(one) == [{"title": "1"}]
    assert store.made_contents({**one, "fingerprint": "g"}) is None


def test_who_may_see_a_library_that_comes_back_is_chosen_again(client, store):
    sign_in(client)
    key = add(client, "Ann", libraries=["main"], all_libraries=False)
    ann = as_user(client, "Ann")
    assert ann.get("/api/comics").json()
    client.delete("/api/libraries/main")
    client.put(f"/api/users/{key}", json={"libraries": ["main"], "all_libraries": False})        # as a form that was open sends it
    store.name_library("Comics", folder="comics")
    assert ann.get("/api/comics").json() == [] and client.get("/api/comics").json()


# --- the rest ---

@pytest.mark.parametrize("before", [35, 36])
def test_the_copy_before_an_update_signs_nobody_in(tmp_path, before):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("INSERT INTO sessions (token, user_id, expires) VALUES ('a-token-to-look-for', 'admin', 9e12)")
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        db.execute("ALTER TABLE users DROP COLUMN admin")
        db.execute("ALTER TABLE keys DROP COLUMN admin")
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute(f"PRAGMA user_version={before}")
        db.execute("DROP TABLE made_contents")
        db.execute("CREATE TABLE made_contents (fingerprint TEXT PRIMARY KEY, entries TEXT NOT NULL)")
        db.execute("INSERT INTO made_contents VALUES ('f', '[1]')")
        db.execute("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, authors, series, added) VALUES ('a', 'main', 'a.epub', 1, 1, 'f', 'A', '[]', '', 1)")
    db.close()
    after = Store(tmp_path)
    copy, = tmp_path.glob("panelglide-before-v*.db")
    db = sqlite3.connect(copy)
    assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0 and b"a-token-to-look-for" not in copy.read_bytes()
    db.close()
    with after.db() as now:
        assert now.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1
    assert after.made_contents({"id": "a", "fingerprint": "f"}) == [1]


@pytest.mark.parametrize("value", ['x;"=1+1', 'x;" =1+1', '"=1+1', "x;=1"])
def test_a_quote_before_a_formula(value):
    assert "'" in plain(value) and plain('He said "yes"; fine') == 'He said "yes"; fine'


def test_addresses_in_the_same_home_are_not_fetched(monkeypatch):
    class Out:
        def __init__(self, *args): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def connect(self, to): pass
        def getsockname(self): return ("2600:1700:1:2::5", 1, 0, 0)
    monkeypatch.setattr(fetch.socket, "socket", Out)
    found = lambda address: lambda host, port, type: [(socket.AF_INET6, type, 6, "", (address, port, 0, 0))]
    with pytest.raises(fetch.FetchError, match="not on the internet"):
        fetch._addresses("nas.example", 80, found("2600:1700:1:7::9"), ())
    assert fetch._addresses("a.example", 80, found("2606:4700::1111"), ()) == ["2606:4700::1111"]


def test_places_in_a_huge_book(tmp_path, monkeypatch):
    path = tmp_path / "x.epub"
    book(path, 3)
    whole = contents.whereabouts(path, None, [(n, 0, 0) for n in range(3)])["places"]
    monkeypatch.setattr(contents, "MAX_BOOK", 1)
    read = []
    monkeypatch.setattr(contents, "cleaned", lambda b, chapter, *rest, real=contents.cleaned: read.append(chapter) or real(b, chapter, *rest))
    places = contents.whereabouts(path, None, [(n, 0, 0) for n in range(3)])["places"]
    assert read == [2] and len(places) == 3 and places[2] == whole[2] and [p["share"] for p in places] == sorted(p["share"] for p in places)


def test_a_place_in_a_chapter_that_is_not_read_gets_no_later_title(tmp_path, monkeypatch):
    path = tmp_path / "x.epub"
    book(path, 2)
    table = {"sizes": [100, 100], "contents": [{"title": "One", "chapter": 0, "to": ""}, {"title": "Later", "chapter": 0, "to": "later"}, {"title": "Two", "chapter": 1, "to": ""}]}
    monkeypatch.setattr(contents, "contents", lambda *_: table)
    monkeypatch.setattr(contents, "MAX_BOOK", 1)
    assert [p["title"] for p in contents.whereabouts(path, None, [(0, 0, 0), (1, 0, 0)])["places"]] == ["One", "Two"]


def test_many_places_in_a_long_chapter(tmp_path):
    path = tmp_path / "x.epub"
    epub(path, {"a.xhtml": "<p>A paragraph of this book.</p>" * 9000})
    began = time.perf_counter()
    places = contents.whereabouts(path, None, [(0, n, n) for n in range(2000)])["places"]
    assert time.perf_counter() - began < 5 and [p["share"] for p in places] == sorted(p["share"] for p in places)


def test_uploads_that_are_gone_leave_nothing_in_memory(uploads_client):
    c = uploads_client
    key = c.post("/api/uploads", json={"library": "uploads", "name": "bad.cbz", "size": 5}).json()["id"]
    c.put(f"/api/uploads/{key}", params={"at": 0}, content=b"wrong")
    assert c.post(f"/api/uploads/{key}/finish").status_code == 422
    uploads = next(r.endpoint.__closure__ for r in c.app.routes if getattr(r, "path", "") == "/api/uploads/{upload_id}/finish")
    kept = next(cell.cell_contents for cell in uploads if hasattr(cell.cell_contents, "locks"))
    assert key not in kept.locks
