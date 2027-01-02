"""What keeps large libraries quick: a scan leaves out what is unchanged and saves many titles together, and Home reads only what it shows."""
import os
import random
import shutil
import time
from datetime import date
from pathlib import Path

import pytest
from helpers import OPF, make_comic, mount, rows, sign_in, with_info

from panelglide import scan as scanning
from panelglide.files import delete, files
from panelglide.libraries import Folders
from panelglide.scan import scan
from panelglide.shelves import entries, home
from panelglide.store import Store

ADMIN = {"id": "admin"}
INFO = "<ComicInfo><Title>Told</Title><Writer>Ann A</Writer><Genre>Horror</Genre></ComicInfo>"


@pytest.fixture
def read(monkeypatch):
    """The files whose details were read since the last look at this list."""
    seen, real = [], scanning.described
    monkeypatch.setattr(scanning, "described", lambda store, path, *more, **named: seen.append(path.name) or real(store, path, *more, **named))
    return seen


def again(store, library, read):
    """The files that another scan reads."""
    read.clear()
    scan(store, library.parent)
    return sorted(read)


def authors(store, title):
    return store.details(rows(store)[title]["id"])[0]["authors"]


def test_what_is_unchanged_is_not_read_again(store, library, read):
    scan(store, library.parent)
    assert len(read) == 2 and again(store, library, read) == []
    before = rows(store)
    assert again(store, library, read) == [] and rows(store) == before


@pytest.mark.parametrize("change", [
    lambda folder: (folder / "metadata.opf").write_text(OPF.replace("An Author", "No Author"), "utf-8"),       # as long as before
    lambda folder: (folder / "metadata.opf").unlink(),
    lambda folder: (folder / "cover.jpg").write_bytes(b"a cover"),
    lambda folder: make_comic(folder / "good.cbz", pages=3),
], ids=["metadata.opf", "no metadata.opf", "cover", "comic"])
def test_what_changed_is_read_again(store, library, read, change):
    scan(store, library.parent)
    change(library / "A" / "Good (1)")
    assert again(store, library, read) == ["good.cbz"] and again(store, library, read) == []


def test_a_changed_metadata_opf_counts(store, library):
    scan(store, library.parent)
    scan(store, library.parent)
    (library / "A/Good (1)/metadata.opf").write_text(OPF.replace("An Author", "No Author"), "utf-8")
    scan(store, library.parent)
    assert authors(store, "Good, Vol. 1") == ["No Author"]


def test_all_is_read_again_after_an_update_of_the_app(store, library, read, monkeypatch):
    scan(store, library.parent)
    monkeypatch.setattr(scanning, "__version__", "99.0.0")
    assert len(again(store, library, read)) == 2 and again(store, library, read) == []


def test_a_missing_one_that_is_back_is_there_again(store, library):
    scan(store, library.parent)
    folder = library / "A" / "Good (1)"
    folder.rename(library.parent / "away")
    scan(store, library.parent)
    assert rows(store)["Good, Vol. 1"]["missing"] == 1
    (library.parent / "away").rename(folder)
    scan(store, library.parent)
    assert rows(store)["Good, Vol. 1"]["missing"] == 0


def test_a_metadata_opf_that_cannot_be_read_for_a_moment(store, library, monkeypatch):
    real = Path.read_bytes

    def refused(path):
        if path.name == "metadata.opf":
            raise PermissionError(13, "Permission denied")
        return real(path)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", refused)
        scan(store, library.parent)
    assert "Good, Vol. 1" not in rows(store)
    scan(store, library.parent)
    assert authors(store, "Good, Vol. 1") == ["An Author"]


def test_a_comicinfo_that_cannot_be_read_for_a_moment(store, library, monkeypatch):
    with_info(library / "A" / "told.cbz", INFO)

    def refused(path):
        raise OSError(5, "Input/output error")
    with monkeypatch.context() as m:
        m.setattr(scanning, "read_comicinfo", refused)
        scan(store, library.parent)
    assert "Told" not in rows(store)
    scan(store, library.parent)
    assert authors(store, "Told") == ["Ann A"]


