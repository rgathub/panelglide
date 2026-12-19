"""The SQLite index, queue and settings, and the panel JSON files."""
import json
import os
import sqlite3
import time
from contextlib import contextmanager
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
  unsure_pages INTEGER NOT NULL DEFAULT 0, added REAL NOT NULL, processed REAL);
CREATE INDEX IF NOT EXISTS queue ON comics (state, missing, priority);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS progress (comic_id TEXT PRIMARY KEY, page INTEGER NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL);
"""
MAX_ATTEMPTS = 3


class Store:
    """Opens a short connection per operation, so threads and processes can share it."""

    def __init__(self, data):
        self.data = Path(data)
        self.panels = self.data / "panels"
        self.panels.mkdir(parents=True, exist_ok=True)
        self.file = self.data / "panelglide.db"
        with self.db() as db:
            db.executescript(SCHEMA)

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
        unsure = sum(p["mode"] == "full" and p["reason"] not in ("no panels", "single image") for p in pages)
        self.write_json(self.panels / f"{comic['id']}.json", result)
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

    # --- panel files ---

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
