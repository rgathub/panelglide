"""Comics and covers that come in through the browser."""
import hashlib
import io
import os
import sqlite3
import threading
import time
import zipfile
from functools import lru_cache
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_app import library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

from panelglide import scan as scanning
from panelglide import uploads as module
from panelglide.libraries import MARKER, Folders
from panelglide.scan import LibraryUnavailable, scan
from panelglide.uploads import KEEP_FREE, PIECES, Uploads, clean_name
from panelglide.web import Scanner, create_app

NEW = "a longer one"


@lru_cache
def comic(colour=77, pages=2):      # kept, because a ZIP file notes the time it was made. Not a colour of the library
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for i in range(pages):
            page = io.BytesIO()
            Image.new("RGB", (900, 1200), (colour, i, 99)).save(page, "PNG")
            z.writestr(f"{i}.png", page.getvalue())
    return out.getvalue()


def image(colour=(200, 40, 40), size=(600, 900), kind="PNG", **more):
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, kind, **more)
    return out.getvalue()


def sums(root):
    return {p.as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def folders(store, library, tmp_path):
    """The mount has the folder of the comics and one for uploads, each a library."""
    (tmp_path / "uploads").mkdir()
    with store.db() as db:
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('uploads', 'Uploads', 'uploads')")
    return Folders(tmp_path)


def made(store, folders):
    scanner = Scanner(store, folders)
    scanner.start = scanner.run
    app = create_app(store, folders, "secret", scanner=scanner)
    scanner.run()
    return TestClient(app)


@pytest.fixture
def client(store, folders, library):
    before = sums(library)
    c = made(store, folders)
    sign_in(c)
    yield c
    assert sums(library) == before, "the comics folder changed"


def person(client, **profile):
    key = client.post("/api/users", json={"name": "Ann", "password": NEW, "upload": True, "tag_access": "all", **profile}).json()["id"]
    c = TestClient(client.app)
    assert sign_in(c, NEW, "Ann") == 200
    c.id = key
    return c


def takes(c, library="uploads"):
    """Whether this user can upload to this library now."""
    return any(one["upload"] for one in c.get("/api/me").json()["libraries"] if one["id"] == library)


def begin(c, name, size, library="uploads"):
    return c.post("/api/uploads", json={"library": library, "name": name, "size": size})


def send(c, name, data, step=1000, library="uploads"):
    key = begin(c, name, len(data), library).json()["id"]
    for at in range(0, len(data), step):
        r = c.put(f"/api/uploads/{key}", params={"at": at}, content=data[at:at + step])
        assert r.json() == {"received": min(len(data), at + step)}
    return c.post(f"/api/uploads/{key}/finish")


def titles(c, library="uploads"):
    return [x["title"] for x in c.get("/api/comics", params={"library": library}).json()]


def test_an_upload_becomes_a_comic(client, store, folders):
    assert [one["name"] for one in client.get("/api/me").json()["libraries"]] == ["Comics", "Uploads"]
    r = send(client, "Saga v03.cbz", comic()).json()
    assert (r["name"], r["known"]) == ("Saga v03.cbz", False)
    found = client.get(f"/api/comics/{r['id']}").json()
    assert (found["title"], found["series"], found["series_index"], found["state"], found["library"]) == ("Saga v03", "Saga", 3, "queued", "uploads")
    assert ((folders.mount / "uploads") / "Saga v03.cbz").read_bytes() == comic()
    assert not ((folders.mount / "uploads") / PIECES).exists()
    assert not any(scan(store, folders, "uploads").values())


@pytest.mark.parametrize("given, kept", [
    ("../../etc/One.cbz", "One.cbz"), ("C:\\x\\One.CBR", "One.cbr"), ('a:b?"<>|*.cbz', "a_b______.cbz"), ("...hidden.cbz", "hidden.cbz"),
    (" . .cbz", "Comic.cbz"), ("con.cbz", "_con.cbz"), ("COM1.x.cbz", "_COM1.x.cbz"), ("a\nb\x00.cbz", "a_b_.cbz"), ("Zoe\u0308.cbz", "Zoë.cbz"),
    ("\ud800x.cbz", "_x.cbz"), ("進撃\u3000第1巻.cbz", "進撃\u3000第1巻.cbz"), ("می\u200cخواهم.cbz", "می\u200cخواهم.cbz"),
    ("a\u00a0b.cbz", "a\u00a0b.cbz"), ("a\u202eb.cbz", "a_b.cbz"), ("a\u2028b.cbz", "a_b.cbz"), ("\u3000.cbz", "Comic.cbz"), ("ж" * 300 + ".cbz", "ж" * 100 + ".cbz")])
def test_names(given, kept):
    assert clean_name(given) == kept


def test_other_files_are_refused(client, folders):
    for name in ("a.pdf", "cbz", "a.cbz.exe", "a."):
        assert begin(client, name, 5).status_code == 422, name
    assert begin(client, "a.cbz", 0).status_code == begin(client, "a.cbz", 4 * 1024 ** 3 + 1).status_code == 422
    locked = io.BytesIO()
    with zipfile.ZipFile(locked, "w") as z:
        z.writestr("readme.txt", "no pictures")
    for bad in (b"not a zip at all", b"PK" + b"x" * 50, b"Rar!" + b"x" * 50, comic()[:-100], locked.getvalue()):
        r = send(client, "bad.cbz", bad)
        assert r.status_code == 422 and "does not open" in r.json()["detail"] and "uploads" not in r.json()["detail"]
    assert titles(client) == [] and {p.name for p in (folders.mount / "uploads").iterdir()} == {MARKER}
    assert not ((folders.mount / "uploads") / PIECES).exists()


def test_same_name_never_replaces(client, folders):
    assert send(client, "One.cbz", comic(1)).json()["name"] == "One.cbz"
    assert send(client, "one.cbz" if os.name == "nt" else "One.cbz", comic(2)).json()["name"].lower() == "one (2).cbz"
    assert send(client, "One.cbz", comic(3)).json()["name"] == "One (3).cbz"
    assert ((folders.mount / "uploads") / "One.cbz").read_bytes() == comic(1) and len(titles(client)) == 3


def test_without_links_in_the_file_system(client, folders, monkeypatch):
    def none(*_):
        raise PermissionError("no links here")
    monkeypatch.setattr(module.os, "link", none)
    assert send(client, "One.cbz", comic(1)).json()["name"] == "One.cbz"
    assert send(client, "One.cbz", comic(2)).json()["name"] == "One (2).cbz"
    assert ((folders.mount / "uploads") / "One.cbz").read_bytes() == comic(1)


def test_the_same_name_and_the_same_file_at_once(client, folders):
    def many(datas):
        answers, go = [], threading.Barrier(len(datas))

        def one(data):
            key = begin(client, "Same.cbz", len(data)).json()["id"]
            client.put(f"/api/uploads/{key}", params={"at": 0}, content=data)
            go.wait()
            answers.append(client.post(f"/api/uploads/{key}/finish").json())
        threads = [threading.Thread(target=one, args=(d,)) for d in datas]
        [t.start() for t in threads]
        [t.join() for t in threads]
        return answers
    assert sorted(a["name"] for a in many([comic(i) for i in range(4)])) == sorted(["Same.cbz", "Same (2).cbz", "Same (3).cbz", "Same (4).cbz"])
    answers = many([comic(50)] * 3)
    assert len({a["id"] for a in answers}) == 1 and [a["known"] for a in answers].count(False) == 1
    assert len(titles(client)) == 5


def test_pieces_twice_out_of_order_and_after_a_restart(client, store, folders):
    data = comic()
    key = begin(client, "One.cbz", len(data)).json()["id"]
    put = lambda c, at, part: c.put(f"/api/uploads/{key}", params={"at": at}, content=part)
    assert put(client, 0, data[:500]).json() == put(client, 0, data[:500]).json() == {"received": 500}
    assert put(client, 900, data[900:]).json() == {"received": 500}
    assert client.post(f"/api/uploads/{key}/finish").status_code == 409
    assert put(client, 500, data[500:] + b"x").status_code == 422
    again = made(store, folders)
    sign_in(again)
    assert put(again, 500, data[500:]).json() == {"received": len(data)}
    first = again.post(f"/api/uploads/{key}/finish").json()
    assert first["name"] == "One.cbz" and again.post(f"/api/uploads/{key}/finish").json() == first      # its answer was lost
    assert put(again, 0, b"x").status_code == 404
    assert put(client, 0, b"x" * (8 * 1024 ** 2 + 1)).status_code == 413


def test_uploads_of_someone_else(client):
    ann = person(client)
    key = begin(client, "One.cbz", 5).json()["id"]
    assert ann.put(f"/api/uploads/{key}", params={"at": 0}, content=b"x").status_code == 404
    assert ann.post(f"/api/uploads/{key}/finish").status_code == ann.delete(f"/api/uploads/{key}").status_code == 404
    assert client.delete(f"/api/uploads/{key}").status_code == 204
    assert client.put(f"/api/uploads/{key}", params={"at": 0}, content=b"x").status_code == 404
    for odd in ("..%2F..%2Fx", "x", "0" * 31):
        assert client.delete(f"/api/uploads/{odd}").status_code in (404, 405)


def test_who_may_upload(client):
    ann = person(client, upload=False)
    assert not ann.get("/api/me").json()["upload"] and begin(ann, "a.cbz", 5).status_code == 403
    client.put(f"/api/users/{ann.id}", json={"upload": True})
    assert ann.get("/api/me").json()["upload"] and next(u for u in client.get("/api/users").json() if u["id"] == ann.id)["upload"]
    data = comic()
    key = begin(ann, "a.cbz", len(data)).json()["id"]
    client.put(f"/api/users/{ann.id}", json={"upload": False})
    assert ann.put(f"/api/uploads/{key}", params={"at": 0}, content=data).status_code == 403
    client.put(f"/api/users/{ann.id}", json={"upload": True, "all_libraries": False, "libraries": ["main"]})
    assert not takes(ann) and begin(ann, "a.cbz", 5).status_code == 403
    client.put(f"/api/users/{ann.id}", json={"libraries": ["uploads"]})
    assert ann.put(f"/api/uploads/{key}", params={"at": 0}, content=data).status_code == 200


def test_a_comic_that_is_there_already(client, store, library):
    data = (library / "B/Other Vol. 3 (2)/other - B.cbz").read_bytes()
    other = rows(store)["Other Vol. 3"]["id"]
    assert send(client, "x.cbz", data).json() == {"name": "x.cbz", "id": other, "known": True}
    assert titles(client) == []
    # For someone who may not see it, nothing tells that it is there
    tag = client.post("/api/tags", json={"name": "T"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [other], "tagged": True})
    ann = person(client, tag_access="except", tags=[tag])
    mine = send(ann, "x.cbz", data).json()
    assert mine["known"] is False and mine["id"] not in (None, other) and titles(ann) == ["x"]


def test_an_uploader_who_sees_only_tags(client):
    ann = person(client, tag_access="only")
    assert ann.get("/api/uploads", params={"library": "uploads"}).json() == {"problem": None, "paused": True, "hidden": True}
    assert client.get("/api/uploads", params={"library": "uploads"}).json()["hidden"] is False
    assert send(ann, "x.cbz", comic()).json() == {"name": "x.cbz", "id": None, "known": False, "place": None}
    assert titles(ann) == [] and titles(client) == ["x"]


def test_a_full_disk(client, store, folders, monkeypatch):
    space = {"free": KEEP_FREE + 5000}
    up = Uploads(store, folders, lambda _: space["free"])
    me = store.user("admin")
    with pytest.raises(module.Problem, match="space"):
        up.start(me, "uploads", "a.cbz", 5001)
    key = up.start(me, "uploads", "a.cbz", 4000)
    with pytest.raises(module.Problem, match="space"):      # what is on its way counts too
        up.start(me, "uploads", "b.cbz", 1001)
    assert up.piece(me, key, 0, b"x" * 1000) == 1000
    space["free"] = KEEP_FREE
    with pytest.raises(module.Problem) as e:
        up.piece(me, key, 1000, b"x")
    assert e.value.status == 507
    space["free"] = KEEP_FREE * 2
    assert up.piece(me, key, 1000, b"x") == 1001


def test_leftovers_go_after_a_day_and_there_is_a_limit(client, store, folders):
    keys = [begin(client, f"{i}.cbz", 5).json()["id"] for i in range(5)]
    assert begin(client, "6.cbz", 5).status_code == 429
    assert begin(person(client), "6.cbz", 5).status_code == 200
    pieces = (folders.mount / "uploads") / PIECES
    os.utime(pieces / f"{keys[0]}.part", (time.time() - 700,) * 2)
    assert begin(client, "6.cbz", 5).status_code == 200 and not (pieces / f"{keys[0]}.json").exists()
    Uploads(store, folders).tidy(time.time() + 23 * 3600)
    assert len(list(pieces.iterdir())) == 12
    Uploads(store, folders).tidy(time.time() + 25 * 3600)
    assert not pieces.exists()


def test_an_empty_folder_and_one_that_is_not_mounted(client, store, folders):
    send(client, "One.cbz", comic())
    ((folders.mount / "uploads") / "One.cbz").unlink()
    assert scan(store, folders, "uploads")["missing"] == 1      # it is only empty
    send(client, "One.cbz", comic())
    assert titles(client) == ["One"]
    for f in ((folders.mount / "uploads") / "One.cbz", (folders.mount / "uploads") / MARKER):
        f.unlink()
    with pytest.raises(LibraryUnavailable, match="mounted"):
        scan(store, folders, "uploads")
    again = made(store, folders)
    sign_in(again)
    assert not ((folders.mount / "uploads") / MARKER).exists() and not takes(again)
    assert "mounted" in next(one for one in again.get("/api/libraries").json()["libraries"] if one["id"] == "uploads")["error"]


def test_the_library_can_be_removed_and_added_again(client):
    key = send(client, "One.cbz", comic()).json()["id"]
    assert client.delete("/api/libraries/uploads").status_code == 204
    assert not takes(client)
    assert client.get("/api/libraries").json()["available"] == ["data", "uploads"]
    assert client.post("/api/libraries", json={"name": "Mine", "folder": "uploads"}).json() == {"id": "uploads"}
    assert takes(client) and client.get(f"/api/comics/{key}").status_code == 200


def test_scans_during_uploads(client, store, folders):
    stop, errors = threading.Event(), []

    def scans():
        while not stop.is_set():
            try:
                scan(store, folders, "uploads")
            except Exception as e:
                errors.append(e)
    thread = threading.Thread(target=scans)
    thread.start()
    ids = [send(client, f"{i}.cbz", comic(i + 1), 100_000).json()["id"] for i in range(12)]
    stop.set()
    thread.join()
    assert not errors and len(set(ids)) == 12
    with store.db() as db:
        assert db.execute("SELECT count(*), sum(missing) FROM comics WHERE library='uploads'").fetchone()[:] == (12, 0)


def test_deleting(client, store, folders, library):
    key = send(client, "One.cbz", comic()).json()["id"]
    client.put(f"/api/comics/{key}/place", json={"page": 1})
    client.post(f"/api/comics/{key}/reading", json={"seconds": 90, "pages": 2})
    client.put(f"/api/comics/{key}/details", json={"title": "Renamed"})
    ann = person(client, edit=True, fix=True)
    assert ann.delete(f"/api/comics/{key}/file").status_code == 403
    for r in rows(store).values():
        if r["library"] == "main":
            assert client.delete(f"/api/comics/{r['id']}/file").status_code == 409
    assert client.delete(f"/api/comics/{key}/file").status_code == 204
    assert not ((folders.mount / "uploads") / "One.cbz").exists() and titles(client) == []
    assert client.get(f"/api/comics/{key}").status_code == client.delete(f"/api/comics/{key}/file").status_code == 404
    assert client.get("/api/stats").json()["days"][0]["seconds"] == 90      # it was still read
    assert all(one["missing"] == 0 for one in client.get("/api/status").json()["libraries"])
    scan(store, folders, "uploads")
    assert titles(client) == []
    # Another file under that name is another comic
    other = send(client, "One.cbz", comic(5)).json()["id"]
    assert other != key and client.get(f"/api/comics/{other}").json()["place"] is None
    # The same file is the same comic
    assert send(client, "Two.cbz", comic()).json()["id"] == key
    back = client.get(f"/api/comics/{key}").json()
    assert (back["title"], back["place"]["page"]) == ("Renamed", 1) and sorted(titles(client)) == ["One", "Renamed"]


def test_deleting_one_that_is_being_worked_on(client, store, folders):
    key = send(client, "One.cbz", comic()).json()["id"]
    with store.db() as db:
        db.execute("UPDATE comics SET state='processing' WHERE id=?", (key,))
    client.delete(f"/api/comics/{key}/file")
    assert not store.page_done(key, 1, 2)
    send(client, "One.cbz", comic())
    assert client.get(f"/api/comics/{key}").json()["state"] == "queued"


def test_a_comic_that_is_missing_elsewhere_comes_over(client, store, folders, library):
    path = library / "B/Other Vol. 3 (2)/other - B.cbz"
    data, key = path.read_bytes(), rows(store)["Other Vol. 3"]["id"]
    path.unlink()
    try:
        assert send(client, "back.cbz", data).json()["id"] == key
        scan(store, folders)
        assert not store.comic(key)["missing"] and store.comic(key)["library"] == "uploads"
    finally:
        path.write_bytes(data)


def test_a_folder_that_cannot_be_read_does_not_stop_the_app(client, store, folders, monkeypatch):
    ((folders.mount / "uploads") / MARKER).unlink(missing_ok=True)
    real = Path.iterdir

    def refuse(self):
        if self == (folders.mount / "uploads"):
            raise PermissionError(13, "not yours")
        return real(self)
    monkeypatch.setattr(Path, "iterdir", refuse)
    assert not takes(client)
    again = made(store, folders)
    sign_in(again)
    assert not takes(again) and len(titles(again, "main")) > 1
    assert "cannot be read" in again.get("/api/uploads", params={"library": "uploads"}).json()["problem"]


def test_a_folder_that_is_away_for_a_moment_is_worth_another_try(client, folders):
    ann, data = person(client), comic()
    key = begin(ann, "One.cbz", len(data)).json()["id"]
    away = (folders.mount / "uploads").with_name("away")
    (folders.mount / "uploads").rename(away)
    r = ann.put(f"/api/uploads/{key}", params={"at": 0}, content=data)
    assert r.status_code == 503 and "Ask the admin" in r.json()["detail"]
    assert begin(client, "x.cbz", 5).json()["detail"] == "The folder of this library is not there"
    away.rename((folders.mount / "uploads"))
    assert ann.put(f"/api/uploads/{key}", params={"at": 0}, content=data).json() == {"received": len(data)}


def test_what_was_left_takes_no_space_from_others(client, store, folders):
    up, me = Uploads(store, folders, lambda _: KEEP_FREE + 6000), store.user("admin")
    key = up.start(me, "uploads", "a.cbz", 4000)
    with pytest.raises(module.Problem, match="space"):
        up.start(me, "uploads", "b.cbz", 4000)
    os.utime((folders.mount / "uploads") / f"{PIECES}/{key}.part", (time.time() - 700,) * 2)
    assert up.start(me, "uploads", "b.cbz", 4000)


@pytest.mark.parametrize("gone", ["deleted", "missing"])
def test_a_hidden_comic_that_is_gone_is_not_given_back(client, store, folders, gone):
    old = send(client, "One.cbz", comic()).json()["id"]
    client.put(f"/api/comics/{old}/details", json={"title": "Secret"})
    tag = client.post("/api/tags", json={"name": "T"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [old], "tagged": True})
    if gone == "deleted":
        client.delete(f"/api/comics/{old}/file")
    else:
        ((folders.mount / "uploads") / "One.cbz").unlink()
        scan(store, folders, "uploads")
    ann = person(client, tag_access="except", tags=[tag])
    mine = send(ann, "One.cbz", comic()).json()
    assert mine["known"] is False and mine["id"] not in (None, old) and titles(ann) == ["One"]


def test_a_comic_of_a_library_they_cannot_see_stays_there(client, store, folders, library):
    path = library / "B/Other Vol. 3 (2)/other - B.cbz"
    data, key = path.read_bytes(), rows(store)["Other Vol. 3"]["id"]
    ann = person(client, all_libraries=False, libraries=["uploads"])
    stat = path.stat()
    path.unlink()
    try:
        scan(store, folders)
        assert send(ann, "back.cbz", data).json()["id"] not in (None, key) and titles(ann) == ["back"]
    finally:
        path.write_bytes(data)
        os.utime(path, (stat.st_atime, stat.st_mtime))
    scan(store, folders)
    assert (store.comic(key)["library"], store.comic(key)["missing"]) == ("main", 0)


def test_a_file_replaced_by_hand_under_the_same_name(client, store, folders):
    old = send(client, "One.cbz", comic(1)).json()["id"]
    client.put(f"/api/comics/{old}/details", json={"title": "Renamed"})
    client.put(f"/api/comics/{old}/place", json={"page": 1})
    ((folders.mount / "uploads") / "One.cbz").unlink()      # and no scan since
    new = send(client, "One.cbz", comic(2)).json()["id"]
    found = client.get(f"/api/comics/{new}").json()
    assert new != old and (found["title"], found["place"]) == ("One", None)
    for _ in range(2):
        assert (store.comic(new)["missing"], store.comic(old)["missing"], len(titles(client))) == (0, 1, 2)
        scan(store, folders, "uploads")
    assert send(client, "Two.cbz", comic(1)).json()["id"] == old and sorted(titles(client)) == ["One", "Renamed"]
    ((folders.mount / "uploads") / "Two.cbz").unlink()
    assert send(client, "Three.cbz", comic(1)).json()["id"] == old      # also without a scan


def damaged(where, value):
    """A ZIP file whose directory at the end has this value at `where`."""
    data = bytearray(comic())
    at = data.rindex(b"PK\5\6") if where >= 12 else data.index(b"PK\1\2")
    data[at + where:at + where + len(value)] = value
    return bytes(data)


@pytest.mark.parametrize("data", [damaged(6, b"\xe0"), damaged(16, b"\xff\xff\xff\x7f"), damaged(12, b"\xff\xff\xff\x7f")],
                         ids=["version", "offset", "size"])
def test_damaged_files_are_told_apart(client, data):
    r = send(client, "One.cbz", data)
    assert r.status_code == 422 and "does not open" in r.json()["detail"]


def test_a_failure_at_the_very_end_leaves_no_second_copy(client, store, folders, monkeypatch):
    data = comic()
    key = begin(client, "One.cbz", len(data)).json()["id"]
    client.put(f"/api/uploads/{key}", params={"at": 0}, content=data)
    real = module.add

    def fail(*_, **__):
        raise sqlite3.OperationalError("database is locked")
    for link in (os.link, lambda *_: (_ for _ in ()).throw(OSError(1, "no links"))):
        monkeypatch.setattr(os, "link", link)
        monkeypatch.setattr(module, "add", fail)
        with pytest.raises(sqlite3.Error):
            client.post(f"/api/uploads/{key}/finish")
        assert not ((folders.mount / "uploads") / "One.cbz").exists()
    monkeypatch.setattr(module, "add", real)
    assert client.post(f"/api/uploads/{key}/finish").json()["name"] == "One.cbz"
    scan(store, folders, "uploads")
    assert titles(client) == ["One"] and not ((folders.mount / "uploads") / PIECES).exists()


def during_a_scan(monkeypatch, what):
    """Do this once the scan has looked at a file, but before it notes it."""
    real, done = scanning.metadata, []

    def metadata(path, relative, info=None):
        if not done:
            done.append(1)
            what()
        return real(path, relative, info)
    monkeypatch.setattr(scanning, "metadata", metadata)


def test_deleted_during_a_scan(client, store, folders, monkeypatch):
    key = send(client, "One.cbz", comic()).json()["id"]
    during_a_scan(monkeypatch, lambda: client.delete(f"/api/comics/{key}/file"))
    scan(store, folders, "uploads")
    assert store.comic(key)["missing"] == 2 and titles(client) == []


def test_a_new_file_deleted_during_a_scan(client, store, folders, monkeypatch):
    file = (folders.mount / "uploads") / "By hand.cbz"
    file.write_bytes(comic())
    during_a_scan(monkeypatch, file.unlink)
    scan(store, folders, "uploads")
    assert titles(client) == []


@pytest.mark.parametrize("data", [b"", comic(5)], ids=["only the name", "before it is noted"])
def test_a_scan_while_another_file_takes_the_name_of_a_deleted_one(client, store, folders, data):
    key = send(client, "One.cbz", comic()).json()["id"]
    client.put(f"/api/comics/{key}/details", json={"title": "Renamed"})
    at = ((folders.mount / "uploads") / "One.cbz").stat().st_mtime
    client.delete(f"/api/comics/{key}/file")
    ((folders.mount / "uploads") / "One.cbz").write_bytes(data)
    os.utime((folders.mount / "uploads") / "One.cbz", (at, at))
    with store.db() as db:      # as large, and as old
        db.execute("UPDATE comics SET size=? WHERE id=?", (len(data), key))
    scan(store, folders, "uploads")
    assert store.comic(key)["missing"] == 2 and titles(client) == (["One"] if data else [])


def test_a_tag_does_not_count_deleted_comics(client):
    key = send(client, "One.cbz", comic()).json()["id"]
    tag = client.post("/api/tags", json={"name": "T"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [key], "tagged": True})
    assert client.get("/api/tags").json()[0]["comics"] == 1
    client.delete(f"/api/comics/{key}/file")
    assert client.get("/api/tags").json()[0]["comics"] == 0


def test_the_way_out_of_an_emptied_folder(client, folders):
    send(client, "One.cbz", comic())
    for f in ((folders.mount / "uploads") / "One.cbz", (folders.mount / "uploads") / MARKER):
        f.unlink()
    assert "put any file in it" in begin(client, "Two.cbz", 5).json()["detail"]
    ((folders.mount / "uploads") / "note.txt").write_text("x")
    assert takes(client) and send(client, "Two.cbz", comic(5)).json()["name"] == "Two.cbz"


def test_a_hidden_comic_removed_by_hand_is_not_told(client, store, folders):
    old = send(client, "One.cbz", comic()).json()["id"]
    tag = client.post("/api/tags", json={"name": "T"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [old], "tagged": True})
    ann = person(client, tag_access="except", tags=[tag])
    ((folders.mount / "uploads") / "One.cbz").unlink()      # and no scan since
    mine = send(ann, "One.cbz", comic()).json()
    assert mine["id"] not in (None, old) and titles(ann) == ["One"] and store.comic(old)["missing"] == 1


# --- own covers ---

def colour(c, key, **params):
    r = c.get(f"/api/comics/{key}/cover", params=params)
    return Image.open(io.BytesIO(r.content)).convert("RGB").getpixel((5, 5))


def near(a, b):
    return all(abs(x - y) < 12 for x, y in zip(a, b))


def test_own_cover(client, store, library):
    key = rows(store)["Good, Vol. 1"]["id"]
    version = lambda: next(c for c in client.get("/api/comics").json() if c["id"] == key)["cover_version"]
    put = lambda data: client.put(f"/api/comics/{key}/cover", content=data)
    first = version()
    assert put(image()).status_code == 204 and near(colour(client, key), (200, 40, 40)) and near(colour(client, key, found=True), (0, 0, 0))
    second = version()
    assert first != second and client.get(f"/api/comics/{key}/details").json()["own_cover"] is True
    put(image((10, 200, 10), kind="WEBP"))
    assert near(colour(client, key), (10, 200, 10)) and version() not in (first, second)
    assert len(list(store.covers.iterdir())) == 1
    make_comic_data = (library / "A/Good (1)/good.cbz")
    scan(store, library.parent)
    os.utime(make_comic_data, (5, 5))
    scan(store, library.parent)
    assert near(colour(client, key), (10, 200, 10))
    client.put(f"/api/comics/{key}/details", json={"title": "Other name"})
    assert near(colour(client, key), (10, 200, 10))
    client.put(f"/api/comics/{key}/details", json={"cover_page": None})
    assert version() == first and not list(store.covers.iterdir())
    put(image())
    client.put(f"/api/comics/{key}/details", json={"cover_page": 1, "version": store.comic(key)["fingerprint"]})
    assert near(colour(client, key), (0, 1, 0))
    put(image())                                # and the other way round
    assert near(colour(client, key), (200, 40, 40))
    next(store.covers.iterdir()).unlink()       # lost: the chosen page is shown
    assert client.get(f"/api/comics/{key}/cover", params={"width": 800}).status_code == 200


def test_pictures_that_are_refused_or_turned(client, store):
    key = rows(store)["Good, Vol. 1"]["id"]
    for bad in (b"", b"no picture", image(kind="GIF"), image()[:200]):
        assert client.put(f"/api/comics/{key}/cover", content=bad).status_code == 422
    assert client.put(f"/api/comics/{key}/cover", content=b"x" * (20 * 1024 ** 2 + 1)).status_code == 413
    assert store.comic(key)["own_cover"] == ""
    exif = Image.Exif()
    exif[0x0112] = 6        # a phone held upright
    assert client.put(f"/api/comics/{key}/cover", content=image(size=(900, 600), kind="JPEG", exif=exif)).status_code == 204
    with Image.open(next(store.covers.iterdir())) as im:
        assert im.size == (600, 900)
    assert client.put("/api/comics/none/cover", content=image()).status_code == 404


def test_two_cover_pictures_at_once(client, store):
    key = rows(store)["Good, Vol. 1"]["id"]
    real, first, second = store.db, threading.Event(), []

    def db():
        if threading.current_thread().name == "slow" and not first.is_set():
            first.set()                         # its picture is saved, and not noted yet
            second[0].start()
            second[0].join(1)
        return real()
    store.db = db
    second.append(threading.Thread(target=store.set_own_cover, args=(key, b"two")))
    slow = threading.Thread(target=store.set_own_cover, args=(key, b"one"), name="slow")
    slow.start()
    slow.join()
    second[0].join()
    del store.db
    assert store.own_cover(store.comic(key)).is_file() and len(list(store.covers.iterdir())) == 1


def test_very_large_pictures_are_told_the_limit(client, store):
    key = rows(store)["Good, Vol. 1"]["id"]
    for size in ((12_000, 9_000), (16_000, 12_500)):
        out = io.BytesIO()
        Image.new("1", size).save(out, "PNG")
        r = client.put(f"/api/comics/{key}/cover", content=out.getvalue())
        assert r.status_code == 422 and "100 megapixels" in r.json()["detail"]


# --- into any library ---

@pytest.fixture
def shelf(store, library):
    """Signed in, with one library in the comics folder, which can be written to."""
    c = made(store, Folders(library.parent))
    sign_in(c)
    return c


def drop(c, key):
    return c.delete(f"/api/comics/{key}/file").status_code


def test_into_the_folder_of_the_library(shelf, store, library):
    before = sums(library)
    me = shelf.get("/api/me").json()
    assert me["upload"] and me["libraries"] == [{"id": "main", "name": "Comics", "upload": True}]
    r = send(shelf, "Saga v03.cbz", comic(), library="main").json()
    assert (library / "Saga v03.cbz").read_bytes() == comic() and not (library / PIECES).exists()
    found = shelf.get(f"/api/comics/{r['id']}").json()
    assert (found["library"], found["title"], found["uploaded"]) == ("main", "Saga v03", True)
    assert not any(scan(store, library.parent).values()) and shelf.get(f"/api/comics/{r['id']}").json()["uploaded"]
    assert send(shelf, "Saga v03.cbz", comic(5), library="main").json()["name"] == "Saga v03 (2).cbz"
    assert drop(shelf, r["id"]) == 204 and not (library / "Saga v03.cbz").exists()
    assert {p: s for p, s in sums(library).items() if p in before} == before


def test_the_files_of_the_owner_cannot_be_deleted(shelf, store, library):
    before = sums(library)
    for r in rows(store).values():
        assert not shelf.get(f"/api/comics/{r['id']}").json()["uploaded"] and drop(shelf, r["id"]) == 409
    assert sums(library) == before


@pytest.mark.parametrize("how", ["moved", "replaced", "came back", "replaced and not scanned", "deleted and put back"])
def test_a_file_put_there_by_hand_is_not_ours(shelf, store, library, how):
    key = send(shelf, "One.cbz", comic(), library="main").json()["id"]
    file = library / "One.cbz"
    if how == "moved":
        (library / "Mine").mkdir()
        file = file.rename(library / "Mine/One.cbz")
    elif how == "came back":
        file.unlink()
        scan(store, library.parent)
        file.write_bytes(comic())
    elif how == "deleted and put back":
        drop(shelf, key)
        file.write_bytes(comic())
    else:
        file.write_bytes(comic(9))
    if "not scanned" not in how:
        scan(store, library.parent)
        assert not store.comic(key)["missing"] and not store.comic(key)["uploaded"]
    assert drop(shelf, key) == 409 and file.exists()


def test_a_scan_that_was_faster(shelf, store, library, monkeypatch):
    real = module.add

    def scanned_first(*given, **named):
        scan(store, library.parent)
        return real(*given, **named)
    monkeypatch.setattr(module, "add", scanned_first)
    key = send(shelf, "One.cbz", comic(), library="main").json()["id"]
    assert store.comic(key)["uploaded"] and drop(shelf, key) == 204


def read_only(monkeypatch, *roots):
    real = os.access
    monkeypatch.setattr(os, "access", lambda p, mode: Path(p) not in roots and real(p, mode))


def test_a_folder_that_can_only_be_read(client, folders, library, monkeypatch):
    read_only(monkeypatch, library)
    me = client.get("/api/me").json()
    assert me["upload"] and [one["upload"] for one in me["libraries"]] == [False, True]
    assert [(one["upload"], one["error"]) for one in client.get("/api/libraries").json()["libraries"]] == [(False, None), (True, None)]
    r = begin(client, "a.cbz", 5, "main")
    assert r.status_code == 503 and "only read" in r.json()["detail"]
    assert "only read" in client.get("/api/uploads", params={"library": "main"}).json()["problem"]
    ann = person(client)
    assert "Ask the admin" in ann.get("/api/uploads", params={"library": "main"}).json()["problem"]
    read_only(monkeypatch, library, (folders.mount / "uploads"))
    assert client.get("/api/me").json()["upload"] is False


def test_only_into_libraries_they_have(client):
    ann = person(client, all_libraries=False, libraries=["uploads"])
    data = comic()
    assert begin(ann, "a.cbz", 5, "main").status_code == begin(ann, "a.cbz", 5, "none").status_code == 403
    assert ann.get("/api/uploads", params={"library": "main"}).status_code == 403
    key = begin(ann, "a.cbz", len(data)).json()["id"]
    client.put(f"/api/users/{ann.id}", json={"libraries": ["main"]})
    assert ann.put(f"/api/uploads/{key}", params={"at": 0}, content=data).status_code == 403
    client.delete("/api/libraries/uploads")
    assert client.put(f"/api/uploads/{key}", params={"at": 0}, content=data).status_code == 404


def test_someone_who_sees_only_tags_gets_the_library_they_upload_to(client, library, monkeypatch):
    read_only(monkeypatch, library)
    ann = person(client, tag_access="only")
    assert [one["name"] for one in ann.get("/api/me").json()["libraries"]] == ["Uploads"]
    client.put(f"/api/users/{ann.id}", json={"upload": False})
    assert ann.get("/api/me").json()["libraries"] == []


def test_a_hidden_folder_of_someone_else_is_left_alone(shelf, store, library):
    mine = library / PIECES / "notes.part"
    mine.parent.mkdir()
    mine.write_text("x")
    os.utime(mine, (5, 5))
    send(shelf, "One.cbz", comic(), library="main")
    Uploads(store, Folders(library.parent)).tidy()
    assert mine.read_text() == "x"
    mine.unlink()
    mine.parent.rmdir()


def test_space_is_counted_over_libraries_on_one_disk(client, store, folders):
    up, me = Uploads(store, folders, lambda _: KEEP_FREE + 6000), store.user("admin")
    up.start(me, "uploads", "a.cbz", 4000)
    with pytest.raises(module.Problem, match="space"):
        up.start(me, "main", "b.cbz", 4000)
    up.tidy(time.time() + 25 * 3600)


def test_a_library_emptied_after_an_upload_is_not_taken_for_unmounted(store, tmp_path):
    (tmp_path / "comics").mkdir()
    c = made(store, Folders(tmp_path))
    sign_in(c)
    key = send(c, "One.cbz", comic(), library="main").json()["id"]
    assert drop(c, key) == 204 and not any(scan(store, tmp_path).values())
    assert send(c, "One.cbz", comic(5), library="main").status_code == 200


@pytest.mark.parametrize("links", [True, False])
def test_a_failure_at_the_end_leaves_a_file_that_took_the_name(shelf, library, monkeypatch, links):
    def fail(*_, **__):
        (library / "One.cbz").unlink()
        (library / "One.cbz").write_bytes(b"of the owner")
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(module, "add", fail)
    if not links:
        monkeypatch.setattr(os, "link", lambda *_: (_ for _ in ()).throw(OSError(1, "no links")))
    with pytest.raises(sqlite3.Error):
        send(shelf, "One.cbz", comic(), library="main")
    assert (library / "One.cbz").read_bytes() == b"of the owner"


def test_a_file_put_back_before_the_next_scan_is_not_deleted(shelf, store, library):
    key = send(shelf, "One.cbz", comic(), library="main").json()["id"]
    file = library / "One.cbz"
    file.unlink()
    file.write_bytes(comic())
    os.utime(file, (5, 5))
    assert drop(shelf, key) == 409 and file.exists()
    file.unlink()
    scan(store, library.parent)
    assert store.comic(key)["missing"] == 1 and not store.comic(key)["uploaded"]
    file.write_bytes(comic())
    assert drop(shelf, key) == 409 and file.exists()


def test_deleting_while_the_folder_is_away(shelf, store, library):
    key = send(shelf, "One.cbz", comic(), library="main").json()["id"]
    away = library.rename(library.with_name("away"))
    r = shelf.delete(f"/api/comics/{key}/file")
    away.rename(library)
    assert r.status_code == 409 and "not there" in r.json()["detail"]
    assert store.comic(key)["missing"] == 0 and drop(shelf, key) == 204


def test_a_folder_that_does_not_answer_holds_up_nobody(client, library, monkeypatch):
    go, real = threading.Event(), os.access
    monkeypatch.setattr(module, "PATIENCE", .3)
    monkeypatch.setattr(os, "access", lambda p, mode: (go.wait(20) if Path(p) == library else None) or real(p, mode))
    try:
        began = time.time()
        assert [one["upload"] for one in client.get("/api/me").json()["libraries"]] == [False, True]
        assert send(client, "One.cbz", comic(), 100_000).status_code == 200
        assert "does not answer" in begin(client, "a.cbz", 5, "main").json()["detail"]
        assert time.time() - began < 10
    finally:
        go.set()


def test_leftovers_in_a_folder_that_is_read_only_now(client, library, monkeypatch):
    keys = [begin(client, f"{i}.cbz", 5, "main").json()["id"] for i in range(5)]
    assert begin(client, "a.cbz", 5).status_code == 429
    read_only(monkeypatch, library)
    assert begin(client, "a.cbz", 5).status_code == 200
    monkeypatch.undo()
    for key in keys:
        client.delete(f"/api/uploads/{key}")
    (library / MARKER).unlink()


def test_leftovers_in_a_removed_library_go_too(client, store, folders):
    begin(client, "a.cbz", 5)
    client.delete("/api/libraries/uploads")
    Uploads(store, folders).tidy(time.time() + 25 * 3600)
    assert not ((folders.mount / "uploads") / PIECES).exists()


def test_comics_that_are_away_after_an_upload(shelf, store, library):
    """Their folders can be mounted one by one, inside that of the library."""
    key = send(shelf, "One.cbz", comic(), library="main").json()["id"]
    drop(shelf, key)
    away = [(library / one, library.with_name(f"away {one}")) for one in ("A", "B")]
    for here, there in away:
        here.rename(there)
    try:
        with pytest.raises(LibraryUnavailable, match="mounted"):
            scan(store, library.parent)
    finally:
        for here, there in away:
            there.rename(here)


def test_a_name_taken_by_a_hidden_comic_tells_nothing(client, store, folders):
    hidden = send(client, "Kinbaku.cbz", comic(1)).json()["id"]
    tag = client.post("/api/tags", json={"name": "T"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [hidden], "tagged": True})
    ann = person(client, tag_access="except", tags=[tag])
    mine = send(ann, "Kinbaku.cbz", comic(2)).json()
    assert mine["name"] == "Kinbaku.cbz"        # its file is "Kinbaku (2).cbz", which only tells that there is another
    found = ann.get(f"/api/comics/{mine['id']}").json()
    assert (found["title"], found["series_index"]) == ("Kinbaku", None)
    scan(store, folders, "uploads")       # and the file's name does not come back later
    found = ann.get(f"/api/comics/{mine['id']}").json()
    assert (found["title"], found["series_index"]) == ("Kinbaku", None)
    assert send(client, "Kinbaku.cbz", comic(3)).json()["name"] == "Kinbaku (3).cbz"        # the admin sees all there is


# --- one folder per comic, with its cover and details ---

OPF = """<?xml version='1.0' encoding='utf-8'?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Lost Girls, Book 1</dc:title><dc:creator>Alan Moore</dc:creator><dc:creator>Melinda Gebbie</dc:creator>
<meta name="calibre:series" content="Lost Girls"/><meta name="calibre:series_index" content="1.0"/></metadata></package>""".encode()
PLACE = "Alan Moore/Lost Girls/Lost Girls 1"


def card(c, name="lost.cbz", data=None, files=None, library="uploads", guessed=("title", "authors", "series", "series_index"), **values):
    """Upload as the page does: the comic with its fields, and what goes beside it."""
    values = {"title": "Lost Girls 1", "authors": ["Alan Moore"], "series": "Lost Girls", "series_index": 1, **values}
    data = data or comic()
    started = c.post("/api/uploads", json={"library": library, "name": name, "size": len(data), "details": {**values, "guessed": list(guessed)}})
    assert started.status_code == 200, started.text
    key = started.json()["id"]
    for at, content in (files or {}).items():
        r = c.put(f"/api/uploads/{key}/files/{at}", content=content)
        assert r.status_code == 204, r.text
    assert c.put(f"/api/uploads/{key}", params={"at": 0}, content=data).status_code == 200
    return c.post(f"/api/uploads/{key}/finish")


def inside(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name != MARKER)


def shown(c, key):
    v = c.get(f"/api/comics/{key}/details").json()["values"]
    return v["title"], v["authors"], v["series"], v["series_index"]


SAME = OPF.replace(b"Lost Girls, Book 1", b"Lost Girls 1").replace(b"<dc:creator>Melinda Gebbie</dc:creator>", b"")
BOTH = {"cover.jpg": image(), "metadata.opf": SAME}      # says what the fields say
OTHER = {**BOTH, "metadata.opf": OPF}


def test_a_folder_with_its_cover_and_details(client, store, folders):
    place = "Alan Moore, Melinda Gebbie/Lost Girls/Lost Girls, Book 1"
    root = folders.mount / "uploads"
    key = card(client, files=OTHER).json()["id"]
    assert inside(root) == [f"{place}/{n}" for n in ("cover.jpg", "lost.cbz", "metadata.opf")]
    assert (root / place / "metadata.opf").read_bytes() == OPF
    # Guesses give way to the file
    expected = ("Lost Girls, Book 1", ["Alan Moore", "Melinda Gebbie"], "Lost Girls", 1)
    assert shown(client, key) == expected
    assert near(colour(client, key), (200, 40, 40))
    scan(store, folders, "uploads")
    assert shown(client, key) == expected and not (root / PIECES).exists()


def test_what_was_typed_wins_and_guesses_fill_the_gaps(client, store, folders):
    key = card(client, files=OTHER, title="Mine", guessed=["authors", "series", "series_index"]).json()["id"]
    other = card(client, "b.cbz", comic(5), title="Alone", authors=[], series="", series_index=None).json()["id"]
    third = card(client, "c.cbz", comic(6), title="In a series", authors=[], series="Saga", series_index=2).json()["id"]
    for _ in range(2):
        assert shown(client, key) == ("Mine", ["Alan Moore", "Melinda Gebbie"], "Lost Girls", 1)
        assert shown(client, other) == ("Alone", [], "", None)      # its folder is not taken for an author
        assert shown(client, third) == ("In a series", [], "Saga", 2)
        scan(store, folders, "uploads")
    assert {"Alone/b.cbz", "Saga/In a series/c.cbz"} <= set(inside(folders.mount / "uploads"))


def test_a_folder_that_is_there_is_left_alone(client, folders):
    root = folders.mount / "uploads"
    (root / PLACE).mkdir(parents=True)
    (root / PLACE / "cover.jpg").write_bytes(b"theirs")
    before = sums(root)
    assert card(client, files=BOTH).json()["name"] == "lost.cbz"
    assert (root / f"{PLACE} (2)/lost.cbz").exists()
    assert before.items() <= sums(root).items()


@pytest.mark.parametrize("title, authors, series, place", [
    ("../../x", [".."], "a/b\\c", "a_b_c/_.._x"), ("What?", ["A: B", "C"], ". .", "A_ B, C/What_"), ("...", ["CON"], "", "_CON/Comic"),
    ("x" * 400, [], "", "x" * 200)])
def test_folder_names(client, folders, title, authors, series, place):
    assert card(client, title=title, authors=authors, series=series).status_code == 200
    assert inside(folders.mount / "uploads") == [f"{place}/lost.cbz"]


def test_never_through_a_link_out_of_the_library(client, folders, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (folders.mount / "uploads" / "Alan Moore").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    assert card(client, files=BOTH).status_code == 409
    assert list(outside.iterdir()) == []


def test_what_can_go_beside_a_comic(client, folders):
    def put(key, name, data):
        return client.put(f"/api/uploads/{key}/files/{name}", content=data).status_code
    key = client.post("/api/uploads", json={"library": "uploads", "name": "a.cbz", "size": 5, "details": {"title": "A"}}).json()["id"]
    assert put(key, "cover.jpg", image()) == put(key, "metadata.opf", OPF) == 204
    assert put(key, "notes.txt", b"x") == 404
    for bad in (b"", b"<html/>", b"<package", b'<!DOCTYPE x [<!ENTITY a "b">]>' + OPF[38:], OPF.decode().encode("utf-16"), b" " * 5_000_001):
        assert put(key, "metadata.opf", bad) in (413, 422), bad[:20]
    assert put(key, "cover.jpg", b"not a picture") == 422
    loose = begin(client, "b.cbz", 5).json()["id"]
    assert put(loose, "cover.jpg", image()) == 409      # it would be the cover of every loose comic
    ann = person(client)
    assert ann.put(f"/api/uploads/{key}/files/cover.jpg", content=image()).status_code == 404
    for k in (key, loose):
        assert client.delete(f"/api/uploads/{k}").status_code == 204
    assert not (folders.mount / "uploads" / PIECES).exists()


@pytest.mark.parametrize("details", [{"title": " "}, {"title": "A", "series_index": -1}, {"title": "A", "guessed": ["year"]}, {}])
def test_details_that_are_refused(client, details):
    assert client.post("/api/uploads", json={"library": "uploads", "name": "a.cbz", "size": 5, "details": details}).status_code == 422


def test_leftover_covers_go_too(client, store, folders):
    key = client.post("/api/uploads", json={"library": "uploads", "name": "a.cbz", "size": 5, "details": {"title": "A"}}).json()["id"]
    client.put(f"/api/uploads/{key}/files/cover.jpg", content=image())
    Uploads(store, folders).tidy(time.time() + 25 * 3600)
    assert not (folders.mount / "uploads" / PIECES).exists()


def test_deleting_takes_its_files_and_empty_folders(client, folders):
    root = folders.mount / "uploads"
    first = card(client, files=BOTH).json()["id"]
    second = card(client, "b.cbz", comic(5), files=BOTH, title="Second", guessed=[]).json()["id"]
    assert client.delete(f"/api/comics/{first}/file").status_code == 204
    assert inside(root) == [f"Alan Moore/Lost Girls/Second/{n}" for n in ("b.cbz", "cover.jpg", "metadata.opf")]
    assert not (root / PLACE).exists()
    assert client.delete(f"/api/comics/{second}/file").status_code == 204
    assert inside(root) == [] and not (root / "Alan Moore").exists() and root.exists()


@pytest.mark.parametrize("change", ["another file", "another cover"])
def test_deleting_leaves_what_the_owner_put_there(client, folders, change):
    folder = folders.mount / "uploads" / PLACE
    key = card(client, files=BOTH).json()["id"]
    (folder / ("notes.txt" if change == "another file" else "cover.jpg")).write_bytes(b"theirs")
    assert client.delete(f"/api/comics/{key}/file").status_code == 204
    left = {"another file": ["cover.jpg", "metadata.opf", "notes.txt"], "another cover": ["cover.jpg"]}[change]
    assert inside(folder) == left


def test_deleted_and_sent_again_with_its_files(client, folders):
    """As one does with a comic that was added without them."""
    key = send(client, "lost.cbz", comic()).json()["id"]
    assert client.delete(f"/api/comics/{key}/file").status_code == 204
    assert card(client, files=OTHER).json()["id"] == key
    assert shown(client, key)[0] == "Lost Girls, Book 1"


def test_a_comic_that_comes_back_keeps_its_corrections(client):
    key = card(client, files=BOTH).json()["id"]
    client.put(f"/api/comics/{key}/details", json={"title": "Corrected"})
    client.delete(f"/api/comics/{key}/file")
    ann = person(client)        # may upload, but not edit
    assert card(ann, title="Hers", guessed=[]).json()["id"]
    assert shown(client, key)[0] == "Corrected"
    client.delete(f"/api/comics/{key}/file")
    card(client, title="Typed", guessed=[])
    assert shown(client, key)[0] == "Typed"


def test_a_known_comic_brings_nothing(client, folders):
    root = folders.mount / "uploads"
    card(client, files=BOTH)
    before = sums(root)
    assert card(client, files=BOTH, title="Else").json()["known"] is True
    assert sums(root) == before


@pytest.mark.parametrize("links", [True, False])
def test_a_folder_after_a_failure(client, folders, monkeypatch, links):
    root = folders.mount / "uploads"
    (root / "Alan Moore").mkdir()
    if not links:
        def none(*_):
            raise OSError("no links")
        monkeypatch.setattr("panelglide.uploads.os.link", none)
    real, calls = module.add, []

    def fails(*args, **more):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **more)
    monkeypatch.setattr(module, "add", fails)
    with pytest.raises(sqlite3.OperationalError):
        card(client, files=BOTH)
    assert not (root / "Alan Moore/Lost Girls").exists() and (root / "Alan Moore").exists()
    key = next((root / PIECES).glob("*.json")).stem
    assert client.post(f"/api/uploads/{key}/finish").status_code == 200
    assert inside(root) == [f"{PLACE}/{n}" for n in ("cover.jpg", "lost.cbz", "metadata.opf")]


def with_info(colour, **values):
    """A comic with a ComicInfo.xml."""
    out = io.BytesIO(comic(colour))
    with zipfile.ZipFile(out, "a") as z:
        z.writestr("ComicInfo.xml", "<ComicInfo>" + "".join(f"<{k}>{v}</{k}>" for k, v in values.items()) + "</ComicInfo>")
    return out.getvalue()


def test_the_folder_follows_what_the_files_say(client, folders):
    data = with_info(90, Title="Told", Series="Saga", Number="2", Writer="Ann One")
    r = card(client, "x.cbz", data, title="x", authors=[], series="", series_index=None).json()
    assert inside(folders.mount / "uploads") == ["Ann One/Saga/Told/x.cbz"] and r["place"] == "Ann One/Saga/Told/"
    other = with_info(91, Title="Told", Series="Saga", Writer="Ann One")
    card(client, "y.cbz", other, title="Typed", authors=[], series="", series_index=None, guessed=["authors", "series", "series_index"])
    assert "Ann One/Saga/Typed/y.cbz" in inside(folders.mount / "uploads")
    card(client, "z.cbz", comic(92), {"metadata.opf": OPF}, title="z", authors=[], series="", series_index=None)
    assert "Alan Moore, Melinda Gebbie/Lost Girls/Lost Girls, Book 1/z.cbz" in inside(folders.mount / "uploads")


def test_not_through_a_link_inside_the_library(client, folders):
    root = folders.mount / "uploads"
    (root / "real").mkdir()
    try:
        (root / "Alan Moore").symlink_to(root / "real", target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    assert card(client).status_code == 409      # scans do not follow links
    assert list((root / "real").iterdir()) == []


@pytest.mark.parametrize("faster", [False, True])
def test_typed_details_of_someone_who_may_not_edit_survive(client, store, folders, monkeypatch, faster):
    """Also when saving them failed at first, or a scan saw the file before."""
    ann, real, calls = person(client), scanning.change if not faster else module.add, []

    def first(*args, **more):
        calls.append(1)
        if faster:
            scan(store, folders, "uploads")
        elif len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **more)
    monkeypatch.setattr(module if faster else scanning, "add" if faster else "change", first)
    data = with_info(93, Title="FromFile")
    if faster:
        key = card(ann, data=data, title="Typed", guessed=[]).json()["id"]
    else:
        with pytest.raises(sqlite3.OperationalError):
            card(ann, data=data, title="Typed", guessed=[])
        assert titles(client) == []
        upload = next((folders.mount / "uploads" / PIECES).glob("*.json")).stem
        key = ann.post(f"/api/uploads/{upload}/finish").json()["id"]
    assert shown(client, key)[0] == "Typed"


def test_a_taken_folder_tells_nothing(client, store, folders):
    card(client, "a.cbz", comic(94), title="Kinbaku", authors=[], series="", series_index=None)
    ann = person(client, edit=True)
    r = card(ann, "b.cbz", comic(95), title="Kinbaku", authors=[], series="", series_index=None).json()
    assert "(2)" not in str(r)
    for _ in range(2):
        assert "(2)" not in ann.get(f"/api/comics/{r['id']}/details").text
        scan(store, folders, "uploads")
    assert client.get(f"/api/comics/{r['id']}/details").json()["values"]["authors"] == []


def test_a_title_that_is_also_a_series(client, folders):
    root = folders.mount / "uploads"
    first = card(client, files=BOTH, title="Saga", authors=["A"], series="", guessed=[]).json()["id"]
    second = card(client, "b.cbz", comic(96), files=BOTH, title="Two", authors=["A"], series="Saga", guessed=[]).json()["id"]
    assert client.delete(f"/api/comics/{first}/file").status_code == 204
    assert inside(root) == [f"A/Saga/Two/{n}" for n in ("b.cbz", "cover.jpg", "metadata.opf")]
    assert client.delete(f"/api/comics/{second}/file").status_code == 204
    assert inside(root) == [] and not (root / "A").exists()


def teen(tmp_path):
    """A comic whose own file says Teen."""
    from test_comicinfo import with_info
    with_info(tmp_path / "m.cbz", "<ComicInfo><Title>Mature</Title><AgeRating>Teen</AgeRating></ComicInfo>")
    return (tmp_path / "m.cbz").read_bytes()


@pytest.mark.parametrize("deleted", [False, True])
def test_the_admins_age_rating_counts_for_the_same_file_sent_again(client, tmp_path, deleted):
    from test_access import titles
    data = teen(tmp_path)
    key = send(client, "m.cbz", data).json()["id"]
    kid = person(client, age_limit=13)
    assert titles(kid) == ["Mature"]
    assert client.put("/api/ages", json={"comics": [key], "age": 18}).status_code == 204
    if deleted:
        assert client.delete(f"/api/comics/{key}/file").status_code == 204
    send(kid, "again.cbz", data)
    assert titles(kid) == []
    assert "Mature" in titles(client)


def test_never_into_a_folder_that_scans_skip(client, store, folders):
    root = folders.mount / "uploads"
    (root / "Alan Moore").mkdir()
    (root / "Alan Moore" / ".ignore").touch()
    key = card(client).json()["id"]
    assert inside(root) == ["Alan Moore (2)/Lost Girls/Lost Girls 1/lost.cbz", "Alan Moore/.ignore"]
    scan(store, folders, "uploads")
    assert not client.get(f"/api/comics/{key}").json()["missing"]
