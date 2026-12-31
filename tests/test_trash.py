"""Moving titles to the trash, putting them back, and deleting them for good. Only on folders made for the test."""
import errno
import json
import os
import shutil
import threading
import time

import pytest
from fastapi.testclient import TestClient
from helpers import comic, make_comic, mount, read_only, rows, send, sign_in, sums

from panelglide import trash as module
from panelglide.libraries import Folders
from panelglide.scan import scan
from panelglide.trash import DAY, KEPT, TRASH, Trash
from panelglide.web import Scanner, create_app

FOLDER = "Someone/Title (7)"
MINE = {"Title - Someone.cbz", "Title - Someone.pdf", "cover.jpg", "metadata.opf"}


def scanned(store, library):
    assert scan(store, library.parent) is not None


@pytest.fixture
def at(store, library):
    folder = library / FOLDER
    make_comic(folder / "Title - Someone.cbz", pages=3)
    (folder / "metadata.opf").write_text("<package xmlns='http://www.idpf.org/2007/opf' xmlns:dc='http://purl.org/dc/elements/1.1/'>"
                                         "<metadata><dc:title>The Title</dc:title></metadata></package>", "utf-8")
    for name in ("cover.jpg", "Title - Someone.pdf"):
        (folder / name).write_bytes(name.encode())
    scanned(store, library)
    return folder


@pytest.fixture
def app(store, library, at):
    folders = Folders(library.parent)
    with TestClient(create_app(store, folders, "secret", scanner=Scanner(store, folders)), headers={"origin": "http://testserver"}) as c:
        sign_in(c)
        yield c


@pytest.fixture
def key(store, at):
    return rows(store)["The Title"]["id"]


@pytest.fixture
def bin(store, library, at):
    """The trash itself, without the web."""
    folders = Folders(library.parent)
    return Trash(store, folders, Scanner(store, folders))


def move(c, *keys, **more):
    r = c.post("/api/trash", json={"comics": keys, **more})
    assert r.status_code == 200, r.text
    return r.json()


def there(library):
    """Everything but what the app itself keeps there."""
    return {p: s for p, s in sums(library).items() if "/.panelglide" not in p}


def left(c):
    return c.get("/api/trash").json()["titles"]


def titles(c):
    return {x["title"] for x in c.get("/api/comics").json()}


# --- moving ---

def test_what_would_move_is_told_first(app, key, at, library):
    before = sums(library)
    told = app.post("/api/trash/look", json={"comics": [key]}).json()
    one, = told["titles"]
    assert (one["id"], one["title"], one["problem"]) == (key, "The Title", None)
    assert {f["name"] for f in one["files"]} == MINE and one["files"][0]["name"] == "Title - Someone.cbz"
    assert told["size"] == sum(f.stat().st_size for f in at.iterdir()) and told["calibre"] is False
    assert sums(library) == before
    (library / "metadata.db").write_bytes(b"x")
    assert app.post("/api/trash/look", json={"comics": [key]}).json()["calibre"] is True


def test_a_title_goes_and_comes_back_with_all_it_had(app, store, key, at, library):
    before = there(library)
    times = {f.name: f.stat().st_mtime_ns for f in at.iterdir()}
    app.put(f"/api/comics/{key}/place", json={"page": 1})
    app.put("/api/stars", json={"comics": [key], "stars": 4})
    done = move(app, key)
    assert [m["title"] for m in done["moved"]] == ["The Title"] and not done["refused"]
    assert not at.parent.exists() and "The Title" not in titles(app) and app.get(f"/api/comics/{key}").status_code == 404
    one, = left(app)
    assert (one["title"], one["library"], one["left"], one["problem"]) == ("The Title", "main", 30, None) and one["key"] == done["moved"][0]["key"]
    assert not any(scan(store, library.parent).values()) and "The Title" not in titles(app)
    assert app.post("/api/trash/back", json={"keys": [one["key"]]}).json() == {"back": 1, "refused": []}
    assert there(library) == before and times == {f.name: f.stat().st_mtime_ns for f in at.iterdir()}
    now = app.get(f"/api/comics/{key}").json()
    assert now["title"] == "The Title" and now["place"]["page"] == 1 and now["stars"] == 4
    assert not left(app) and not (library / TRASH).exists() and not any(scan(store, library.parent).values())


