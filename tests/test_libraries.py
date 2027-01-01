import errno
import os
import shutil
import threading
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from helpers import Detector, make_comic, rows, sign_in
from PIL import Image

from panelglide import scanner as scanner_module, worker
from panelglide.catalog import count_pages
from panelglide.finders import Finders
from panelglide.libraries import Folders
from panelglide.scan import _set_kind, scan
from panelglide.store import Store
from panelglide.web import Scanner, create_app

NEW = "a longer one"


@pytest.fixture
def folders(library, tmp_path):
    """The mount: the folder `comics` is a library already, `manga` and `empty` can be added."""
    make_comic(tmp_path / "manga" / "S" / "Saga Vol. 1 (5)" / "saga.cbz", colour=50)
    make_comic(tmp_path / "manga" / "O" / "Other Vol. 3 (2)" / "copy.cbz", colour=51)
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "empty").mkdir()
    make_comic(tmp_path / "loose.cbz", colour=52)     # beside the folders: in no library
    return Folders(tmp_path)


@pytest.fixture
def client(store, folders):
    scanner = Scanner(store, folders)
    scanner.start = scanner.run         # at once, for the tests
    scanner.run()
    c = TestClient(create_app(store, folders, "secret", scanner=scanner))
    sign_in(c)
    return c


def add(client, folder="manga", name="Manga"):
    r = client.post("/api/libraries", json={"name": name, "folder": folder})
    return r.json()["id"] if r.status_code == 200 else r.status_code


def titles(c, library=None):
    return [x["title"] for x in c.get("/api/comics", params={"library": library} if library else {}).json()]


def test_folders_that_can_be_added(client, folders, tmp_path):
    assert client.get("/api/libraries").json() == {
        "libraries": [{"id": "main", "name": "Comics", "folder": "comics", "comics": 2, "upload": True, "books": 0, "finding": False, "left_out": 0, "missing": 0, "skipped": 0, "scanning": False, "in_line": False, "chapters": None, "columns": [], "error": None}],
        "available": ["data", "empty", "manga"],
        "writable": True, "scan_hours": 24, "largest_page": 100}
    for folder in ("..", "../comics", "manga/S", ".hidden", "none", "", str(tmp_path), "loose.cbz", "/uploads"):
        assert add(client, folder) == 409, folder
    key = add(client)
    assert len(titles(client, key)) == 2 and len(titles(client, "main")) == 2 and len(titles(client)) == 4
    assert client.get("/api/libraries").json()["available"] == ["data", "empty"]
    assert add(client, "empty", "MANGA") == 409
    assert client.put(f"/api/libraries/{key}", json={"name": "Comics"}).status_code == 409
    assert client.put(f"/api/libraries/{key}", json={"name": "Mangas"}).status_code == 204
    assert [one["name"] for one in client.get("/api/me").json()["libraries"]] == ["Comics", "Mangas"]


def test_files_beside_the_folders_are_in_no_library(client):
    assert "loose" not in {c["title"] for c in client.get("/api/comics").json()}


def test_without_a_mount(tmp_path):
    assert Folders(tmp_path / "none").available([]) == []
    assert not Folders(tmp_path).there("") and not Folders(tmp_path).there("/uploads")


def test_the_same_series_in_two_libraries_is_two_series(client):
    key = add(client)
    others = [c for c in client.get("/api/comics").json() if c["series_key"] == "other"]
    assert [(c["position"], c["library"]) for c in others] in ([(0, "main"), (0, key)], [(0, key), (0, "main")])
    body = {"library": key, "key": "other", "direction": "rtl"}
    assert client.put("/api/series/direction", json=body).status_code == 204
    assert {c["library"]: c["direction"] for c in client.get("/api/comics").json() if c["series_key"] == "other"} == {"main": "ltr", key: "rtl"}
    assert client.get("/api/stats", params={"library": key}).json()["series"] == 2
    assert all(c["library"] == key for s in client.get("/api/home", params={"library": key}).json() for c in s["comics"])


def test_a_user_with_one_library(client):
    key = add(client)
    client.post("/api/users", json={"name": "Kid", "password": NEW, "tag_access": "all", "all_libraries": False, "libraries": [key]})
    kid = TestClient(client.app)
    sign_in(kid, NEW, "Kid")
    assert kid.get("/api/me").json()["libraries"] == [{"id": key, "name": "Manga", "upload": False}]
    assert len(titles(kid)) == 2 and titles(kid, "main") == [] and kid.get("/api/stats").json()["comics"] == 2
    hidden = next(c["id"] for c in client.get("/api/comics").json() if c["library"] == "main")
    assert kid.get(f"/api/comics/{hidden}").status_code == 404


def test_removing_hides_and_adding_again_brings_back(client, store, folders):
    key = add(client)
    comic = client.get("/api/comics", params={"library": key}).json()[0]["id"]
    client.put(f"/api/comics/{comic}/place", json={"page": 1})
    assert client.delete(f"/api/libraries/{key}").status_code == 204
    assert len(titles(client)) == 2 and client.get(f"/api/comics/{comic}").status_code == 404
    assert {one["id"]: one["counts"] for one in client.get("/api/status").json()["libraries"]} == {"main": {"queued": 2}}
    assert len(client.get("/api/me").json()["libraries"]) == 1
    store.set_finding(True)
    claimed = [store.claim()["library"], store.claim()["library"], store.claim()]
    assert claimed == ["main", "main", None]
    assert (folders.mount / "manga").is_dir()
    assert add(client, name="Again") == key
    assert client.get(f"/api/comics/{comic}").json()["place"]["page"] == 1


