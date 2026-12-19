import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from panelglide.store import Store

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
COPY = "panelglide-before-v3.db"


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
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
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


def test_upgrade_from_the_first_reader(tmp_path):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("INSERT INTO progress (comic_id, page, panel, updated, started) VALUES ('a', 3, 2, 9, 8)")
        db.execute("DROP TABLE collections")
        db.execute("DROP TABLE collection_comics")
        db.execute("PRAGMA user_version=1")
    store = Store(tmp_path)
    assert store.collections() == [] and (tmp_path / COPY).is_file()
    with store.db() as db:
        assert tuple(db.execute("SELECT page, panel, started FROM progress").fetchone()) == (3, 2, 8)


def test_upgrade_keeps_what_was_finished(tmp_path):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("INSERT INTO progress (comic_id, page, updated, finished) VALUES ('a', 3, 9, 1000), ('b', 1, 9, NULL)")
        db.execute("DROP TABLE IF EXISTS finishes")
        db.execute("PRAGMA user_version=2")
    for _ in range(2):
        with Store(tmp_path).db() as db:
            assert [tuple(r) for r in db.execute("SELECT * FROM finishes")] == [("a", 1000)]