@pytest.mark.parametrize("kind, field", [("authors", "authors"), ("genres", "genres")])
def test_a_new_name_that_is_undone_before_the_next_scan(store, library, kind, field):
    with_info(library / "A" / "told.cbz", INFO)
    scan(store, library.parent)
    comic, before = rows(store)["Told"]["id"], store.details(rows(store)["Told"]["id"])[0][field]
    if kind == "genres":
        assert store.name_genre("Horror", "Scary")
        changed = store.details(comic)[0][field]
        assert store.undo_genre("Horror")
    else:
        assert store.change_name(kind, "Ann A", "Anna")
        changed = store.details(comic)[0][field]
        assert store.undo_name(kind, "Ann A")
    assert changed != before
    scan(store, library.parent)
    assert store.details(comic)[0][field] == before


def test_corrections_stay_when_nothing_is_read(client, store, library):
    sign_in(client)
    comic = rows(store)["Good, Vol. 1"]["id"]
    assert store.edit(ADMIN, [comic], lambda i, now: {"title": "Mine"})
    scan(store, library.parent)
    assert store.details(comic)[0]["title"] == "Mine" and store.details(comic)[1] == {"title": "Good, Vol. 1"}
    assert store.edit(ADMIN, [comic], lambda i, now: {}, back=("title",))
    scan(store, library.parent)
    assert store.details(comic)[0]["title"] == "Good, Vol. 1"


# --- saving together ---

def saved(monkeypatch):
    """The connections that titles were saved with, one for each title."""
    used, real = [], scanning._save_lists
    monkeypatch.setattr(scanning, "_save_lists", lambda db, *more: used.append(db) or real(db, *more))
    return used


def test_titles_are_saved_together(store, library, monkeypatch):
    for n in range(5):
        make_comic(library / "C" / f"{n}.cbz", colour=20 + n)
    used = saved(monkeypatch)
    assert scan(store, library.parent)["added"] == 7
    assert len(used) == 7 and len({id(db) for db in used}) == 1
    used.clear()
    monkeypatch.setattr(scanning, "__version__", "99.0.0")      # reads all again
    scan(store, library.parent)
    assert len(used) == 7 and len({id(db) for db in used}) == 1


def test_more_than_are_saved_at_once(store, library, monkeypatch):
    monkeypatch.setattr(scanning, "TOGETHER", 2)
    for n in range(5):
        make_comic(library / "C" / f"{n}.cbz", colour=20 + n)
    assert scan(store, library.parent)["added"] == 7
    for folder in (library / "C").iterdir():
        os.utime(folder, (1, 1))
    scan(store, library.parent)
    assert len(rows(store)) == 7 and sum(r["mtime"] == 1 for r in rows(store).values()) == 5


def test_what_was_read_before_an_error_is_saved(store, library, monkeypatch):
    scan(store, library.parent)
    (library / "A/Good (1)/metadata.opf").write_text(OPF.replace("An Author", "Someone Else"), "utf-8")
    os.utime(library / "B/Other Vol. 3 (2)/other - B.cbz", (1, 1))
    real = scanning.described

    def breaks(store, path, *more):
        if path.name.startswith("other"):
            raise RuntimeError("broken")
        return real(store, path, *more)
    monkeypatch.setattr(scanning, "described", breaks)
    with pytest.raises(RuntimeError):
        scan(store, library.parent)
    assert authors(store, "Good, Vol. 1") == ["Someone Else"]


def test_two_copies_of_a_file_from_another_library(tmp_path):
    store, root = Store(tmp_path / "data"), tmp_path / "mount"
    make_comic(root / "One" / "a.cbz")
    make_comic(root / "One" / "stays.cbz", colour=5)
    (root / "Two").mkdir()
    with store.db() as db:
        db.executemany("INSERT INTO libraries (id, name, folder) VALUES (?,?,?)", [("one", "One", "One"), ("two", "Two", "Two")])
    scan(store, Folders(root), "one")
    before = rows(store)["a"]["id"]
    shutil.copy(root / "One" / "a.cbz", root / "Two" / "b.cbz")
    (root / "One" / "a.cbz").rename(root / "Two" / "a.cbz")
    counts = scan(store, Folders(root), "two")
    found = {r["title"]: r["id"] for r in rows(store).values() if r["library"] == "two"}
    assert (counts["moved"], counts["added"]) == (1, 1) and set(found) == {"a", "b"}
    assert found["a"] == before != found["b"]


# --- Home ---