def test_a_library_that_is_not_there_leaves_the_others_alone(client, store, folders, tmp_path):
    key = add(client)
    shutil.move(folders.mount / "manga", tmp_path / "away")
    make_comic(folders.mount / "comics" / "New (7)" / "new.cbz", colour=70)
    client.post("/api/scan")
    assert len(titles(client, "main")) == 3 and not any(c["missing"] for c in client.get("/api/comics").json())
    found = {one["id"]: one["error"] for one in client.get("/api/libraries").json()["libraries"]}
    assert found == {"main": None, key: "The library folder is not there"}
    assert {one["id"]: one["error"] for one in client.get("/api/status").json()["libraries"]} == found
    # A scan of one says nothing about the other
    assert client.post("/api/libraries/main/scan").status_code == 202
    assert {one["id"]: one["error"] for one in client.get("/api/status").json()["libraries"]} == found
    shutil.move(tmp_path / "away", folders.mount / "manga")
    client.post(f"/api/libraries/{key}/scan")
    assert not any(one["error"] for one in client.get("/api/status").json()["libraries"])


@pytest.mark.parametrize("first", ["main", "manga"])
def test_a_file_moved_to_another_library_keeps_everything(client, store, folders, first):
    key = add(client)
    comic = rows(store)["Good, Vol. 1"]["id"]
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [comic], "tagged": True})
    client.put(f"/api/comics/{comic}/place", json={"page": 1})
    shutil.move(folders.mount / "comics" / "A" / "Good (1)", folders.mount / "manga" / "Good (1)")
    for one in ("main", key) if first == "main" else (key, "main"):
        scan(store, folders, one)
    moved = client.get(f"/api/comics/{comic}").json()
    assert (moved["library"], moved["missing"], moved["place"]["page"], moved["tags"]) == (key, False, 1, [tag])
    assert len(titles(client)) == 4


def test_a_copy_in_another_library_is_another_comic(client, store, folders):
    key = add(client)
    shutil.copytree(folders.mount / "comics" / "A" / "Good (1)", folders.mount / "manga" / "Good (1)")
    scan(store, folders, key)
    assert titles(client).count("Good, Vol. 1") == 2


def test_a_copy_in_another_library_has_no_tags_yet(client, store, folders):
    """They could show it to someone who may only see that tag, before anyone has looked at it."""
    key = add(client)
    comic = rows(store)["Good, Vol. 1"]["id"]
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [comic], "tagged": True})
    shutil.copytree(folders.mount / "comics" / "A" / "Good (1)", folders.mount / "manga" / "Good (1)")
    scan(store, folders, key)
    copy = next(c["id"] for c in client.get("/api/comics", params={"library": key}).json() if c["title"] == "Good, Vol. 1")
    assert copy != comic
    assert client.get(f"/api/comics/{copy}").json()["tags"] == []


def test_pages_and_panels_come_from_the_right_folder(client, store, folders):
    key = add(client)
    comic = client.get("/api/comics", params={"library": key}).json()[0]["id"]
    assert client.get(f"/api/comics/{comic}/pages/0").status_code == client.get(f"/api/comics/{comic}/cover").status_code == 200
    store.set_finding(True)
    store.bump(comic)
    worker.process(store, folders, store.claim(), Detector())
    assert store.comic(comic)["state"] == "done"


def test_a_scan_asked_for_during_a_scan_follows_it(store, library, monkeypatch):
    scanner, seen = Scanner(store, library.parent), []

    def fake(*_):
        seen.append(1)
        if len(seen) == 1:
            scanner.run()
        return {}
    monkeypatch.setattr("panelglide.scanner.scan", fake)
    scanner.run()
    assert len(seen) == 2 and not store.get("scan")["active"]


def test_everything_moved_out_of_a_library_waits_until_that_one_is_removed(client, store, folders):
    """An empty folder can also be one that is not mounted, so the files are neither taken over nor added as new."""
    key = add(client)
    good = rows(store)["Good, Vol. 1"]["id"]
    tag = client.post("/api/tags", json={"name": "Adult"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [good], "tagged": True})
    client.put(f"/api/comics/{good}/place", json={"page": 1})
    for one in list((folders.mount / "comics").iterdir()):
        shutil.move(one, folders.mount / "manga" / one.name)
    for _ in range(2):
        client.post("/api/scan")
        assert len(titles(client, key)) == 2 and len(titles(client)) == 4
    error = next(one["error"] for one in client.get("/api/libraries").json()["libraries"] if one["id"] == key)
    assert "2 files" in error and "Comics" in error
    assert client.delete("/api/libraries/main").status_code == 204      # scans again
    found = client.get(f"/api/comics/{good}").json()
    assert (found["library"], found["tags"], found["place"]["page"]) == (key, [tag], 1)
    assert len(titles(client)) == 4
    assert all(one["error"] is None for one in client.get("/api/libraries").json()["libraries"])


