import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from panelglide.store import AFTER_VERSION_4, TO_VERSION_5, TO_VERSION_6, TO_VERSION_7, TO_VERSION_8, TO_VERSION_9, Store

ADMIN = {"id": "admin"}
# The schema as it was before the reader
OLD = """
CREATE TABLE comics (
  id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, size INTEGER NOT NULL, mtime INTEGER NOT NULL,
  fingerprint TEXT NOT NULL, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '',
  series TEXT NOT NULL DEFAULT '', series_index REAL, direction TEXT NOT NULL DEFAULT 'ltr',
  state TEXT NOT NULL DEFAULT 'queued', missing INTEGER NOT NULL DEFAULT 0,
  priority REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
  page_count INTEGER NOT NULL DEFAULT 0, pages_done INTEGER NOT NULL DEFAULT 0,
  unsure_pages INTEGER NOT NULL DEFAULT 0, added REAL NOT NULL, processed REAL);
CREATE INDEX queue ON comics (state, missing, priority);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE progress (comic_id TEXT PRIMARY KEY, page INTEGER NOT NULL, updated REAL NOT NULL);
CREATE TABLE sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL);
INSERT INTO comics (id, path, size, mtime, fingerprint, title, state, added) VALUES ('a', 'a.cbz', 1, 1, 'f', 'A', 'done', 5);
INSERT INTO progress VALUES ('a', 7, 123.5);
"""
NEWER = tuple(f"ALTER TABLE comics DROP COLUMN {name}" for name in ("language", "isbn", "published", "sorts", "own", "more")) + ("ALTER TABLE users DROP COLUMN share", "ALTER TABLE collections DROP COLUMN shared")
TWENTYTHREE = (*NEWER, "ALTER TABLE comics DROP COLUMN stars", "ALTER TABLE comics DROP COLUMN splits",)
TWENTYTWO = (*TWENTYTHREE, "ALTER TABLE progress DROP COLUMN share", "ALTER TABLE progress DROP COLUMN upto")
TWENTYONE = (*TWENTYTWO, "DROP INDEX same_file", "ALTER TABLE comics DROP COLUMN kind")
TWENTY = (*TWENTYONE, "ALTER TABLE users DROP COLUMN download", "ALTER TABLE users DROP COLUMN near_end", "ALTER TABLE sessions DROP COLUMN id",
          "ALTER TABLE sessions DROP COLUMN device", "ALTER TABLE sessions DROP COLUMN used")
AGES = (*TWENTY, "ALTER TABLE comics DROP COLUMN age", "ALTER TABLE comics DROP COLUMN age_set", "ALTER TABLE users DROP COLUMN age_limit",
        "ALTER TABLE users DROP COLUMN unrated")
SEVEN = ("ALTER TABLE users DROP COLUMN upload", "ALTER TABLE comics DROP COLUMN own_cover", "ALTER TABLE comics DROP COLUMN uploaded",
         "ALTER TABLE libraries DROP COLUMN finding", *AGES)
COPY = "panelglide-before-v31.db"


@pytest.fixture
def old_data(tmp_path):
    (tmp_path / "panels").mkdir()
    (tmp_path / "panels" / "a.json").write_text(json.dumps({"pages": []}), "utf-8")
    db = sqlite3.connect(tmp_path / "panelglide.db")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(OLD)
    db.close()
    return tmp_path


def check(store):
    assert store.comic("a")["state"] == "done" and store.comic("a")["description"] == ""
    with store.db() as db:
        row = db.execute("SELECT * FROM progress").fetchone()
        assert db.execute("PRAGMA user_version").fetchone()[0] == 31
    assert (row["page"], row["panel"], row["finished"]) == (7, 0, None)
    assert row["started"] == row["updated"] == 123.5
    assert store.read_panels("a") is not None


def test_upgrade_keeps_comics_places_and_panels(old_data):
    check(Store(old_data))
    copy = sqlite3.connect(old_data / COPY)
    assert copy.execute("PRAGMA user_version").fetchone()[0] == 0
    assert copy.execute("SELECT page FROM progress").fetchone()[0] == 7
    copy.close()


def test_upgrade_twice_and_at_once(old_data):
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: Store(old_data), range(4)))
    check(Store(old_data))
    copy = sqlite3.connect(old_data / COPY)
    assert copy.execute("PRAGMA user_version").fetchone()[0] == 0
    copy.close()


def test_new_database_makes_no_copy(tmp_path):
    Store(tmp_path)
    Store(tmp_path)
    assert not (tmp_path / COPY).exists()