def test_what_is_not_part_of_the_title_stays(app, key, at):
    for name in ("strange.xyz", ".hidden", "Title - Someone.zip"):
        (at / name).write_bytes(b"mine")
    (at / "extras").mkdir()
    (at / "extras" / "a.jpg").write_bytes(b"mine")
    assert len(move(app, key)["moved"]) == 1
    assert {p.name for p in at.iterdir()} == {"strange.xyz", ".hidden", "Title - Someone.zip", "extras"} and (at / "extras" / "a.jpg").exists()


@pytest.mark.parametrize("other", ["Another.cbz", "Another.epub", "Another.pdf"])
def test_in_a_shared_folder_only_files_of_that_name_go(app, store, key, at, library, other):
    make_comic(at / other, pages=1, colour=77) if other.endswith("cbz") else (at / other).write_bytes(b"another book")
    scanned(store, library)
    move(app, key)
    assert {p.name for p in at.iterdir()} == {other, "cover.jpg", "metadata.opf"}


def test_two_titles_of_the_same_name_share_nothing(app, store, key, at, library):
    make_comic(at / "Title - Someone.cbr", colour=5)
    with store.db() as db:      # as a scan has it
        db.execute("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, added) VALUES ('twin','main',?,1,1,'f','Twin',1)", (f"{FOLDER}/Title - Someone.cbr",))
    move(app, key)
    assert {p.name for p in at.iterdir()} == {"Title - Someone.cbr", "cover.jpg", "metadata.opf", "Title - Someone.pdf"}


def test_a_comic_directly_in_the_library(app, store, library):
    make_comic(library / "Alone.cbz", colour=40)
    (library / "notes.txt").write_bytes(b"mine")
    scanned(store, library)
    move(app, rows(store)["Alone"]["id"])
    assert not (library / "Alone.cbz").exists() and (library / "notes.txt").exists() and library.is_dir()


def test_several_at_once_and_those_that_cannot_are_named(app, store, key, library):
    bad = rows(store)["Good, Vol. 1"]
    make_comic(library / bad["path"], pages=5)
    done = move(app, key, bad["id"], "none", rows(store)["Other Vol. 3"]["id"])
    assert {m["title"] for m in done["moved"]} == {"The Title", "Other Vol. 3"}
    assert {(r["id"], r["title"]) for r in done["refused"]} == {(bad["id"], "Good, Vol. 1"), ("none", "")} and all(r["problem"] for r in done["refused"])
    assert (library / bad["path"]).exists() and len(left(app)) == 2
    assert app.post("/api/trash", json={"comics": [str(n) for n in range(101)]}).status_code == 422


def test_the_same_title_twice_in_a_question(app, key):
    done = move(app, key, key)
    assert len(done["moved"]) == 1 and not done["refused"]


@pytest.mark.parametrize("how", ["replaced", "touched", "gone", "library away"])
def test_only_the_file_that_was_indexed(app, store, key, at, library, how):
    file = at / "Title - Someone.cbz"
    if how == "replaced":
        make_comic(file, pages=4)
    elif how == "touched":
        os.utime(file, (5, 5))
    elif how == "gone":
        file.unlink()
    else:
        library.rename(library.with_name("away"))
    seen = sums(library.parent)
    told = app.post("/api/trash/look", json={"comics": [key]}).json()["titles"][0]
    done = move(app, key)
    assert told["problem"] and not done["moved"] and done["refused"][0]["problem"] == told["problem"] and sums(library.parent) == seen
    assert not store.comic(key)["missing"]


def test_a_folder_that_can_only_be_read(app, key, at, library, monkeypatch):
    before = sums(library)
    read_only(monkeypatch, at)
    assert "only read" in move(app, key)["refused"][0]["problem"] and sums(library) == before
    monkeypatch.undo()
    read_only(monkeypatch, library)
    assert "only read" in move(app, key)["refused"][0]["problem"] and sums(library) == before


def link(at, target):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(at))
    else:
        at.symlink_to(target, target_is_directory=True)


def test_never_through_a_link(app, key, at, library, tmp_path):
    outside = tmp_path / "outside"
    shutil.move(at, outside)
    link(at, outside)
    before = sums(outside)
    try:
        assert move(app, key)["refused"] and sums(outside) == before
    finally:
        at.rmdir() if os.name == "nt" else at.unlink()