@pytest.mark.parametrize("left", ["nothing", "empty"])
def test_comics_of_a_library_that_is_not_there_wait(client, store, folders, tmp_path, left):
    key = add(client)
    shutil.move(folders.mount / "manga", tmp_path / "away")
    if left == "empty":
        (folders.mount / "manga").mkdir()
    store.set_finding(True)
    claimed = []
    while comic := worker.take(store, folders):
        claimed.append(comic["library"])
    assert claimed == ["main", "main"]
    # gone between taking it and reading it
    comic = store.claim()
    assert comic["library"] == key
    worker.process(store, folders, comic, Detector())
    assert store.comic(comic["id"])["state"] == "queued"
    if left == "empty":
        (folders.mount / "manga").rmdir()
    shutil.move(tmp_path / "away", folders.mount / "manga")
    assert worker.take(store, folders)["library"] == key


def test_the_name_of_a_library_with_only_hidden_comics_is_not_told(client, store):
    manga = add(client)
    tag = store.save_tag("Kid")
    store.save_user(name="Kid", password=NEW, tags=[tag])
    kid = TestClient(client.app)
    sign_in(kid, NEW, "Kid")

    def names():
        return [one["name"] for one in kid.get("/api/me").json()["libraries"]]
    assert names() == []
    store.tag(tag, [client.get("/api/comics", params={"library": manga}).json()[0]["id"]], True)
    assert names() == ["Manga"]
    store.save_user(store.user_named("Kid")["id"], tag_access="except")
    assert names() == ["Comics", "Manga"]
    store.save_user(store.user_named("Kid")["id"], tag_access="all")
    add(client, "empty", "Empty")
    assert names() == ["Comics", "Empty", "Manga"]


def test_after_the_upgrade_comics_moved_into_a_folder_keep_everything(store, library, tmp_path):
    """Before version 9 the whole mount was one library. Its comics come over when they are moved into a folder of it."""
    scan(store, library.parent)
    comic = next(iter(rows(store).values()))
    with store.db() as db:
        db.execute("INSERT INTO progress (user_id, comic_id, page, panel, updated) VALUES ('admin', ?, 4, 1, 9)", (comic["id"],))
        db.execute("UPDATE libraries SET folder='', removed=1 WHERE id='main'")     # as the upgrade leaves it
        db.execute("INSERT INTO users (id, name, all_libraries, tag_access) VALUES ('kid', 'Kid', 0, 'all')")
        db.execute("INSERT INTO user_libraries VALUES ('kid', 'main')")
    c = TestClient(create_app(store, Folders(tmp_path), "secret"))
    sign_in(c)
    assert c.get("/api/libraries").json()["available"] == ["comics", "data"]
    key = c.post("/api/libraries", json={"name": "Comics", "folder": "comics"}).json()["id"]
    scan(store, Folders(tmp_path), key)
    moved = store.comic(comic["id"])
    assert moved["library"] == key and moved["path"] == comic["path"]
    assert next(x for x in c.get("/api/comics").json() if x["id"] == comic["id"])["place"]["page"] == 4
    assert [one["id"] for one in store.libraries(store.user("kid"))] == [key]     # who had the old library has the new one


def test_a_folder_that_leads_out_of_the_mount_is_no_library(tmp_path):
    mount, outside = tmp_path / "mount", tmp_path / "outside"
    (mount / "real").mkdir(parents=True)
    outside.mkdir()
    try:
        (mount / "out").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("links cannot be made here")
    folders = Folders(mount)
    assert folders.available([]) == ["real"]
    assert folders.root("out") == folders.root("") and folders.root("real") == mount / "real"
    assert folders.root("C:x") == folders.root("")


def test_a_new_folder_becomes_a_library(client, tmp_path):
    r = client.post("/api/libraries", json={"name": "For the kids", "folder": "Kids", "new": True})
    assert r.status_code == 200 and (tmp_path / "Kids").is_dir()
    assert [one["name"] for one in client.get("/api/me").json()["libraries"]] == ["Comics", "For the kids"]
    assert titles(client, r.json()["id"]) == []
    (tmp_path / "loose.txt").write_text("x")
    for folder in ("", ".x", "a/b", "a\\b", "c:x", "..", "comics", "Kids", "loose.cbz", "loose.txt", "x" * 101):
        r = client.post("/api/libraries", json={"name": f"N {folder[:20]}", "folder": folder, "new": True})
        assert r.status_code in (409, 422), folder
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_dir() and not p.name.startswith(".")) == [
        "Kids", "comics", "data", "empty", "manga"]


def test_no_new_folder_in_a_mount_the_app_may_only_read(client, tmp_path, monkeypatch):
    monkeypatch.setattr(Folders, "writable", lambda self: False)
    assert client.get("/api/libraries").json()["writable"] is False
    assert client.post("/api/libraries", json={"name": "Kids", "folder": "Kids", "new": True}).status_code == 409
    assert not (tmp_path / "Kids").exists()


