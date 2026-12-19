"""The SQLite index, queue and settings, and the panel JSON files."""
import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from .order import order

SCHEMA = """
CREATE TABLE IF NOT EXISTS comics (
  id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, size INTEGER NOT NULL, mtime INTEGER NOT NULL,
  fingerprint TEXT NOT NULL, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '',
  series TEXT NOT NULL DEFAULT '', series_index REAL, direction TEXT NOT NULL DEFAULT 'ltr',
  state TEXT NOT NULL DEFAULT 'queued', missing INTEGER NOT NULL DEFAULT 0,
  priority REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
  page_count INTEGER NOT NULL DEFAULT 0, pages_done INTEGER NOT NULL DEFAULT 0,
  unsure_pages INTEGER NOT NULL DEFAULT 0, added REAL NOT NULL, processed REAL,
  description TEXT NOT NULL DEFAULT '', publisher TEXT NOT NULL DEFAULT '', year INTEGER,
  cover INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS queue ON comics (state, missing, priority);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS progress (comic_id TEXT PRIMARY KEY, page INTEGER NOT NULL, updated REAL NOT NULL,
  panel INTEGER NOT NULL DEFAULT 0, started REAL, finished REAL);
CREATE TABLE IF NOT EXISTS comic_tags (comic_id TEXT, position INTEGER, tag TEXT NOT NULL,
  PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_authors (comic_id TEXT, position INTEGER, name TEXT NOT NULL,
  PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS reading (comic_id TEXT, day TEXT, seconds REAL NOT NULL, pages INTEGER NOT NULL,
  PRIMARY KEY (comic_id, day));
CREATE TABLE IF NOT EXISTS collections (id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS collection_comics (collection_id TEXT, comic_id TEXT, position INTEGER NOT NULL,
  PRIMARY KEY (collection_id, comic_id));
CREATE TABLE IF NOT EXISTS finishes (comic_id TEXT, finished REAL NOT NULL, PRIMARY KEY (comic_id, finished));
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL);
"""
VERSION = 3     # 1: places by panel, details, reading time. 2: collections. 3: every time a comic was finished
TO_VERSION_1 = """
ALTER TABLE comics ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE comics ADD COLUMN publisher TEXT NOT NULL DEFAULT '';
ALTER TABLE comics ADD COLUMN year INTEGER;
ALTER TABLE comics ADD COLUMN cover INTEGER NOT NULL DEFAULT 0;
ALTER TABLE progress ADD COLUMN panel INTEGER NOT NULL DEFAULT 0;
ALTER TABLE progress ADD COLUMN started REAL;
ALTER TABLE progress ADD COLUMN finished REAL;
UPDATE progress SET started=updated;
"""
TO_VERSION_3 = "INSERT INTO finishes SELECT comic_id, finished FROM progress WHERE finished IS NOT NULL;"
MAX_ATTEMPTS = 3