def test_not_into_a_trash_that_is_a_link(app, key, at, library, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    link(library / TRASH, outside)
    before = sums(at)
    try:
        assert move(app, key)["refused"] and sums(at) == before and not any(outside.iterdir())
    finally:
        (library / TRASH).rmdir() if os.name == "nt" else (library / TRASH).unlink()


def test_not_to_another_disk(app, key, library, monkeypatch):
    before = sums(library)
    monkeypatch.setattr(module, "_disk", lambda path: str(path))
    assert "another disk" in move(app, key)["refused"][0]["problem"] and sums(library) == before


def test_not_while_a_scan_goes_on(store, library, bin, key, monkeypatch):
    monkeypatch.setattr(module, "PATIENCE", .05)
    with bin.scanner.lock:
        before = sums(library)
        moved, refused = bin.move([key], store.user("admin"))
        assert not moved and "looked through" in refused[0]["problem"] and sums(library) == before
    assert bin.move([key], store.user("admin"))[0]


def test_a_scan_that_was_asked_for_meanwhile_is_done_after(store, library, bin, key):
    make_comic(library / "New.cbz", colour=99)
    with bin.scanner.paused():
        bin.scanner.run("main")
        assert "New" not in rows(store)
    until = time.time() + 10
    while "New" not in rows(store) and time.time() < until:
        time.sleep(.05)
    assert "New" in rows(store)


# --- when something goes wrong ---

def failing(monkeypatch, n):
    """The n-th move fails."""
    real, done = os.replace, []

    def replace(source, target, **more):
        if str(source).endswith(".tmp"):
            return real(source, target, **more)
        done.append(source)
        if len(done) == n:
            raise OSError(errno.EXDEV, "another disk")
        return real(source, target, **more)
    monkeypatch.setattr(os, "replace", replace)


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_a_failure_while_moving_changes_nothing(app, store, key, library, monkeypatch, n):
    before = there(library)
    with monkeypatch.context() as m:
        failing(m, n)
        assert move(app, key)["refused"]
    assert there(library) == before and not left(app) and not store.comic(key)["missing"] and not (library / TRASH).exists()
    assert not any(scan(store, library.parent).values())


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_a_failure_while_putting_back_changes_nothing(app, store, key, library, monkeypatch, n):
    one = move(app, key)["moved"][0]["key"]
    before = sums(library)
    with monkeypatch.context() as m:
        failing(m, n)
        r = app.post("/api/trash/back", json={"keys": [one]}).json()
    assert r["back"] == 0 and r["refused"][0]["problem"] and sums(library) == before and store.comic(key)["missing"] == 2 and len(left(app)) == 1
    assert app.post("/api/trash/back", json={"keys": [one]}).json()["back"] == 1


def test_a_failure_of_the_database_changes_nothing(store, library, bin, key, monkeypatch):
    before = there(library)
    monkeypatch.setattr(bin, "_note_down", lambda *_: (_ for _ in ()).throw(module.sqlite3.OperationalError("locked")))
    assert bin.move([key], store.user("admin"))[1] and there(library) == before and not store.comic(key)["missing"]


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("what", ["move", "back"])
def test_the_app_stopped_halfway(store, library, bin, key, monkeypatch, what, n):
    """Everything is as before, or all of it done, after the next start."""
    before = there(library)
    if what == "back":
        one = bin.move([key], store.user("admin"))[0][0]["key"]

    class Stopped(BaseException):
        pass
    real, done = os.replace, []

    def replace(source, target, **more):
        if not str(source).endswith(".tmp"):
            done.append(source)
            if len(done) == n:
                raise Stopped
        return real(source, target, **more)

    def down(*_, **__):
        raise Stopped
    with monkeypatch.context() as m:
        m.setattr(os, "replace", replace)
        m.setattr(bin, "_undo", down)
        if n == 5:
            m.setattr(bin, "_note_down" if what == "move" else "_note_back", down)
        with pytest.raises(Stopped):
            bin.move([key], store.user("admin")) if what == "move" else bin.back([one])
    again = Trash(store, bin.folders, Scanner(store, bin.folders))
    again.tidy()
    if what == "move":
        assert there(library) == before and not again.all()["titles"] and not store.comic(key)["missing"]
    else:
        assert again.all()["titles"] and store.comic(key)["missing"] == 2 and again.back([one])["back"] == 1
        assert there(library) == before and not store.comic(key)["missing"]


# --- putting back ---

def test_nothing_is_replaced(app, store, key, at, library):
    one = move(app, key)["moved"][0]["key"]
    at.mkdir(parents=True)
    (at / "cover.jpg").write_bytes(b"new")
    before = sums(library)
    r = app.post("/api/trash/back", json={"keys": [one]}).json()
    assert r["back"] == 0 and "cover.jpg" in r["refused"][0]["problem"] and sums(library) == before
    (at / "cover.jpg").unlink()
    assert app.post("/api/trash/back", json={"keys": [one]}).json()["back"] == 1


def test_the_same_file_was_added_again_meanwhile(app, store, key, at, library):
    data = (at / "Title - Someone.cbz").read_bytes()
    one = move(app, key)["moved"][0]["key"]
    (library / "Again.cbz").write_bytes(data)
    scanned(store, library)
    assert store.comic(key)["path"] == "Again.cbz" and not store.comic(key)["missing"]
    assert app.post("/api/trash/back", json={"keys": [one]}).json()["back"] == 1
    assert store.comic(key)["path"] == "Again.cbz" and (at / "Title - Someone.cbz").exists()
    scanned(store, library)
    assert len([r for r in rows_of(store) if not r["missing"] and r["path"] in ("Again.cbz", f"{FOLDER}/Title - Someone.cbz")]) == 2


def rows_of(store):
    with store.db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM comics")]


def test_an_upload_goes_to_the_trash_as_well(app, store, library):
    key = send(app, "One.cbz", comic(), library="main").json()["id"]
    one = move(app, key)["moved"][0]["key"]
    assert not (library / "One.cbz").exists() and app.delete(f"/api/comics/{key}/file").status_code in (404, 405)
    assert app.post("/api/trash/back", json={"keys": [one]}).json()["back"] == 1 and store.comic(key)["uploaded"]


def test_the_last_title_of_a_library(store, library, bin):
    shutil.rmtree(library / "A")
    shutil.rmtree(library / "B")
    shutil.rmtree(library / "Someone")
    make_comic(library / "Only.cbz", colour=3)
    scanned(store, library)
    assert bin.move([rows(store)["Only"]["id"]], store.user("admin"))[0]
    assert not any(scan(store, library.parent).values())      # and it is not taken for a folder that is not mounted


# --- for good ---

def test_deleting_for_good(app, store, key, at, library):
    one = move(app, key)["moved"][0]["key"]
    mine = library / TRASH / one / "files" / "of mine.txt"
    mine.write_bytes(b"put there by hand")
    assert app.post("/api/trash/empty", json={"keys": [one]}).json() == {"deleted": 1, "refused": []}
    assert not left(app) and mine.exists() and [p for p in (library / TRASH).rglob("*") if p.is_file()] == [mine]
    assert store.comic(key)["missing"] == 2 and app.post("/api/trash/back", json={"keys": [one]}).json()["back"] == 0


def test_a_file_that_changed_in_the_trash_is_kept(app, key, library):
    one = move(app, key)["moved"][0]["key"]
    (library / TRASH / one / "files" / "cover.jpg").write_bytes(b"something else entirely")
    before = sums(library)
    r = app.post("/api/trash/empty", json={"keys": [one]}).json()
    assert r["deleted"] == 0 and "cover.jpg" in r["refused"][0]["problem"] and sums(library) == before


def test_a_trash_that_was_emptied_by_hand(app, key, library):
    one = move(app, key)["moved"][0]["key"]
    shutil.rmtree(library / TRASH)
    assert "not there" in app.post("/api/trash/back", json={"keys": [one]}).json()["refused"][0]["problem"]
    assert app.post("/api/trash/empty", json={"keys": [one]}).json()["deleted"] == 1 and not left(app)


def daily(bin, start, days):
    """The app runs, and looks once a day."""
    for n in range(days + 1):
        bin.tidy(start + n * DAY)


def test_it_empties_itself_after_30_days(store, library, bin, key):
    bin.tidy()
    bin.move([key], store.user("admin"))
    start = time.time()
    daily(bin, start, 29)
    assert bin.all()["titles"] and (library / TRASH).exists()
    bin.tidy(start + 30 * DAY + 60)
    assert not bin.all()["titles"] and not (library / TRASH).exists() and KEPT == 30 * DAY


@pytest.mark.parametrize("why", ["the app was off", "the library was away", "the library was removed"])
def test_after_an_absence_it_stays_one_more_day(store, library, bin, key, why):
    bin.tidy()
    bin.move([key], store.user("admin"))
    start = time.time()
    if why == "the library was away":
        away = library.rename(library.with_name("away"))
        daily(bin, start, 40)
        away.rename(library)
    elif why == "the library was removed":
        store.remove_library("main")
        daily(bin, start, 40)
        assert not bin.all()["titles"]
        with store.db() as db:
            db.execute("UPDATE libraries SET removed=0")
    bin.tidy(start + 41 * DAY)
    assert bin.all()["titles"] and any((library / TRASH).iterdir())
    bin.tidy(start + 41.5 * DAY)
    assert bin.all()["titles"]
    bin.tidy(start + 42 * DAY + 60)
    assert not bin.all()["titles"]


def test_a_clock_that_was_wrong(store, library, bin, key):
    now = time.time()
    bin.now = lambda: now + 900 * DAY       # when it was deleted
    bin.move([key], store.user("admin"))
    bin.now = time.time
    daily(bin, now, 60)
    one, = bin.all()["titles"]
    assert one["left"] is None
    assert bin.empty([one["key"]])["deleted"] == 1      # the admin may


def test_a_damaged_note_never_leads_to_deleting(store, library, bin, key):
    one = bin.move([key], store.user("admin"))[0][0]["key"]
    (library / TRASH / one / "about.json").write_text("{", "utf-8")
    daily(bin, time.time(), 60)
    assert bin.all()["titles"] and (library / TRASH / one / "files" / "cover.jpg").exists()
    assert bin.back([one])["back"] == 1 and (library / FOLDER / "cover.jpg").exists()


def test_the_trash_outlives_the_database(store, library, bin, key, tmp_path):
    from panelglide.store import Store
    before = there(library)
    bin.move([key], store.user("admin"))
    gone = there(library)
    new = mount(Store(tmp_path / "new"))
    again = Trash(new, bin.folders, Scanner(new, bin.folders))
    again.tidy()
    one, = again.all()["titles"]
    assert one["title"] == "The Title" and one["left"] == 30
    assert again.back([one["key"]])["back"] == 1 and there(library) == {**gone, **before}
    scanned(new, library)
    assert "The Title" in rows(new)


@pytest.mark.parametrize("path", ["../outside.txt", "/outside.txt", "C:/outside.txt", "A/../../outside.txt", "A\\..\\..\\outside.txt", "", ".panelglide-trash/x", None, 5])
def test_a_note_from_elsewhere_cannot_reach_out(store, library, bin, path):
    folder = library / TRASH / ("a" * 32)
    (folder / "files").mkdir(parents=True)
    (folder / "files" / "outside.txt").write_bytes(b"x")
    (folder / "about.json").write_text(json.dumps({"version": 1, "state": "in", "comic": None, "title": "x", "deleted": 5,
                                                   "files": [{"path": path, "size": 1}]}), "utf-8")
    before = sums(library.parent)
    daily(bin, time.time(), 40)
    assert not bin.all()["titles"] and sums(library.parent) == {**before, **{p: s for p, s in sums(library.parent).items() if p.endswith(".panelglide") or "/data/" in p}}


def test_a_broken_epub(app, store, library):
    broken = library / "Broken" / "Bad.epub"
    broken.parent.mkdir()
    broken.write_bytes(b"no zip at all")
    (broken.parent / "cover.jpg").write_bytes(b"x")
    scanned(store, library)
    assert app.get("/api/libraries/main/left-out").json()["found"] == 1
    item = {"library": "main", "path": "Broken/Bad.epub"}
    assert app.post("/api/trash/look", json={"left_out": [item]}).json()["titles"][0]["title"] == "Bad"
    done = move(app, left_out=[item, {"library": "main", "path": "../secret.epub"}, {"library": "none", "path": "x"}])
    assert len(done["moved"]) == 1 and len(done["refused"]) == 2 and not broken.parent.exists()
    assert app.get("/api/libraries/main/left-out").json()["found"] == 0
    assert app.post("/api/trash/back", json={"keys": [done["moved"][0]["key"]]}).json()["back"] == 1 and broken.exists()


def test_a_title_being_looked_at_for_panels(store, library, bin, key):
    store.set_finding(True)
    with store.db() as db:
        db.execute("UPDATE comics SET state='processing', pages_done=1 WHERE id=?", (key,))
    one = bin.move([key], store.user("admin"))[0][0]["key"]
    assert store.comic(key)["state"] == "queued" and not store.page_done(key, 2, 3)
    bin.back([one])
    assert store.comic(key)["state"] == "queued" and not store.comic(key)["missing"]


# --- found in review ---

def test_what_is_not_whole_any_more_stays_until_the_admin_decides(store, library, bin, key):
    bin.tidy()
    one = bin.move([key], store.user("admin"))[0][0]["key"]
    (library / TRASH / one / "files/cover.jpg").unlink()
    daily(bin, time.time(), 40)
    assert bin.all()["titles"][0]["left"] is None and (library / TRASH / one / "files/Title - Someone.cbz").exists()
    assert bin.empty([one])["deleted"] == 1


def test_deleting_that_stopped_halfway_is_finished(store, library, bin, key):
    bin.tidy()
    one = bin.move([key], store.user("admin"))[0][0]["key"]
    folder = library / TRASH / one
    (folder / "files/cover.jpg").unlink()
    (folder / "about.json").write_text(json.dumps({**json.loads((folder / "about.json").read_text("utf-8")), "state": "deleting"}), "utf-8")
    assert bin.all()["titles"][0]["left"] == 30
    daily(bin, time.time(), 31)
    assert not bin.all()["titles"] and not folder.exists()


def test_a_scan_after_putting_back_is_no_rescan(store, library, bin, monkeypatch):
    """That would find the panels of all that a Rescan without panels left."""
    broken = library / "Broken" / "Bad.epub"
    broken.parent.mkdir()
    broken.write_bytes(b"not an EPUB")
    scanned(store, library)
    asked = []
    monkeypatch.setattr(bin.scanner, "start", lambda *a, **k: asked.append((a, k)))
    bin.back([bin.move([], store.user("admin"), [{"library": "main", "path": "Broken/Bad.epub"}])[0][0]["key"]])
    assert asked == [(("main",), {"panels": None})]


def test_the_daily_look_waits_for_a_scan_without_holding_up_others(store, library, bin, key, monkeypatch):
    monkeypatch.setattr(module, "PATIENCE", .05)
    with bin.scanner.lock:
        daily_one = threading.Thread(target=bin.tidy, daemon=True)
        daily_one.start()
        time.sleep(.2)
        assert not bin.lock.locked()
        asked = threading.Thread(target=bin.move, args=([key], store.user("admin")), daemon=True)
        asked.start()
        asked.join(3)
        assert not asked.is_alive() and daily_one.is_alive()
    daily_one.join(5)
    assert not daily_one.is_alive()


def test_several_of_one_folder_take_only_what_was_listed(app, store, key, at, library):
    make_comic(at / "Second.cbz", pages=2, colour=9)
    scanned(store, library)
    keys = [key, next(r["id"] for r in rows(store).values() if r["path"].endswith("Second.cbz"))]
    told = app.post("/api/trash/look", json={"comics": keys}).json()
    assert len(move(app, *keys)["moved"]) == 2
    assert sorted(sorted(t["files"]) for t in left(app)) == sorted(sorted(f["name"] for f in t["files"]) for t in told["titles"])
    assert {p.name for p in at.iterdir()} == {"cover.jpg", "metadata.opf"}


def test_a_title_beside_folders_of_others(app, store, library):
    make_comic(library / "Auth/Loose.cbz", colour=11)
    make_comic(library / "Auth/Other/Other one.cbz", colour=12)
    for name in ("author.jpg", "bio.txt", "Loose.jpg", "cover.jpg"):       # the cover is that of the title
        (library / "Auth" / name).write_bytes(b"mine")
    scanned(store, library)
    move(app, rows(store)["Loose"]["id"])
    assert {p.name for p in (library / "Auth").iterdir()} == {"Other", "author.jpg", "bio.txt"}


@pytest.mark.parametrize("bad", [{"deleted": 10 ** 400}, {"deleted": 10 ** 30}, {"deleted": -5}, {"title": "\udcff"}, {"comic": "\udcff"}])
def test_a_strange_note_does_not_stop_the_app(store, library, bin, key, bad):
    folder = library / TRASH / ("a" * 32)
    (folder / "files").mkdir(parents=True)
    (folder / "files/x.txt").write_bytes(b"x")
    (folder / "about.json").write_text(json.dumps({"version": 1, "state": "in", "comic": None, "title": "x", "deleted": 5, "uploaded": 0,
                                                   "files": [{"path": "x.txt", "size": 1}], **bad}), "utf-8")
    bin.tidy()
    assert not bin.all()["titles"] and (folder / "files/x.txt").exists()


def test_a_clock_that_was_behind(store, library, bin, key):
    now = time.time()
    bin.tidy(now)
    bin.now = lambda: 0       # when it was deleted
    bin.move([key], store.user("admin"))
    bin.now = time.time
    daily(bin, now + 3600, 28)
    assert bin.all()["titles"]
    daily(bin, now + 29 * DAY, 2)
    assert not bin.all()["titles"]


def test_an_empty_file_that_was_being_put_back(store, library, bin, key, at, monkeypatch):
    (at / "notes.txt").write_bytes(b"")
    before = there(library)
    one = bin.move([key], store.user("admin"))[0][0]["key"]

    class Stopped(BaseException):
        pass
    real = os.replace

    def replace(source, target, **more):
        if str(target).endswith("notes.txt"):       # its name is taken by now
            raise Stopped
        return real(source, target, **more)
    with monkeypatch.context() as m:
        m.setattr(os, "replace", replace)
        with pytest.raises(Stopped):
            bin.back([one])
    bin.tidy()
    assert bin.back([one])["back"] == 1 and there(library) == before


def test_another_comic_of_that_name_that_no_scan_has_found_yet_stays(app, key, at, library):
    make_comic(at / "Title - Someone.cbr", colour=7)
    move(app, key)
    assert (at / "Title - Someone.cbr").is_file() and not (at / "Title - Someone.cbz").exists()


def test_the_tags_come_back_when_the_file_was_there_again_meanwhile(app, store, key, at, library):
    """Else a title that a tag hides from someone would be open to them."""
    tag = app.post("/api/tags", json={"name": "Adults"}).json()["id"]
    assert app.put(f"/api/tags/{tag}/comics", json={"comics": [key], "tagged": True}).status_code == 204
    file = (at / "Title - Someone.cbz").read_bytes()
    move(app, key)
    (library / "Again").mkdir()
    (library / "Again" / "Again.cbz").write_bytes(file)
    scanned(store, library)
    again = next(r["id"] for r in rows(store).values() if r["path"].startswith("Again/"))
    def tagged(comic):
        with store.db() as db:
            return [r[0] for r in db.execute("SELECT tag_id FROM tagged WHERE comic_id=?", (comic,))]
    assert tagged(again) == [tag]
    app.post("/api/trash/back", json={"keys": [left(app)[0]["key"]]})
    scanned(store, library)
    back = next(r["id"] for r in rows(store).values() if r["path"].startswith(FOLDER) and not r["missing"])
    assert tagged(back) == [tag]


@pytest.fixture
def other(app, library):
    """Another library."""
    (library.parent / "other").mkdir()
    (library.parent / "other" / "notes.txt").write_text("not empty")
    return app.post("/api/libraries", json={"folder": "other", "name": "Other"}).json()["id"]


def tagged(app, name, *comics):
    tag = app.post("/api/tags", json={"name": name}).json()["id"]
    assert app.put(f"/api/tags/{tag}/comics", json={"comics": comics, "tagged": True}).status_code == 204
    return tag


def put_back(app, store):
    """Its row before a scan, and its tags."""
    with store.db() as db:
        path = json.loads(db.execute("SELECT files FROM trash").fetchone()[0])[0]["path"]
    assert app.post("/api/trash/back", json={"keys": [left(app)[0]["key"]]}).json()["back"] == 1
    with store.db() as db:
        row = dict(db.execute("SELECT * FROM comics WHERE library='main' AND NOT missing AND path=?", (path,)).fetchone())
        return row, [r[0] for r in db.execute("SELECT tag_id FROM tagged WHERE comic_id=?", (row["id"],))]


@pytest.mark.parametrize("noted", [True, False])        # or deleted by a version that did not note them
def test_the_tags_come_back_when_the_file_was_sent_to_another_library_meanwhile(app, store, key, at, library, other, noted):
    """The title itself went there. The one that comes back is a new one, and would be open to whom its tags hide it from."""
    tag = tagged(app, "Adults", key)
    with store.db() as db:
        db.execute("UPDATE comics SET age_set=18 WHERE id=?", (key,))
    file = (at / "Title - Someone.cbz").read_bytes()
    move(app, key)
    if not noted:
        note = next(library.rglob("about.json"))
        note.write_text(json.dumps({k: v for k, v in json.loads(note.read_text("utf-8")).items() if k != "access"}), "utf-8")
    assert send(app, "Again.cbz", file, library=other).json()["id"] == key
    row, tags = put_back(app, store)
    assert row["id"] != key and tags == [tag] and row["age_set"] == 18
    scanned(store, library)
    seen = app.get(f"/api/comics/{row['id']}").json()
    assert (seen["title"], seen["missing"], seen["tags"]) == ("The Title", False, [tag]) and app.get(f"/api/comics/{row['id']}/pages/0").status_code == 200


def test_what_the_other_title_got_meanwhile_is_not_about_this_file(app, store, key, at, library, other):
    old = tagged(app, "Adults", key)
    file = (at / "Title - Someone.cbz").read_bytes()
    move(app, key)
    send(app, "Again.cbz", file, library=other)
    for f in (library.parent / "other").glob("**/Again.cbz"):
        make_comic(f, pages=5)
    scan(store, library.parent, other)
    tagged(app, "Kid", key)
    row, tags = put_back(app, store)
    assert row["title"] == "The Title" and tags == [old]
    scanned(store, library)
    assert app.get(f"/api/comics/{row['id']}").json()["tags"] == [old]


def test_the_tags_come_back_after_deleting_for_good_failed(app, store, key, at, library, other, monkeypatch):
    old = tagged(app, "Adults", key)
    file = (at / "Title - Someone.cbz").read_bytes()
    move(app, key)
    send(app, "Again.cbz", file, library=other)
    for f in (library.parent / "other").glob("**/Again.cbz"):
        make_comic(f, pages=5)
    scan(store, library.parent, other)
    real = os.unlink

    def used(path, *more, **named):
        if str(path).endswith(".cbz"):
            raise PermissionError("in use")
        return real(path, *more, **named)
    with monkeypatch.context() as m:
        m.setattr(module.Path, "unlink", lambda path, missing_ok=False: used(path))
        assert app.post("/api/trash/empty", json={"keys": [left(app)[0]["key"]]}).json()["deleted"] == 0
    assert put_back(app, store)[1] == [old]


def test_a_rating_that_the_same_file_got_meanwhile_counts(app, store, key, at, library, other):
    file = (at / "Title - Someone.cbz").read_bytes()
    move(app, key)
    send(app, "Again.cbz", file, library=other)
    with store.db() as db:
        db.execute("UPDATE comics SET age_set=18 WHERE id=?", (key,))
    assert put_back(app, store)[0]["age_set"] == 18


def test_an_upload_stays_one_when_its_file_was_sent_to_another_library_meanwhile(app, store, at, library, other):
    """Else it would get an author from its folder."""
    shutil.rmtree(at)
    scanned(store, library)
    file = comic()
    key = send(app, "One.cbz", file, library="main").json()["id"]
    move(app, key)
    send(app, "One.cbz", file, library=other)
    row, _ = put_back(app, store)
    scanned(store, library)
    after = store.comic(row["id"])
    assert row["id"] != key and (row["uploaded"], after["uploaded"], after["missing"]) == (1, 1, 0)


@pytest.mark.parametrize("access", [None, 5, {}, {"kind": "comic", "tags": [5]}, {"kind": "comic", "tags": [], "age": "x"}, {"kind": "x", "tags": []}])
def test_a_note_with_tags_that_the_app_did_not_write(app, store, key, library, access):
    move(app, key)
    note = next(library.rglob("about.json"))
    note.write_text(json.dumps({**json.loads(note.read_text("utf-8")), "access": access}), "utf-8")
    assert put_back(app, store)[0]["id"] == key