def many(store, seed):
    """A library with series, places and hidden titles, by chance but always the same."""
    r, now = random.Random(seed), time.time()
    with store.db() as db:
        db.execute("UPDATE libraries SET removed=0 WHERE id='main'")
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('two', 'Two', 'Two')")
        for n in range(300):
            series = r.choice(["", "West", "west", "East  Side", "North", "South", *(f"S{i}" for i in range(30))])
            db.execute("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, series, series_index, added, missing, kind) VALUES (?,?,?,1,1,?,?,?,?,?,?,?)",
                       (f"c{n}", r.choice(["main", "two"]), f"{n}.cbz", f"f{n}", r.choice(["a", "B", "Same", f"T{n}"]), series,
                        r.choice([None, 1, 2, 3, 4.5]), now - r.randrange(40) * 86400, r.choice([0, 0, 0, 0, 1, 2]), r.choice(["comic", "book"])))
            if r.random() < .4:
                at = now - r.randrange(50) * 86400
                db.execute("INSERT INTO progress (user_id, comic_id, page, updated, started, finished) VALUES ('admin',?,?,?,?,?)",
                           (f"c{n}", r.randrange(5), at, at - 50, r.choice([None, at])))
            if r.random() < .1:
                db.execute("INSERT INTO finishes VALUES ('admin',?,?)", (f"c{n}", now - r.randrange(90) * 86400))
            if r.random() < .1:
                db.execute("INSERT INTO hidden VALUES ('admin','','',?,?)", (f"c{n}", now - r.randrange(50) * 86400))
        for library, series in (("main", "west"), ("two", "s3"), ("main", "s5")):
            db.execute("INSERT INTO hidden VALUES ('admin',?,?,'',?)", (library, series, now))


@pytest.mark.parametrize("seed", range(6))
def test_home_is_what_the_whole_list_gives(client, store, seed):
    sign_in(client)
    many(store, seed)
    for library in (None, "main", "two"):
        whole = [[name, found] for name, found in home(entries(store.library(ADMIN, library)), date.today())]
        shown = client.get("/api/home", params={"library": library} if library else {}).json()
        assert len(whole) >= 5
        assert [[one["name"], [{k: v for k, v in c.items() if k != "stop"} for c in one["comics"]]] for one in shown] == whole


def test_home_reads_only_the_titles_it_shows(client, store, monkeypatch):
    sign_in(client)
    many(store, 1)
    asked, real = [], store.library

    def library(user, library=None, beside=None, only=None):
        asked.append(only)
        return real(user, library, beside, only)
    monkeypatch.setattr(store, "library", library)
    shown = {c["id"] for one in client.get("/api/home").json() for c in one["comics"]}
    assert len(asked) == 1 and set(asked[0]) == shown


def test_an_empty_home(client, store):
    sign_in(client)
    with store.db() as db:
        db.execute("DELETE FROM comics")
    assert client.get("/api/home").json() == []


def test_a_choice_made_during_a_scan_counts(store, library, monkeypatch):
    scan(store, library.parent)
    comic = rows(store)["Good, Vol. 1"]["id"]
    make_comic(library / "C" / "new.cbz", colour=3)
    os.utime(library / "A/Good (1)/good.cbz", (1, 1))
    real = scanning.described

    def chosen(store, path, *more):
        found = real(store, path, *more)
        with store.db() as db:      # as `reclassify` does
            db.execute("UPDATE comics SET kind='book', state='done' WHERE id=?", (comic,))
        return found
    with monkeypatch.context() as m:
        m.setattr(scanning, "described", chosen)
        scan(store, library.parent)
    assert store.comic(comic)["kind"] == "book"


def test_a_cover_that_is_put_back_after_it_was_deleted(client, store, library):
    sign_in(client)
    cover = library / "A" / "Good (1)" / "cover.jpg"
    cover.write_bytes(b"a cover")
    scan(store, library.parent)
    before, dates = rows(store)["Good, Vol. 1"], cover.stat()
    assert before["cover"]
    delete(store, Folders(library.parent), store.comic(before["id"]), "cover.jpg", dates.st_size, next(
        f["modified"] for f in files(store, Folders(library.parent), store.comic(before["id"]))["files"] if f["name"] == "cover.jpg"))
    assert not rows(store)["Good, Vol. 1"]["cover"]
    cover.write_bytes(b"a cover")
    os.utime(cover, ns=(dates.st_atime_ns, dates.st_mtime_ns))
    scan(store, library.parent)
    assert rows(store)["Good, Vol. 1"]["cover"] == before["cover"]