def test_the_version_is_that_of_the_web_app(store, folders, tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("one")
    c = TestClient(create_app(store, folders, "secret", static=static))
    first = c.get("/api/health").json()["version"]
    (static / "index.html").write_text("two")
    assert first and c.get("/api/health").json()["version"] not in (None, first)


def test_a_new_folder_is_not_left_when_the_library_cannot_be_added(client, store, tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(store, "name_library", broken)
    with pytest.raises(OSError):
        client.post("/api/libraries", json={"name": "Kids", "folder": "Kids", "new": True})
    assert not (tmp_path / "Kids").exists()


def test_a_folder_name_too_long_for_the_disk(client, tmp_path):
    r = client.post("/api/libraries", json={"name": "Long", "folder": "漫画" * 50, "new": True})
    assert r.status_code == 409 and r.json()["detail"] == "That folder name is too long"
    assert not any(p.name.startswith("漫画") for p in tmp_path.iterdir())


def test_the_same_file_in_two_old_libraries_keeps_all_that_was_read(store, library, tmp_path):
    """Before version 9 a folder could be its own library and a folder of the whole mount: two comics of one file."""
    scan(store, library.parent)
    comic = next(iter(rows(store).values()))
    twin = {**comic, "id": "twin", "library": "old", "path": comic["path"].split("/", 1)[-1]}
    with store.db() as db:
        db.execute("UPDATE libraries SET folder='', removed=1 WHERE id='main'")
        db.execute("INSERT INTO libraries (id, name, folder, removed) VALUES ('old', 'Old', '/libraries/comics', 1)")
        db.execute(f"INSERT INTO comics ({', '.join(twin)}) VALUES ({', '.join('?' * len(twin))})", list(twin.values()))
        db.execute("INSERT INTO progress (user_id, comic_id, page, panel, updated) VALUES ('admin', ?, 2, 0, 5)", (comic["id"],))
        db.execute("INSERT INTO progress (user_id, comic_id, page, panel, updated) VALUES ('admin', 'twin', 7, 1, 8)")
        db.execute("INSERT INTO reading VALUES ('admin', ?, '2026-01-01', 60, 3)", (comic["id"],))
        db.execute("INSERT INTO reading VALUES ('admin', 'twin', '2026-01-01', 30, 2)")
        db.execute("INSERT INTO reading VALUES ('admin', 'twin', '2026-01-02', 10, 1)")
        db.execute("INSERT INTO finishes VALUES ('admin', 'twin', 7)")
        db.execute("INSERT INTO tags (id, name) VALUES ('t', 'T')")
        db.execute("INSERT INTO tagged VALUES ('twin', 't')")
    c = TestClient(create_app(store, Folders(tmp_path), "secret"))
    sign_in(c)
    key = c.post("/api/libraries", json={"name": "Comics", "folder": "comics"}).json()["id"]
    scan(store, Folders(tmp_path), key)
    moved = next(x for x in c.get("/api/comics").json() if x["id"] in (comic["id"], "twin"))
    assert moved["place"]["page"] == 7        # the newer place
    with store.db() as db:
        mine = moved["id"]
        assert [tuple(r) for r in db.execute("SELECT day, seconds, pages FROM reading WHERE comic_id=? ORDER BY day", (mine,))] == [
            ("2026-01-01", 90, 5), ("2026-01-02", 10, 1)]
        assert db.execute("SELECT count(*) FROM finishes WHERE comic_id=?", (mine,)).fetchone()[0] == 1
        assert [tuple(r) for r in db.execute("SELECT tag_id FROM tagged WHERE comic_id=?", (mine,))] == [("t",)]
        other = ({comic["id"], "twin"} - {mine}).pop()
        assert not db.execute("SELECT 1 FROM progress WHERE comic_id=? UNION ALL SELECT 1 FROM reading WHERE comic_id=?", (other, other)).fetchall()


def test_a_copy_in_a_library_removed_since_version_9_stays_apart(store, library, tmp_path):
    scan(store, library.parent)
    comic = next(iter(rows(store).values()))
    twin = {**comic, "id": "copy", "library": "gone"}
    with store.db() as db:
        db.execute("UPDATE libraries SET folder='', removed=1 WHERE id='main'")
        db.execute("INSERT INTO libraries (id, name, folder, removed) VALUES ('gone', 'Gone', 'gone', 1)")
        db.execute(f"INSERT INTO comics ({', '.join(twin)}) VALUES ({', '.join('?' * len(twin))})", list(twin.values()))
        db.execute("INSERT INTO progress (user_id, comic_id, page, panel, updated) VALUES ('admin', 'copy', 7, 1, 8)")
    key = store.name_library("Comics", folder="comics")
    scan(store, Folders(tmp_path), key)
    with store.db() as db:
        assert [tuple(r) for r in db.execute("SELECT comic_id FROM progress")] == [("copy",)]


# --- looking for panels, by library ---

def finding(client):
    return {one["id"]: one["running"] for one in client.get("/api/status").json()["libraries"]}


def test_start_and_pause_one_library(client, store, folders):
    key = add(client)
    assert finding(client) == {"main": False, key: False}       # a new one waits for Start
    assert worker.take(store, folders) is None
    assert client.put(f"/api/libraries/{key}/finding", json={"running": True}).status_code == 204
    assert finding(client) == {"main": False, key: True}
    claimed = []
    while comic := worker.take(store, folders):
        claimed.append(comic["library"])
    assert claimed == [key, key]
    assert client.put("/api/libraries/nope/finding", json={"running": True}).status_code == 404


def test_a_pause_stops_only_that_library(client, store, folders):
    key = add(client)
    store.set_finding(True)
    comic = store.claim()
    other = key if comic["library"] == "main" else "main"
    store.set_finding(False, other)
    worker.process(store, folders, comic, Detector())
    assert store.comic(comic["id"])["state"] == "done"      # the other one was paused
    store.set_finding(True)
    comic = store.claim()
    worker.process(store, folders, comic, Detector(lambda: store.set_finding(False, comic["library"])))
    assert store.comic(comic["id"])["state"] == "queued"
    assert store.finding() and store.claim()["library"] != comic["library"]


def test_a_removed_library_keeps_nothing_running(client, store):
    key = add(client)
    store.set_finding(True, key)
    client.delete(f"/api/libraries/{key}")
    assert not store.finding() and not store.finding(key)
    assert add(client) == key and not store.finding(key)


def test_a_scan_of_one_library(client, folders):
    key = add(client)
    for name in ("comics", "manga"):
        make_comic(folders.mount / name / "New (7)" / "new.cbz", colour=70 if name == "manga" else 71)
    client.post(f"/api/libraries/{key}/scan")
    assert (len(titles(client, "main")), len(titles(client, key))) == (2, 3)
    client.post("/api/scan")
    assert len(titles(client, "main")) == 3


def test_scans_asked_for_during_a_scan(client, store, folders, monkeypatch):
    key = add(client)
    scanner, seen = Scanner(store, folders), []

    def fake(_, __, library, panels):
        seen.append(library)
        if len(seen) == 1:
            scanner.run(key)
            assert scanner.waits(key) and scanner.in_line(key)
            assert scanner.waits("main") and not scanner.in_line("main")
        else:
            assert scanner.waits(key) and not scanner.in_line(key) and not scanner.waits("main")
        return {}
    monkeypatch.setattr("panelglide.scanner.scan", fake)
    scanner.run("main")
    assert seen == ["main", key] and not scanner.waits(key)


def test_a_scan_of_all_says_which_library_it_is_at(client, store, folders, monkeypatch):
    key, seen = add(client), []
    scanner = Scanner(store, folders)
    monkeypatch.setattr("panelglide.scanner.scan", lambda _, __, library, *___: seen.append([(scanner.waits(one), scanner.in_line(one)) for one in ("main", key)]) or {})
    scanner.run()
    waiting, going, done = (True, True), (True, False), (False, False)
    order = [one["id"] for one in store.libraries()]
    assert seen == ([[going, waiting], [done, going]] if order[0] == "main" else [[waiting, going], [going, done]])
    assert not scanner.waits("main") and not scanner.waits(key) and not scanner.in_line(key)


def test_the_upload_page_asks_about_its_own_library(client, store):
    key = add(client)
    store.set_finding(True, key)
    paused = {one: client.get("/api/uploads", params={"library": one}).json()["paused"] for one in ("main", key)}
    assert paused == {"main": True, key: False}


def test_starting_a_library_that_was_just_removed(client, store):
    key = add(client)
    client.delete(f"/api/libraries/{key}")
    store.set_finding(True, key)        # asked for before it went
    store.set_finding(True)
    assert add(client) == key and not store.finding(key)


def test_an_old_error_goes_when_the_library_is_scanned_again(client, store, folders, monkeypatch):
    key = add(client)
    store.set("scan", {"active": False, "errors": {key: "old", "main": "other"}})
    seen = []
    monkeypatch.setattr("panelglide.scanner.scan", lambda *_: seen.append(store.get("scan")["errors"]) or {})
    Scanner(store, folders).run(key)
    assert seen == [{"main": "other"}] and store.get("scan")["errors"] == {"main": "other"}


def test_models_that_do_not_load_pause_every_library(client, store, folders, monkeypatch):
    add(client)

    class Stop(threading.Event):
        def wait(self, timeout=None):
            self.set()

    def broken(*_):
        raise RuntimeError("no models")
    monkeypatch.setattr(worker, "Pair", broken)
    monkeypatch.setattr(worker.threading, "Event", Stop)
    monkeypatch.setattr(worker.signal, "signal", lambda *_: None)
    store.set_finding(True)
    worker.run(store, folders, Finders(store.data / "models"))
    status = client.get("/api/status").json()
    assert not any(one["running"] for one in status["libraries"]) and status["worker"]["warning"] == "no models"
    assert {c["state"] for c in client.get("/api/comics").json()} == {"queued"}


def test_how_often_libraries_are_scanned(client, store, folders):
    hours = lambda: client.get("/api/libraries").json()["scan_hours"]
    assert hours() == 24
    assert client.put("/api/scan", json={"hours": 0}).status_code == 204 and hours() == 0
    assert client.put("/api/scan", json={"hours": 5}).status_code == client.put("/api/scan", json={"hours": -1}).status_code == 422
    assert hours() == 0
    assert Store(store.data).get("scan_hours") == 0      # kept


def test_how_large_a_page_may_be(client, store, library):
    with zipfile.ZipFile(library / "large.cbz", "w") as z:
        for n, size in enumerate(((14_000, 13_000), (90, 120), (90, 120))):
            with z.open(f"{n}.png", "w") as f:
                Image.new("1", size).save(f, "PNG")
    scan(store, library.parent)
    key = rows(store)["large"]["id"]
    largest = lambda: client.get("/api/libraries").json()["largest_page"]
    page = lambda: client.get(f"/api/comics/{key}/pages/0?width=400").status_code
    def widths():
        client.post(f"/api/comics/{key}/process")
        while (comic := store.claim())["id"] != key:
            pass
        worker.process(store, library.parent, comic, Detector())
        return [p["width"] for p in store.read_panels(key)["pages"]]
    assert largest() == 100 and page() == 422 and widths() == [0, 90, 90]
    for wrong in (9, 10_001, 150.5, None):
        assert client.put("/api/largest-page", json={"megapixels": wrong}).status_code == 422
    assert client.put("/api/largest-page", json={"megapixels": 1000}).status_code == 204
    assert largest() == 1000 and page() == 200 and widths() == [14_000, 90, 90]
    assert Store(store.data).largest_page() == 1_000_000_000      # kept


def test_the_next_scan_follows_the_setting(store, folders, monkeypatch):
    now, scanner = [1000.0], Scanner(store, folders)
    monkeypatch.setattr("panelglide.scanner.time.monotonic", lambda: now[0])
    begun = now[0]
    assert scanner.left(begun) == 24 * 3600
    now[0] += 5 * 3600
    assert scanner.left(begun) == 19 * 3600
    scanner.every(1)
    assert scanner.left(begun) <= 0        # it is due at once
    scanner.every(0)
    assert scanner.left(begun) is None


def test_a_new_setting_counts_without_a_restart(store, folders, monkeypatch):
    scanner, seen = Scanner(store, folders), []
    scanner.every(0)
    monkeypatch.setattr(scanner, "run", lambda: seen.append(1))
    clock = [0.0]
    monkeypatch.setattr("panelglide.scanner.time.monotonic", lambda: clock[0])
    scanner.repeat()
    wait = lambda n: [time.sleep(0.01) for _ in range(300) if len(seen) < n]
    wait(1)
    assert len(seen) == 1       # as the app starts, also when it is off
    clock[0] = 7200.0
    time.sleep(0.05)
    assert len(seen) == 1
    scanner.every(1)
    wait(2)
    assert len(seen) == 2


def test_a_scan_counts_as_going_from_when_it_is_asked_for_until_it_is_done(store, folders, monkeypatch):
    scanner, go = Scanner(store, folders), threading.Event()
    monkeypatch.setattr("panelglide.scanner.scan", lambda *_: go.wait(5) and {})
    real = store.libraries
    monkeypatch.setattr(store, "libraries", lambda: go.wait(5) and real())      # before it says that it is active
    scanner.start("main")
    assert scanner.waits("main")
    time.sleep(0.1)
    assert scanner.waits("main") and not scanner.waits("other")
    go.set()
    for _ in range(300):
        if not scanner.waits("main") and not store.get("scan")["active"]:       # the second a moment later
            break
        time.sleep(0.01)
    assert not scanner.waits("main") and not store.get("scan")["active"]


def test_a_scan_that_another_one_took_along_is_not_done_again(store, folders, monkeypatch):
    scanner, seen, later = Scanner(store, folders), [], []
    monkeypatch.setattr(scanner, "_scan", lambda wanted, panels: seen.extend(wanted))
    monkeypatch.setattr("panelglide.scanner.threading.Thread", lambda target, args=(), daemon=None: type("T", (), {"start": lambda self: later.append(lambda: target(*args))})())
    scanner.start("main")
    scanner.run("other")        # before the thread of the first gets going
    later[0]()
    assert sorted(seen) == ["main", "other"]


def test_a_folder_whose_name_no_text_can_hold_is_not_offered(tmp_path):
    for name in ("good", "b\udce9"):
        (tmp_path / name).mkdir()
    assert Folders(tmp_path).available([]) == ["good"]


def quietly(client, key="main"):
    """A Rescan that leaves the panels for later."""
    assert client.post(f"/api/libraries/{key}/scan?panels=false").status_code == 202


def in_line(store):
    """The titles that the worker would take, which are done after this."""
    taken = []
    while comic := store.claim():
        taken.append(comic["title"])
        store.finish(comic, {"comic": {k: comic[k] for k in ("path", "size", "mtime", "fingerprint")}, "detector": "pair-1", "pages": []})
    return sorted(taken)


@pytest.fixture
def found(client, store, folders):
    """The panels of what is there are found, and the finder is on."""
    store.set_finding(True)
    assert len(in_line(store)) == 2
    make_comic(folders.mount / "comics" / "New (7)" / "new.cbz", colour=70)
    return client


def finder(client, key="main"):
    return next(one for one in client.get("/api/status").json()["libraries"] if one["id"] == key)


def test_a_rescan_can_leave_the_panels_of_what_it_finds_for_later(found, store, folders):
    old = store.comic(next(c for c in found.get("/api/comics").json() if c["state"] == "done")["id"])
    make_comic(folders.mount / "comics" / old["path"], colour=99)
    quietly(found)
    rows = found.get("/api/comics").json()
    assert len(rows) == 3 and sorted(c["state"] for c in rows) == ["done", "queued", "queued"]
    assert store.claim() is None and finder(found)["later"] == 2 and finder(found)["running"]
    for one in rows:
        assert found.get(f"/api/comics/{one['id']}").json()["finding"] == (one["state"] == "done")
    # A scan of all, as every day, does not take them after all
    found.post("/api/scan")
    assert store.claim() is None and finder(found)["later"] == 2
    # Nor is it for what comes later
    make_comic(folders.mount / "comics" / "Later (8)" / "later.cbz", colour=80)
    found.post("/api/scan")
    assert len(in_line(store)) == 1 and finder(found)["later"] == 2


def test_a_rescan_with_panels_takes_those_that_were_left(found, store):
    quietly(found)
    assert store.claim() is None
    assert found.post("/api/libraries/main/scan").status_code == 202
    assert finder(found)["later"] == 0 and len(in_line(store)) == 1


def test_switching_the_finder_on_takes_those_that_were_left(found, store):
    quietly(found)
    store.set_finding(False, "main")
    assert finder(found)["later"] == 1
    store.set_finding(True, "main")
    assert finder(found)["later"] == 0 and len(in_line(store)) == 1


def test_panels_can_be_found_of_one_that_was_left(found, store):
    quietly(found)
    one = next(c for c in found.get("/api/comics").json() if c["state"] == "queued")["id"]
    found.post(f"/api/comics/{one}/process")
    assert found.get(f"/api/comics/{one}").json()["finding"] and finder(found)["later"] == 0
    assert len(in_line(store)) == 1
    assert not store.get(f"later:{one}")        # so that a change to its file is as for any other


def test_a_rescan_without_panels_leaves_the_line_as_it_is(client, store, folders):
    """Those that waited before it was asked for, and what is in other libraries."""
    key = add(client)
    store.set_finding(True)
    waiting = len(client.get("/api/comics").json())
    make_comic(folders.mount / "comics" / "New (7)" / "new.cbz", colour=70)
    quietly(client)
    assert len(in_line(store)) == waiting and finder(client)["later"] == 1 and finder(client, key)["later"] == 0


def test_a_comic_that_comes_back_in_a_rescan_without_panels_waits_too(client, store, folders, tmp_path):
    store.set_finding(True)
    path = folders.mount / "comics" / store.comic(client.get("/api/comics").json()[0]["id"])["path"]
    shutil.move(path, tmp_path / "away.cbz")
    client.post("/api/scan")
    shutil.move(tmp_path / "away.cbz", path)
    quietly(client)
    assert finder(client)["later"] == 1 and len(in_line(store)) == 1


def test_a_rescan_without_panels_does_not_find_older_ones_again(found, store):
    with store.db() as db:
        db.execute("UPDATE comics SET splits=NULL, finder=NULL")
    quietly(found)
    assert store.claim() is None
    found.post("/api/libraries/main/scan")
    assert store.claim()


def test_a_changed_comic_that_was_in_line_stays_there(client, store, folders):
    store.set_finding(True)
    old = store.comic(client.get("/api/comics").json()[0]["id"])
    make_comic(folders.mount / "comics" / old["path"], colour=99)
    quietly(client)
    assert store.comic(old["id"])["fingerprint"] != old["fingerprint"]
    assert finder(client)["later"] == 0 and len(in_line(store)) == 2


def test_a_rescan_that_fails_takes_those_that_were_left_too(found, store, monkeypatch):
    quietly(found)

    def fails(*_):
        raise OSError("not there")
    monkeypatch.setattr("panelglide.scanner.scan", fails)
    found.post("/api/libraries/main/scan")
    assert finder(found)["error"] and finder(found)["later"] == 0 and len(in_line(store)) == 1


def test_a_scan_that_the_app_wants_of_one_library_takes_none_that_were_left(found, store, folders):
    """As when a title comes back from the trash."""
    quietly(found)
    make_comic(folders.mount / "comics" / "Back (8)" / "back.cbz", colour=80)
    Scanner(store, folders).run("main", None)
    assert finder(found)["later"] == 1 and len(in_line(store)) == 1


def test_nothing_waits_of_a_comic_that_was_a_book_meanwhile(found, store, folders):
    quietly(found)
    one = next(c for c in found.get("/api/comics").json() if c["state"] == "queued")["id"]
    with store.db() as db:
        _set_kind(db, one, {"kind": "book", "chapters": 1}, {"kind": "comic", "magazine": 0})
    assert not store.get(f"later:{one}")


@pytest.mark.parametrize("asked, quiet", [(["quiet"], True), (["app", "quiet"], True), (["quiet", "app"], True), (["app", "loud"], False), (["all", "quiet"], True), (["quiet", "all"], True), (["quiet", "loud"], False), (["loud", "quiet"], False)])
def test_of_scans_asked_for_during_a_scan_one_with_panels_counts(store, folders, monkeypatch, asked, quiet):
    scanner, seen = Scanner(store, folders), []

    def scan(store, folders, library, panels=True):
        if not seen:
            for one in asked:
                scanner.run(*{"quiet": ("main", False), "loud": ("main",), "app": ("main", None), "all": ()}[one])
        seen.append(panels)
        return {}
    monkeypatch.setattr("panelglide.scanner.scan", scan)
    scanner.run()
    assert seen == [True, not quiet]


def test_who_had_a_removed_library_does_not_get_another_one(client, store, tmp_path):
    kids, manga = add(client, "empty", "Kids"), add(client)
    make_comic(tmp_path / "empty" / "kid.cbz", colour=90)
    scan(store, Folders(tmp_path), kids)
    key = client.post("/api/users", json={"name": "Kid", "password": NEW, "all_libraries": False, "libraries": [kids], "tag_access": "all"}).json()["id"]
    kid = store.libraries(store.user(key))
    assert [one["id"] for one in kid] == [kids]
    (tmp_path / "empty" / "kid.cbz").rename(tmp_path / "manga" / "kid.cbz")
    assert client.delete(f"/api/libraries/{kids}").status_code == 204
    scan(store, Folders(tmp_path), manga)
    assert "kid" in titles(client, manga)
    assert store.libraries(store.user(key)) == [] and store.library(store.user(key)) == []


def test_pages_are_counted_after_a_scan(store, folders, tmp_path, monkeypatch):
    make_comic(tmp_path / "comics" / "Long.cbz", pages=5, colour=91)
    (tmp_path / "comics" / "damaged.cbz").write_bytes(b"nothing")
    scanner, asked, count = Scanner(store, folders), [], scanner_module.count_pages
    monkeypatch.setattr(scanner_module, "count_pages", lambda store, folders, comics, **more: asked.append([c["path"] for c in comics]) or count(store, folders, comics, **more))
    scanner.run()
    with store.db() as db:
        counted = dict(db.execute("SELECT c.path, f.pages FROM comics c LEFT JOIN files f ON f.fingerprint=c.fingerprint WHERE c.kind='comic'"))
    assert counted.pop("damaged.cbz") is None and counted["Long.cbz"] == 5 and all(counted.values())
    scanner.run()
    assert len(asked) == 1 and "damaged.cbz" in asked[0]       # each once, also what cannot be read


def test_pages_are_counted_once_a_share_is_back(store, folders, tmp_path):
    scan(store, folders)
    (tmp_path / "comics").rename(tmp_path / "away")
    scanner = Scanner(store, folders)
    scanner.run()
    assert len(store.uncounted()) == 2
    (tmp_path / "away").rename(tmp_path / "comics")
    scanner.run()
    assert not store.uncounted()


def test_pages_are_counted_after_a_share_went_away_meanwhile(store, folders, tmp_path, monkeypatch):
    scanner, count = Scanner(store, folders), scanner_module.count_pages

    def goes(*args, **more):
        (tmp_path / "comics").rename(tmp_path / "away")
        return count(*args, **more)
    monkeypatch.setattr(scanner_module, "count_pages", goes)
    scanner.run()
    assert len(store.uncounted()) == 2
    monkeypatch.setattr(scanner_module, "count_pages", count)
    (tmp_path / "away").rename(tmp_path / "comics")
    scanner.run()
    assert not store.uncounted()


def test_a_share_that_gives_errors_does_not_stop_the_count_of_others(store, folders, tmp_path, monkeypatch):
    make_comic(tmp_path / "comics" / "Stale.cbz", colour=92)
    scan(store, folders)
    real = os.stat

    def stat(path, *args, **more):
        if str(path).endswith("Stale.cbz"):
            raise OSError(errno.EIO, "stale")
        return real(path, *args, **more)
    monkeypatch.setattr(os, "stat", stat)
    monkeypatch.setattr("panelglide.scanner.scan", lambda *args, **more: {})
    Scanner(store, folders).run()
    monkeypatch.undo()
    assert [c["path"] for c in store.uncounted()] == ["Stale.cbz"]


def test_a_copy_that_is_gone_does_not_hide_the_count(store, folders, tmp_path):
    shutil.copy(tmp_path / "comics" / "A" / "Good (1)" / "good.cbz", tmp_path / "comics" / "copy.cbz")
    scan(store, folders)
    (tmp_path / "comics" / "copy.cbz").unlink()
    two = sorted((c for c in store.uncounted() if c["path"].endswith(("good.cbz", "copy.cbz"))), key=lambda c: c["path"] == "copy.cbz")
    assert len(two) == 2 and list(count_pages(store, folders, two).values()) == [2]


def test_a_count_that_fails_does_not_stop_the_scans(store, folders, monkeypatch, caplog):
    def fail(*args, **more):
        raise RuntimeError("no more room")
    monkeypatch.setattr(scanner_module, "count_pages", fail)
    scanner = Scanner(store, folders)
    scanner.run()
    scanner.run()
    assert caplog.text.count("were not counted") == 2 and caplog.text.count("RuntimeError: no more room") == 2


def test_the_status_says_that_queued_comics_wait_for_their_folder(client, folders):
    shelf = folders.root("comics")

    def away():
        return client.get("/api/status").json()["libraries"][0]["away"]
    assert away() is False
    gone = shelf.with_name("elsewhere")
    shelf.rename(gone)
    assert away() is True
    gone.rename(shelf)
    assert away() is False