class Store:
    """Opens a short connection per operation, so threads and processes can share it."""

    def __init__(self, data):
        self.data = Path(data)
        self.panels = self.data / "panels"
        self.corrections = self.data / "corrections"
        self.correcting = threading.Lock()
        self.panels.mkdir(parents=True, exist_ok=True)
        self.file = self.data / "panelglide.db"
        self._prepare()

    def _prepare(self):
        """Create or upgrade the database. Safe when several processes start at once."""
        with self.db() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] >= VERSION:
                return
            db.execute("BEGIN IMMEDIATE")
            before = db.execute("PRAGMA user_version").fetchone()[0]
            if before >= VERSION:
                return
            script = SCHEMA
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='comics'").fetchone():
                self._copy()
                script = (TO_VERSION_1 if before < 1 else "") + SCHEMA + TO_VERSION_3
            # executescript would end the transaction, so run the statements one by one
            for statement in filter(str.strip, script.split(";")):
                db.execute(statement)
            db.execute(f"PRAGMA user_version={VERSION}")

    def _copy(self):
        """Keep the database as it was. Reads through its own connection, which sees nothing of the upgrade."""
        temporary = self.data / "panelglide-before.tmp"
        temporary.unlink(missing_ok=True)
        with closing(sqlite3.connect(self.file, timeout=30)) as db, closing(sqlite3.connect(temporary)) as copy:
            db.backup(copy)
        os.replace(temporary, self.data / f"panelglide-before-v{VERSION}.db")

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.file, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, key, default=None):
        with self.db() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.db() as db:
            db.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, json.dumps(value)))

    def comic(self, comic_id):
        with self.db() as db:
            return db.execute("SELECT * FROM comics WHERE id=?", (comic_id,)).fetchone()

    # --- queue ---

    def recover(self):
        """Requeue what a stopped worker left half done; give up on a comic that keeps killing it."""
        with self.db() as db:
            db.execute("UPDATE comics SET state='failed', error='The worker stopped unexpectedly on this comic' "
                       "WHERE state='processing' AND attempts>=?", (MAX_ATTEMPTS,))
            db.execute("UPDATE comics SET state='queued', pages_done=0 WHERE state='processing'")

    def claim(self):
        with self.db() as db:
            return db.execute(
                "UPDATE comics SET state='processing', attempts=attempts+1, pages_done=0, error='' WHERE id="
                "(SELECT id FROM comics WHERE state='queued' AND missing=0 ORDER BY priority DESC, path LIMIT 1) "
                "RETURNING *").fetchone()

    def release(self, comic_id):
        """Put a comic back because of a pause or shutdown, which is not its fault."""
        with self.db() as db:
            db.execute("UPDATE comics SET state='queued', attempts=0, pages_done=0 WHERE id=? AND state='processing'",
                       (comic_id,))

    def page_done(self, comic_id, done, total):
        """False if the comic changed or vanished since it was claimed."""
        with self.db() as db:
            return db.execute("UPDATE comics SET pages_done=?, page_count=? "
                              "WHERE id=? AND state='processing' AND missing=0", (done, total, comic_id)).rowcount == 1

    def finish(self, comic, result):
        pages = result["pages"]
        self.write_json(self.panels / f"{comic['id']}.json", result)
        unsure = self._unsure(comic["id"])
        with self.db() as db:
            db.execute("UPDATE comics SET state='done', attempts=0, page_count=?, pages_done=?, unsure_pages=?, "
                       "processed=? WHERE id=? AND state='processing' AND size=? AND mtime=?",
                       (len(pages), len(pages), unsure, time.time(), comic["id"], comic["size"], comic["mtime"]))

    def fail(self, comic_id, error):
        with self.db() as db:
            db.execute("UPDATE comics SET state='failed', error=? WHERE id=? AND state='processing'",
                       (str(error)[:500], comic_id))

    def retry(self, comic_id):
        with self.db() as db:
            db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0 "
                       "WHERE id=? AND state IN ('failed','done')", (comic_id,))

    def bump(self, comic_id):
        with self.db() as db:
            db.execute("UPDATE comics SET priority=? WHERE id=? AND state='queued'", (time.time(), comic_id))

    def set_direction(self, comic_id, direction):
        """Re-sort the saved panels; the boxes themselves do not depend on the direction."""
        with self.db() as db:
            # A comic being worked on starts again, so its panels are not saved in the old order
            db.execute("UPDATE comics SET direction=?, attempts=CASE state WHEN 'processing' THEN 0 ELSE attempts END, "
                       "state=CASE state WHEN 'processing' THEN 'queued' ELSE state END WHERE id=?",
                       (direction, comic_id))
        result = self.read_panels(comic_id)
        if result and result["direction"] != direction:
            for page in result["pages"]:
                boxes = order([[p[k] for k in "xywh"] for p in page["panels"]], direction,
                              page["width"] > page["height"])
                page["panels"] = [b._asdict() for b in boxes]
            self.write_json(self.panels / f"{comic_id}.json", {**result, "direction": direction})
            with self.db() as db:   # the panel with that number is another one now
                db.execute("UPDATE progress SET panel=0 WHERE comic_id=?", (comic_id,))

    # --- reading ---

    def library(self):
        """Every comic with its place, tags and authors."""
        with self.db() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT c.*, p.page, p.panel, p.updated, p.started, p.finished FROM comics c "
                "LEFT JOIN progress p ON p.comic_id=c.id ORDER BY c.title COLLATE NOCASE, c.id")]
            lists = {"tags": {}, "authors": {}}
            for name, table, column in (("tags", "comic_tags", "tag"), ("authors", "comic_authors", "name")):
                for r in db.execute(f"SELECT comic_id, {column} FROM {table} ORDER BY comic_id, position"):
                    lists[name].setdefault(r[0], []).append(r[1])
        for r in rows:
            # Comics from before the upgrade have no author rows until the next scan
            r["authors"] = lists["authors"].get(r["id"]) or ([r["authors"]] if r["authors"] else [])
            r["tags"] = lists["tags"].get(r["id"], [])
        return rows

    def save_place(self, comic_id, page, panel, age=0):
        """A finished comic stays finished until it is read past its first page again.

        `age` is how many seconds ago the reader was there. A place that was held up, such as by a
        lost connection, does not replace one that is newer by more than a slow request explains."""
        now = time.time() - age
        with self.db() as db:
            db.execute("INSERT INTO progress (comic_id, page, panel, updated, started) VALUES (?,?,?,?,?) "
                       "ON CONFLICT(comic_id) DO UPDATE SET page=excluded.page, panel=excluded.panel, "
                       "updated=excluded.updated, finished=NULL, "
                       "started=CASE WHEN finished IS NULL THEN started ELSE excluded.started END "
                       "WHERE (finished IS NULL OR excluded.page>0) AND excluded.updated>updated-30",
                       (comic_id, page, panel, now, now))

    def set_finished(self, comic_id, finished):
        """Reading a finished comic again keeps that it was finished; marking it as unread does not."""
        now = time.time()
        with self.db() as db:
            if finished:
                db.execute("INSERT INTO progress (comic_id, page, updated, started, finished) VALUES (?,0,?,?,?) "
                           "ON CONFLICT(comic_id) DO UPDATE SET updated=excluded.updated, finished=excluded.finished",
                           (comic_id, now, now, now))
                db.execute("INSERT OR IGNORE INTO finishes VALUES (?,?)", (comic_id, now))
            else:
                db.execute("DELETE FROM finishes WHERE comic_id=?", (comic_id,))
                db.execute("DELETE FROM progress WHERE comic_id=?", (comic_id,))

    def add_reading(self, comic_id, seconds, pages):
        with self.db() as db:
            db.execute("INSERT INTO reading VALUES (?,?,?,?) ON CONFLICT(comic_id, day) DO UPDATE SET "
                       "seconds=seconds+excluded.seconds, pages=pages+excluded.pages",
                       (comic_id, time.strftime("%Y-%m-%d"), seconds, pages))

    # --- collections ---

    def collections(self):
        with self.db() as db:
            found = {r["id"]: {"id": r["id"], "name": r["name"], "comics": []} for r in db.execute("SELECT * FROM collections")}
            for r in db.execute("SELECT c.collection_id, c.comic_id FROM collection_comics c "
                                "JOIN comics ON comics.id=c.comic_id ORDER BY c.position"):
                if r[0] in found:
                    found[r[0]]["comics"].append(r[1])
        return sorted(found.values(), key=lambda c: c["name"].casefold())

    def name_collection(self, name, key=None):
        """Make a collection, or rename the one with this key. Returns its key, or None if the name is taken."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            # SQLite only compares ASCII letters without regard to case
            if any(r["name"].casefold() == name.casefold() and r["id"] != key for r in db.execute("SELECT * FROM collections")):
                return None
            if key:
                db.execute("UPDATE collections SET name=? WHERE id=?", (name, key))
                return key
            key = uuid.uuid4().hex
            db.execute("INSERT INTO collections VALUES (?,?,?)", (key, name, time.time()))
            return key

    def has_collection(self, key):
        with self.db() as db:
            return bool(db.execute("SELECT 1 FROM collections WHERE id=?", (key,)).fetchone())

    def delete_collection(self, key):
        with self.db() as db:
            db.execute("DELETE FROM collection_comics WHERE collection_id=?", (key,))
            db.execute("DELETE FROM collections WHERE id=?", (key,))

    def collect(self, key, comic_id, wanted):
        with self.db() as db:
            if wanted:
                db.execute("INSERT OR IGNORE INTO collection_comics SELECT ?, ?, coalesce(max(position), 0)+1 "
                           "FROM collection_comics WHERE collection_id=?", (key, comic_id, key))
            else:
                db.execute("DELETE FROM collection_comics WHERE collection_id=? AND comic_id=?", (key, comic_id))

    def order_collection(self, key, comic_ids):
        """Comics that are not in the given order, such as one added from another screen, go last."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            there = [r[0] for r in db.execute(
                "SELECT comic_id FROM collection_comics WHERE collection_id=? ORDER BY position", (key,))]
            wanted = [c for c in dict.fromkeys(comic_ids) if c in there]
            db.executemany("UPDATE collection_comics SET position=? WHERE collection_id=? AND comic_id=?",
                           [(i, key, c) for i, c in enumerate(wanted + [c for c in there if c not in wanted])])

    # --- panel files ---

    def _corrections(self, comic_id):
        try:
            return json.loads((self.corrections / f"{comic_id}.json").read_text("utf-8"))["pages"]
        except FileNotFoundError:
            return {}

    def pages(self, comic_id):
        """The pages with the panels to show: corrected ones where there are any, else those found. None if not processed."""
        result = self.read_panels(comic_id)
        if not result:
            return None
        fixed = self._corrections(comic_id)

        def shown(page):
            fix = fixed.get(page["name"])
            # A replaced file can hold another page under the same name
            if not fix or (fix["width"], fix["height"]) != (page["width"], page["height"]):
                return page
            return {**page, "mode": fix["mode"], "panels": fix["panels"], "corrected": True}
        return [shown(p) for p in result["pages"]]

    def _unsure(self, comic_id):
        return sum(p["mode"] == "full" and p["reason"] not in ("no panels", "single image") and not p.get("corrected")
                   for p in self.pages(comic_id))

    def correct(self, comic_id, number, fix):
        """Save the owner's panels for a page, or go back to the ones found when `fix` is None."""
        page = self.read_panels(comic_id)["pages"][number]
        with self.correcting:
            pages = self._corrections(comic_id)
            if fix:
                pages[page["name"]] = {"width": page["width"], "height": page["height"], **fix}
            else:
                pages.pop(page["name"], None)
            self.corrections.mkdir(exist_ok=True)
            self.write_json(self.corrections / f"{comic_id}.json", {"schema": 1, "pages": pages})
            with self.db() as db:
                db.execute("UPDATE comics SET unsure_pages=? WHERE id=?", (self._unsure(comic_id), comic_id))

    def read_panels(self, comic_id):
        try:
            return json.loads((self.panels / f"{comic_id}.json").read_text("utf-8"))
        except FileNotFoundError:
            return None

    @staticmethod
    def write_json(path, value):
        temporary = path.with_suffix(".tmp")
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