# The tables of version 3 that differ now
THREE = """
CREATE TABLE comics (
  id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, size INTEGER NOT NULL, mtime INTEGER NOT NULL,
  fingerprint TEXT NOT NULL, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '',
  series TEXT NOT NULL DEFAULT '', series_index REAL, direction TEXT NOT NULL DEFAULT 'ltr',
  state TEXT NOT NULL DEFAULT 'queued', missing INTEGER NOT NULL DEFAULT 0,
  priority REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
  page_count INTEGER NOT NULL DEFAULT 0, pages_done INTEGER NOT NULL DEFAULT 0,
  unsure_pages INTEGER NOT NULL DEFAULT 0, added REAL NOT NULL, processed REAL,
  description TEXT NOT NULL DEFAULT '', publisher TEXT NOT NULL DEFAULT '', year INTEGER, cover INTEGER NOT NULL DEFAULT 0);
CREATE INDEX queue ON comics (state, missing, priority);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE progress (comic_id TEXT PRIMARY KEY, page INTEGER NOT NULL, updated REAL NOT NULL,
  panel INTEGER NOT NULL DEFAULT 0, started REAL, finished REAL);
CREATE TABLE comic_tags (comic_id TEXT, position INTEGER, tag TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE comic_authors (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE reading (comic_id TEXT, day TEXT, seconds REAL NOT NULL, pages INTEGER NOT NULL, PRIMARY KEY (comic_id, day));
CREATE TABLE sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL);
INSERT INTO comics (id, path, size, mtime, fingerprint, title, state, added, year, series_index)
  VALUES ('a', 'a.cbz', 1, 2, 'f', 'A', 'done', 5, 1990, 1.5), ('b', 'b.cbz', 1, 2, 'g', 'B', 'queued', 6, NULL, NULL);
INSERT INTO progress VALUES ('a', 3, 9, 2, 8, NULL), ('b', 1, 9, 0, 8, 1000);
INSERT INTO reading VALUES ('a', '2026-12-01', 60, 4);
INSERT INTO sessions VALUES ('t', 9e12);
"""
COLLECTIONS = """
CREATE TABLE collections (id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE collection_comics (collection_id TEXT, comic_id TEXT, position INTEGER NOT NULL, PRIMARY KEY (collection_id, comic_id));
INSERT INTO collections VALUES ('k', 'Best', 1);
INSERT INTO collection_comics VALUES ('k', 'b', 0), ('k', 'a', 1);
"""
FINISHES = """
CREATE TABLE finishes (comic_id TEXT, finished REAL NOT NULL, PRIMARY KEY (comic_id, finished));
INSERT INTO finishes VALUES ('b', 500), ('b', 1000);
"""


def made(folder, version):
    db = sqlite3.connect(folder / "panelglide.db")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(THREE + (COLLECTIONS if version > 1 else "") + (FINISHES if version > 2 else "") + f"PRAGMA user_version={version};")
    db.close()