def test_upgrade_from_32(tmp_path, library, read):
    store = mount(Store(tmp_path / "data"))
    scan(store, library.parent)
    with store.db() as db:
        db.execute("DROP TABLE looked")
        db.execute("ALTER TABLE comics DROP COLUMN finder")
        db.execute("ALTER TABLE users DROP COLUMN watch")
        db.execute("ALTER TABLE users DROP COLUMN admin")
        db.execute("ALTER TABLE keys DROP COLUMN admin")
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=32")
    store = Store(tmp_path / "data")
    assert len(again(store, library, read)) == 2 and again(store, library, read) == []


def test_one_that_is_no_upload_any_more_is_read_again(store, library):
    scan(store, library.parent)
    other = rows(store)["Other Vol. 3"]["id"]
    for uploaded, names in ((1, []), (0, ["B"])):       # an upload has no author from its folder
        with store.db() as db:
            db.execute("UPDATE comics SET uploaded=? WHERE id=?", (uploaded, other))
        scan(store, library.parent)
        assert store.details(other)[0]["authors"] == names


# --- what happens meanwhile ---

def while_placing(monkeypatch, path, act):
    """Do this once while a scan has chosen what moved, but has not saved it: when it looks whether this new file is still there."""
    real, done = Path.exists, []

    def exists(self, **more):
        if self == path and not done:
            done.append(1)
            act()
        return real(self, **more)
    monkeypatch.setattr(Path, "exists", exists)
    return done


def test_an_upload_of_the_same_file_during_a_scan(store, library, monkeypatch):
    scan(store, library.parent)
    comic, old = rows(store)["Good, Vol. 1"]["id"], library / "A" / "Good (1)" / "good.cbz"
    old.rename(library / "b.cbz")
    make_comic(library / "z.cbz", colour=7)     # looked at after b.cbz

    def upload():
        shutil.copy(library / "b.cbz", library / "c.cbz")
        assert scanning.add(store, Folders(library.parent), "main", "c.cbz", ADMIN) == comic
    done = while_placing(monkeypatch, library / "z.cbz", upload)
    scan(store, library.parent)
    with store.db() as db:
        found = {r["path"]: (r["id"] == comic, r["uploaded"]) for r in db.execute("SELECT * FROM comics WHERE missing=0")}
    assert done and found["c.cbz"] == (True, 1) and found["b.cbz"] == (False, 0)


def test_a_moved_one_keeps_all_it_had_when_another_file_takes_its_name(store, library, monkeypatch):
    scan(store, library.parent)
    comic, old = rows(store)["Good, Vol. 1"]["id"], library / "A" / "Good (1)" / "good.cbz"
    old.rename(library / "b.cbz")
    make_comic(library / "z.cbz", colour=7)

    def upload():
        make_comic(old, colour=50)
        assert scanning.add(store, Folders(library.parent), "main", "A/Good (1)/good.cbz", ADMIN) != comic
    done = while_placing(monkeypatch, library / "z.cbz", upload)
    scan(store, library.parent)
    assert done and store.comic(comic)["path"] == "b.cbz" and store.comic(comic)["missing"] == 0


def test_a_cover_that_cannot_be_looked_at_for_a_moment(store, library, monkeypatch):
    (library / "A" / "Good (1)" / "cover.jpg").write_bytes(b"a cover")
    real, looks = Path.stat, []

    def stat(self, **more):
        if self.name == "cover.jpg" and self.parent.name == "Good (1)":
            looks.append(1)
            if len(looks) == 2:     # the first look is the one that is remembered
                raise OSError(5, "Input/output error")
        return real(self, **more)
    with monkeypatch.context() as m:
        m.setattr(Path, "stat", stat)
        scan(store, library.parent)
    assert len(looks) == 2 and not rows(store)["Good, Vol. 1"]["cover"]
    scan(store, library.parent)
    assert rows(store)["Good, Vol. 1"]["cover"]


def test_home_while_a_title_is_marked_as_unread(client, store, monkeypatch):
    sign_in(client)
    store.save_place("admin", rows(store)["Good, Vol. 1"]["id"], 1, 0)
    assert "Continue reading" in [one["name"] for one in client.get("/api/home").json()]
    real = store.library

    def library(*more, **named):
        with store.db() as db:
            db.execute("DELETE FROM progress")
        return real(*more, **named)
    monkeypatch.setattr(store, "library", library)
    answer = client.get("/api/home")
    assert answer.status_code == 200 and "Continue reading" not in [one["name"] for one in answer.json()]