@pytest.mark.parametrize("version", [1, 2, 3])
def test_upgrade_gives_everything_to_the_admin(tmp_path, version):
    made(tmp_path, version)
    for _ in range(2):
        store = Store(tmp_path)
        with store.db() as db:
            every = lambda table: [tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3")]
            assert [(p["user_id"], p["comic_id"], p["page"], p["panel"], p["started"], p["finished"]) for p in
                    db.execute("SELECT * FROM progress ORDER BY comic_id")] == [("admin", "a", 3, 2, 8, None), ("admin", "b", 1, 0, 8, 1000)]
            assert every("reading") == [("admin", "a", "2026-12-01", 60, 4)]
            assert every("finishes") == [("admin", "b", t) for t in ((500, 1000) if version > 2 else (1000,))]
            assert not db.execute("SELECT 1 FROM sessions").fetchone()
            assert not db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'old_%'").fetchall()
        a = store.comic("a")
        assert (a["library"], a["path"], a["state"], a["year"], a["series_index"], a["added"]) == ("main", "a.cbz", "done", 1990, 1.5, 5)
        with store.db() as db:      # the comics wait, in no library, until they are found in a folder of the mount
            assert [r[0] for r in db.execute("SELECT comic_id FROM collection_comics ORDER BY position")] == (["b", "a"] if version > 1 else [])
        assert store.libraries() == [] and [(one["id"], one["folder"]) for one in store.libraries(removed=True)] == [("main", "")]
    assert (tmp_path / COPY).is_file()


def test_a_failed_upgrade_changes_nothing(tmp_path, monkeypatch):
    made(tmp_path, 3)
    monkeypatch.setattr("panelglide.store.AFTER_VERSION_4", AFTER_VERSION_4 + "INSERT INTO nothing VALUES (1);")
    with pytest.raises(sqlite3.Error):
        Store(tmp_path)
    db = sqlite3.connect(tmp_path / "panelglide.db")
    assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    assert db.execute("SELECT page FROM progress WHERE comic_id='a'").fetchone()[0] == 3
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='users'").fetchone()
    db.close()
    monkeypatch.undo()
    assert Store(tmp_path).comic("a")["title"] == "A"


def four(folder):
    """A database of version 4, which is the one of now without what version 5 added."""
    store = Store(folder)
    user = store.save_user(name="Kid", password="a longer one", fix=True)
    with store.db() as db:
        db.execute("INSERT INTO comics (id, path, size, mtime, fingerprint, title, added, direction) VALUES ('a','a.cbz',1,2,'f','A',5,'rtl')")
        db.execute("INSERT INTO sessions (token, user_id, expires) VALUES ('t', ?, 9e12)", (user,))
        db.execute("INSERT INTO progress (user_id, comic_id, page, updated) VALUES (?, 'a', 3, 9)", (user,))
        for change in ("DROP TABLE corrected", "ALTER TABLE comics DROP COLUMN cover_page", "ALTER TABLE users DROP COLUMN edit",
                       "ALTER TABLE users DROP COLUMN whole_page", *SEVEN, "PRAGMA user_version=4"):
            db.execute(change)
    return user


def test_upgrade_from_4_keeps_users_and_sessions(tmp_path):
    user = four(tmp_path)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: Store(tmp_path), range(4)))
    store = Store(tmp_path)
    assert (store.user(user)["fix"], store.user(user)["edit"]) == (1, 0) and store.comic("a")["cover_page"] is None
    with store.db() as db:
        assert db.execute("SELECT user_id FROM sessions").fetchone()[0] == user
        assert db.execute("SELECT page FROM progress").fetchone()[0] == 3
        assert db.execute("PRAGMA user_version").fetchone()[0] == 31
    copy = sqlite3.connect(tmp_path / COPY)
    assert copy.execute("PRAGMA user_version").fetchone()[0] == 4
    copy.close()


def test_a_failed_upgrade_from_4_changes_nothing(tmp_path, monkeypatch):
    four(tmp_path)
    monkeypatch.setattr("panelglide.store.TO_VERSION_5", TO_VERSION_5 + "INSERT INTO nothing VALUES (1);")
    with pytest.raises(sqlite3.Error):
        Store(tmp_path)
    db = sqlite3.connect(tmp_path / "panelglide.db")
    assert db.execute("PRAGMA user_version").fetchone()[0] == 4
    assert "cover_page" not in [r[1] for r in db.execute("PRAGMA table_info(comics)")]
    db.close()


def test_upgrade_from_5(tmp_path, monkeypatch):
    store = Store(tmp_path)
    user = store.save_user(name="Kid", password="a longer one", edit=True)
    with store.db() as db:
        db.execute("INSERT INTO sessions (token, user_id, expires) VALUES ('t', ?, 9e12)", (user,))
        db.execute("INSERT INTO corrected VALUES ('a', 'title', '1')")
        for change in ("ALTER TABLE users DROP COLUMN whole_page", *SEVEN):
            db.execute(change)
        db.execute("PRAGMA user_version=5")
    monkeypatch.setattr("panelglide.store.TO_VERSION_6", TO_VERSION_6 + "INSERT INTO nothing VALUES (1);")
    with pytest.raises(sqlite3.Error):
        Store(tmp_path)
    db = sqlite3.connect(tmp_path / "panelglide.db")
    assert db.execute("PRAGMA user_version").fetchone()[0] == 5
    db.close()
    monkeypatch.undo()
    store = Store(tmp_path)
    assert (store.user(user)["edit"], store.user(user)["whole_page"]) == (1, 0)
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == db.execute("SELECT count(*) FROM corrected").fetchone()[0] == 1
    assert (tmp_path / COPY).is_file()


def test_upgrade_from_6(tmp_path, monkeypatch):
    store = Store(tmp_path)
    user = store.save_user(name="Kid", password="a longer one", edit=True)
    store.save_preferences(user, True)
    with store.db() as db:
        db.execute("INSERT INTO sessions (token, user_id, expires) VALUES ('t', ?, 9e12)", (user,))
        for change in (*SEVEN, "PRAGMA user_version=6"):
            db.execute(change)
    monkeypatch.setattr("panelglide.store.TO_VERSION_7", TO_VERSION_7 + "INSERT INTO nothing VALUES (1);")
    with pytest.raises(sqlite3.Error):
        Store(tmp_path)
    monkeypatch.undo()
    db = sqlite3.connect(tmp_path / "panelglide.db")
    assert db.execute("PRAGMA user_version").fetchone()[0] == 6
    db.close()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: Store(tmp_path), range(4)))
    kid = Store(tmp_path).user(user)
    assert (kid["edit"], kid["whole_page"], kid["upload"]) == (1, 1, 0) and (tmp_path / COPY).is_file()
    with Store(tmp_path).db() as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1


def test_upgrade_from_7(tmp_path, monkeypatch):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("INSERT INTO comics (id, path, size, mtime, fingerprint, title, added) VALUES ('a','a.cbz',1,2,'f','A',5)")
        for change in SEVEN[2:]:
            db.execute(change)
        db.execute("PRAGMA user_version=7")
    monkeypatch.setattr("panelglide.store.TO_VERSION_8", TO_VERSION_8 + "INSERT INTO nothing VALUES (1);")
    with pytest.raises(sqlite3.Error):
        Store(tmp_path)
    monkeypatch.undo()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: Store(tmp_path), range(4)))
    assert Store(tmp_path).comic("a")["uploaded"] == 0 and (tmp_path / COPY).is_file()


def test_upgrade_from_8_leaves_no_library_of_the_whole_mount(tmp_path, monkeypatch):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("UPDATE libraries SET removed=0")
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('uploads', 'Uploads', '/uploads'), ('m', 'Manga', 'manga')")
        for change in ("ALTER TABLE libraries DROP COLUMN finding", *AGES):
            db.execute(change)
        db.execute("PRAGMA user_version=8")
    monkeypatch.setattr("panelglide.store.TO_VERSION_9", TO_VERSION_9 + "INSERT INTO nothing VALUES (1);")
    with pytest.raises(sqlite3.Error):
        Store(tmp_path)
    monkeypatch.undo()
    assert [one["id"] for one in Store(tmp_path).libraries()] == ["m"] and (tmp_path / COPY).is_file()


def test_a_new_install_has_no_library_yet(tmp_path):
    assert Store(tmp_path).libraries() == []


@pytest.mark.parametrize("running", [True, False, None])
def test_upgrade_from_12_gives_each_library_the_switch(tmp_path, running):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('a', 'A', 'a'), ('b', 'B', 'b')")
        for change in ("ALTER TABLE libraries DROP COLUMN finding", *AGES):
            db.execute(change)
        db.execute("PRAGMA user_version=12")
    if running is not None:
        store.set("running", running)
    store = Store(tmp_path)
    assert store.finding("a") is store.finding("b") is store.finding() is bool(running)
    assert store.get("running") is None


def test_upgrade_from_an_old_version_starts_nothing(old_data):
    with sqlite3.connect(old_data / "panelglide.db") as db:
        db.execute("INSERT INTO settings VALUES ('running', 'true')")
    store = Store(old_data)
    assert not store.finding() and store.get("running") is None     # its library is gone, and new ones start paused


def test_upgrade_from_14_limits_nobody_and_reads_the_files_again(tmp_path):
    user = Store(tmp_path).save_user(name="Kid", password="a longer one", tag_access="all")
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        db.execute("INSERT INTO comics (id, path, size, mtime, fingerprint, title, added) VALUES ('a','a.cbz',1,2,'f','A',5)")
        db.execute("UPDATE libraries SET removed=0")
        db.execute("INSERT INTO comic_info VALUES ('f', '{}')")
        for change in (*AGES, "PRAGMA user_version=14"):
            db.execute(change)
    db.close()
    store = Store(tmp_path)
    assert (store.user(user)["age_limit"], store.user(user)["unrated"]) == (None, 0) and store.seen(store.user(user), "a")
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM comic_info").fetchone()[0] == 0
    db.close()


def test_upgrade_from_15_adds_bookmarks(tmp_path):
    Store(tmp_path)
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        for change in ("DROP TABLE bookmarks", *TWENTY):
            db.execute(change)
        db.execute("PRAGMA user_version=15")
    db.close()
    store = Store(tmp_path)
    store.bookmark("admin", "a", 3, 1, "Here")
    assert (tmp_path / COPY).exists()


def test_upgrade_from_17_remembers_unread_and_counts_once(tmp_path):
    Store(tmp_path)
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        for change in ("DROP TABLE unread", *TWENTY):
            db.execute(change)
        db.execute("DROP TABLE counted")
        db.execute("PRAGMA user_version=17")
    db.close()
    store = Store(tmp_path)
    store.set_finished("admin", "a", False)
    store.save_place("admin", "a", 1, 0, age=60)
    for _ in range(2):
        store.add_reading("admin", "a", 60, 1, once="0" * 32)
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM progress").fetchone()[0] == 0
        assert db.execute("SELECT seconds FROM reading").fetchone()[0] == 60
