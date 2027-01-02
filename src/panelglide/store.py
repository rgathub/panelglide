"""The SQLite index, queue and settings, and the panel JSON files."""
import hashlib
import itertools
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid
import zlib
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

from . import details, keys, names
from .access import limited, rule
from .accounts import ADMIN, STANDARD, hashed, made_up, runs
from .archive import LARGE
from .busy import Turns
from .details import ABLE
from .finders import DONE_BY, OWN, SURENESS, by
from .order import order
from .shelves import alike, folded, series_key

SCHEMA = """
CREATE TABLE IF NOT EXISTS comics (
  id TEXT PRIMARY KEY, library TEXT NOT NULL DEFAULT 'main', path TEXT NOT NULL, size INTEGER NOT NULL, mtime INTEGER NOT NULL,
  fingerprint TEXT NOT NULL, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '',
  series TEXT NOT NULL DEFAULT '', series_index REAL, direction TEXT NOT NULL DEFAULT 'ltr',
  state TEXT NOT NULL DEFAULT 'queued', missing INTEGER NOT NULL DEFAULT 0,
  priority REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
  page_count INTEGER NOT NULL DEFAULT 0, pages_done INTEGER NOT NULL DEFAULT 0,
  unsure_pages INTEGER NOT NULL DEFAULT 0, added REAL NOT NULL, processed REAL,
  description TEXT NOT NULL DEFAULT '', publisher TEXT NOT NULL DEFAULT '', year INTEGER,
  cover INTEGER NOT NULL DEFAULT 0, cover_page INTEGER, own_cover TEXT NOT NULL DEFAULT '',
  uploaded INTEGER NOT NULL DEFAULT 0, age INTEGER, age_set INTEGER, kind TEXT NOT NULL DEFAULT 'comic', stars REAL, splits TEXT, finder TEXT,
  language TEXT NOT NULL DEFAULT '', isbn TEXT NOT NULL DEFAULT '', published TEXT NOT NULL DEFAULT '',
  sorts TEXT NOT NULL DEFAULT '', own TEXT NOT NULL DEFAULT '', more TEXT NOT NULL DEFAULT '', magazine INTEGER NOT NULL DEFAULT 0, UNIQUE (library, path));
CREATE TABLE IF NOT EXISTS magazines (fingerprint TEXT PRIMARY KEY, comic_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS columns (fingerprint TEXT PRIMARY KEY, state TEXT NOT NULL, asked INTEGER NOT NULL DEFAULT 0, priority REAL NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '', pages_done INTEGER NOT NULL DEFAULT 0, page_count INTEGER NOT NULL DEFAULT 0, finder TEXT);
CREATE TABLE IF NOT EXISTS damaged (fingerprint TEXT, columns INTEGER, pages TEXT NOT NULL, PRIMARY KEY (fingerprint, columns));
CREATE INDEX IF NOT EXISTS queue ON comics (state, missing, priority);
CREATE INDEX IF NOT EXISTS same_file ON comics (size, fingerprint);
CREATE INDEX IF NOT EXISTS shelved ON comics (library, missing, kind, state);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, name TEXT NOT NULL, password TEXT NOT NULL DEFAULT '',
  must_change INTEGER NOT NULL DEFAULT 0, disabled INTEGER NOT NULL DEFAULT 0, fix INTEGER NOT NULL DEFAULT 0,
  all_libraries INTEGER NOT NULL DEFAULT 1, tag_access TEXT NOT NULL DEFAULT 'only', edit INTEGER NOT NULL DEFAULT 0,
  whole_page INTEGER NOT NULL DEFAULT 0, upload INTEGER NOT NULL DEFAULT 0, age_limit INTEGER, unrated INTEGER NOT NULL DEFAULT 0,
  download INTEGER NOT NULL DEFAULT 0, near_end INTEGER NOT NULL DEFAULT 1, share INTEGER NOT NULL DEFAULT 0, watch INTEGER NOT NULL DEFAULT 0,
  admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS libraries (id TEXT PRIMARY KEY, name TEXT NOT NULL, folder TEXT UNIQUE NOT NULL,
  removed INTEGER NOT NULL DEFAULT 0, finding INTEGER NOT NULL DEFAULT 0, guided INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tags (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tagged (comic_id TEXT, tag_id TEXT, PRIMARY KEY (comic_id, tag_id));
CREATE TABLE IF NOT EXISTS user_tags (user_id TEXT, tag_id TEXT, PRIMARY KEY (user_id, tag_id));
CREATE TABLE IF NOT EXISTS user_libraries (user_id TEXT, library_id TEXT, PRIMARY KEY (user_id, library_id));
CREATE TABLE IF NOT EXISTS progress (user_id TEXT, comic_id TEXT, page INTEGER NOT NULL, updated REAL NOT NULL,
  panel INTEGER NOT NULL DEFAULT 0, started REAL, finished REAL, share REAL, upto INTEGER, PRIMARY KEY (user_id, comic_id));
CREATE TABLE IF NOT EXISTS comic_tags (comic_id TEXT, position INTEGER, tag TEXT NOT NULL,
  PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_labels (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_authors (comic_id TEXT, position INTEGER, name TEXT NOT NULL,
  PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS corrected (comic_id TEXT, field TEXT, found TEXT NOT NULL, PRIMARY KEY (comic_id, field));
CREATE TABLE IF NOT EXISTS reading (user_id TEXT, comic_id TEXT, day TEXT, seconds REAL NOT NULL, pages INTEGER NOT NULL,
  PRIMARY KEY (user_id, comic_id, day));
CREATE TABLE IF NOT EXISTS collections (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, created REAL NOT NULL, shared INTEGER NOT NULL DEFAULT 0, library TEXT);
CREATE TABLE IF NOT EXISTS collection_gaps (id INTEGER PRIMARY KEY, collection_id TEXT NOT NULL, position INTEGER NOT NULL,
  series TEXT NOT NULL, number TEXT NOT NULL, volume TEXT NOT NULL, year TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS collection_comics (collection_id TEXT, comic_id TEXT, position INTEGER NOT NULL,
  PRIMARY KEY (collection_id, comic_id));
CREATE TABLE IF NOT EXISTS finishes (user_id TEXT, comic_id TEXT, finished REAL NOT NULL,
  PRIMARY KEY (user_id, comic_id, finished));
CREATE TABLE IF NOT EXISTS comic_info (fingerprint TEXT PRIMARY KEY, found TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS comic_roles (comic_id TEXT, name TEXT, role TEXT, PRIMARY KEY (comic_id, name, role));
CREATE TABLE IF NOT EXISTS beside (comic_id TEXT, name TEXT, sum TEXT NOT NULL, PRIMARY KEY (comic_id, name));
CREATE TABLE IF NOT EXISTS hidden (user_id TEXT, library TEXT, series TEXT, comic_id TEXT, since REAL NOT NULL,
  PRIMARY KEY (user_id, library, series, comic_id));
CREATE TABLE IF NOT EXISTS bookmarks (user_id TEXT, comic_id TEXT, page INTEGER, panel INTEGER, note TEXT NOT NULL, created REAL NOT NULL,
  PRIMARY KEY (user_id, comic_id, page, panel));
CREATE TABLE IF NOT EXISTS genre_rules (key TEXT PRIMARY KEY, genre TEXT NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS name_rules (kind TEXT, library TEXT, key TEXT, old TEXT NOT NULL, now TEXT NOT NULL, PRIMARY KEY (kind, library, key));
CREATE TABLE IF NOT EXISTS typed (comic_id TEXT, field TEXT, value TEXT NOT NULL, now TEXT NOT NULL, PRIMARY KEY (comic_id, field));
CREATE TABLE IF NOT EXISTS lookups (comic_id TEXT PRIMARY KEY, state TEXT NOT NULL, wanted TEXT NOT NULL, results TEXT NOT NULL, tries INTEGER NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS unread (user_id TEXT, comic_id TEXT, at REAL NOT NULL, PRIMARY KEY (user_id, comic_id));
CREATE TABLE IF NOT EXISTS counted (user_id TEXT, id TEXT, at REAL NOT NULL, PRIMARY KEY (user_id, id));
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL, id TEXT,
  device TEXT NOT NULL DEFAULT '', used REAL);
CREATE TABLE IF NOT EXISTS ended (token TEXT PRIMARY KEY, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS epubs (fingerprint TEXT PRIMARY KEY, kind TEXT NOT NULL, found TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS epub_kinds (fingerprint TEXT PRIMARY KEY, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS left_out (library TEXT, path TEXT, size INTEGER NOT NULL, mtime INTEGER NOT NULL, fingerprint TEXT NOT NULL,
  reason TEXT NOT NULL, PRIMARY KEY (library, path));
CREATE TABLE IF NOT EXISTS forgotten (library TEXT, path TEXT, size INTEGER NOT NULL, mtime INTEGER NOT NULL, PRIMARY KEY (library, path));
CREATE TABLE IF NOT EXISTS made_contents (comic_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, entries TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS places (name TEXT, place TEXT, at REAL NOT NULL, PRIMARY KEY (name, place));
CREATE TABLE IF NOT EXISTS highlights (user_id TEXT, id TEXT, comic_id TEXT NOT NULL, chapter INTEGER NOT NULL, panel INTEGER NOT NULL,
  start INTEGER NOT NULL, end INTEGER NOT NULL, text TEXT NOT NULL, color TEXT NOT NULL, note TEXT NOT NULL, created REAL NOT NULL,
  PRIMARY KEY (user_id, id));
CREATE INDEX IF NOT EXISTS highlighted ON highlights (comic_id, user_id);
CREATE TABLE IF NOT EXISTS ratings (user_id TEXT, comic_id TEXT, stars INTEGER NOT NULL, at REAL NOT NULL, PRIMARY KEY (user_id, comic_id));
CREATE TABLE IF NOT EXISTS keys (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, opens TEXT NOT NULL UNIQUE, sync TEXT NOT NULL,
  sync_plain TEXT NOT NULL, created REAL NOT NULL, expires REAL, used REAL, admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sync_marks (id TEXT PRIMARY KEY, key_id TEXT NOT NULL, at REAL NOT NULL, marks BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, action TEXT NOT NULL, who TEXT, key TEXT, about TEXT, count INTEGER NOT NULL DEFAULT 1, place TEXT);
CREATE TABLE IF NOT EXISTS files (fingerprint TEXT PRIMARY KEY, sum TEXT, pages INTEGER);
CREATE INDEX IF NOT EXISTS file_sums ON files (sum);
CREATE TABLE IF NOT EXISTS synced (user_id TEXT, document TEXT, progress TEXT NOT NULL, percentage REAL NOT NULL, device TEXT NOT NULL,
  device_id TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (user_id, document));
CREATE TABLE IF NOT EXISTS comic_characters (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_teams (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_arcs (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS saved_filters (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, library TEXT NOT NULL, name TEXT NOT NULL, home INTEGER NOT NULL,
  view TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS own_settings (user_id TEXT PRIMARY KEY, settings TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS looks (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, colors TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS views (user_id TEXT, library TEXT, series TEXT, comic_id TEXT, view TEXT NOT NULL, PRIMARY KEY (user_id, library, series, comic_id));
CREATE TABLE IF NOT EXISTS authors (name TEXT PRIMARY KEY, text TEXT NOT NULL, years TEXT NOT NULL, photo TEXT NOT NULL, source TEXT NOT NULL,
  link TEXT NOT NULL, credit TEXT NOT NULL, edited INTEGER NOT NULL, state TEXT NOT NULL, looked REAL NOT NULL);
CREATE TABLE IF NOT EXISTS trash (key TEXT PRIMARY KEY, comic_id TEXT, library TEXT NOT NULL, title TEXT NOT NULL, files TEXT NOT NULL, size INTEGER NOT NULL,
  deleted REAL NOT NULL, uploaded INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS not_twice (comic_id TEXT PRIMARY KEY, mark TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS looked (comic_id TEXT PRIMARY KEY, mark TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS matched (comic_id TEXT PRIMARY KEY, provider TEXT NOT NULL, id TEXT NOT NULL, at REAL NOT NULL);
INSERT INTO users (id, name, tag_access) VALUES ('admin', 'admin', 'all');
INSERT INTO libraries (id, name, folder, removed) VALUES ('main', 'Comics', '', 1);
"""
ASKED = "EXISTS (SELECT 1 FROM settings WHERE key='asked:' || c.id)"
LATER = "EXISTS (SELECT 1 FROM settings WHERE key='later:' || c.id)"
ANSWERED = "DELETE FROM settings WHERE (key LIKE 'asked:%' OR key LIKE 'later:%') AND substr(key, 7) IN (SELECT id FROM comics WHERE state IN ('done','failed'))"
VERSION = 46    # 1: places by panel, details, reading time. 2: collections. 3: every time a comic was finished.
                # 4: users, tags and libraries. 5: corrected details. 6: the whole page after its panels. 7: uploads.
                # 8: which comics were uploaded. 9: each folder in the mount is a library. 10: ComicInfo.xml details.
                # 11: what each creator did, from ComicInfo.xml. 12: the files uploaded beside a comic.
                # 13: panels are looked for by library. 14: what each user hid from Home. 15: age ratings.
                # 16: bookmarks. 17: names of genres. 18: when a comic was marked as unread, and time counted once
                # 19: names in one form. 20: downloads, the devices one is signed in on, and finishing near the end
                # 21: EPUBs, and books. 22: contents that were made for books, and highlights
                # 23: how far in the text of a book one is. 24: star ratings, and EPUBs that someone forgot. 25: pages that can be split
                # 26: keys for other apps, and what KOReader synced. 27: more details to find comics by, and saved filters
                # 28: settings that go with the account, looks people made, and the view of a series
                # 29: authors. 30: the trash, and copies of a title that are meant to be there
                # 31: names of authors, series and publishers, and looking up many titles. 32: the tags of the files, apart from genres
                # 33: what a scan saw of a title, so that it is only read again when that changes
                # 34: who may see how scans go. 35: which panel finder did a comic
                # 36: an index. 37: contents that were made, by title, and where a password was right. 38: more admins
                # 41: who changed what. 42: where the details of a title were looked up, and when. 43: magazines. 44: their columns. 45: pages that could not be read. 46: the library of a collection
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
# The tables that versions 1 to 3 added, for a database that lacks some of them
TO_VERSION_3 = """
CREATE TABLE IF NOT EXISTS comic_tags (comic_id TEXT, position INTEGER, tag TEXT NOT NULL,
  PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_authors (comic_id TEXT, position INTEGER, name TEXT NOT NULL,
  PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS reading (comic_id TEXT, day TEXT, seconds REAL NOT NULL, pages INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS collections (id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS finishes (comic_id TEXT, finished REAL NOT NULL, PRIMARY KEY (comic_id, finished));
INSERT INTO finishes SELECT comic_id, finished FROM progress WHERE finished IS NOT NULL;
"""
# These get other keys, so they are made anew. All that was read belongs to the admin
COMIC = ("id, path, size, mtime, fingerprint, title, authors, series, series_index, direction, state, missing, priority, "
         "attempts, error, page_count, pages_done, unsure_pages, added, processed, description, publisher, year, cover")
MOVED = {"comics": COMIC, "progress": "comic_id, page, updated, panel, started, finished",
         "reading": "comic_id, day, seconds, pages", "finishes": "comic_id, finished", "collections": "id, name, created"}
BEFORE_VERSION_4 = "DROP TABLE sessions; DROP INDEX IF EXISTS queue;" + "".join(
    f"ALTER TABLE {table} RENAME TO old_{table};" for table in MOVED)
AFTER_VERSION_4 = "".join(
    f"INSERT INTO {table} ({columns}{'' if table == 'comics' else ', user_id'}) "
    f"SELECT {columns}{'' if table == 'comics' else ', ' + repr(ADMIN)} FROM old_{table}; DROP TABLE old_{table};"
    for table, columns in MOVED.items())
TO_VERSION_5 = """
ALTER TABLE comics ADD COLUMN cover_page INTEGER;
ALTER TABLE users ADD COLUMN edit INTEGER NOT NULL DEFAULT 0;
CREATE TABLE corrected (comic_id TEXT, field TEXT, found TEXT NOT NULL, PRIMARY KEY (comic_id, field));
"""
TO_VERSION_6 = "ALTER TABLE users ADD COLUMN whole_page INTEGER NOT NULL DEFAULT 0;"
TO_VERSION_7 = """
ALTER TABLE users ADD COLUMN upload INTEGER NOT NULL DEFAULT 0;
ALTER TABLE comics ADD COLUMN own_cover TEXT NOT NULL DEFAULT '';
"""
TO_VERSION_8 = "ALTER TABLE comics ADD COLUMN uploaded INTEGER NOT NULL DEFAULT 0;"
# The whole mount and /uploads are no libraries now. Their comics move to the new ones when they are found there
TO_VERSION_9 = "UPDATE libraries SET removed=1 WHERE folder='' OR folder LIKE '/%';"
# What the ComicInfo.xml inside a file holds, so a scan opens only new and changed files
TO_VERSION_10 = "CREATE TABLE IF NOT EXISTS comic_info (fingerprint TEXT PRIMARY KEY, found TEXT NOT NULL);"
# Read each ComicInfo.xml again, for the roles
TO_VERSION_11 = """
CREATE TABLE IF NOT EXISTS comic_roles (comic_id TEXT, name TEXT, role TEXT, PRIMARY KEY (comic_id, name, role));
DELETE FROM comic_info;
"""
# The cover and details that were uploaded with a comic, to delete them with it
TO_VERSION_12 = "CREATE TABLE IF NOT EXISTS beside (comic_id TEXT, name TEXT, sum TEXT NOT NULL, PRIMARY KEY (comic_id, name));"
# Each library starts with what the one switch for all said
SWITCHES = """
UPDATE libraries SET finding=1 WHERE removed=0 AND EXISTS (SELECT 1 FROM settings WHERE key='running' AND value='true');
DELETE FROM settings WHERE key='running';
"""
TO_VERSION_13 = "ALTER TABLE libraries ADD COLUMN finding INTEGER NOT NULL DEFAULT 0;" + SWITCHES
# A comic, or a series of a library: the other columns are empty
TO_VERSION_14 = """
CREATE TABLE IF NOT EXISTS hidden (user_id TEXT, library TEXT, series TEXT, comic_id TEXT, since REAL NOT NULL,
  PRIMARY KEY (user_id, library, series, comic_id));
"""
# The age a comic is for: `age` as its file says, `age_set` by the admin, which wins. Read each ComicInfo.xml again for it
TO_VERSION_15 = """
ALTER TABLE comics ADD COLUMN age INTEGER;
ALTER TABLE comics ADD COLUMN age_set INTEGER;
ALTER TABLE users ADD COLUMN age_limit INTEGER;
ALTER TABLE users ADD COLUMN unrated INTEGER NOT NULL DEFAULT 0;
DELETE FROM comic_info;
"""
# When a comic was marked as unread, as what was read before may arrive later. And the reading time that was counted
TO_VERSION_18 = """
CREATE TABLE IF NOT EXISTS unread (user_id TEXT, comic_id TEXT, at REAL NOT NULL, PRIMARY KEY (user_id, comic_id));
CREATE TABLE IF NOT EXISTS counted (user_id TEXT, id TEXT, at REAL NOT NULL, PRIMARY KEY (user_id, id));
"""
# `ended` has the sign-ins that were ended from another device, so that this one can be told
TO_VERSION_20 = """
ALTER TABLE users ADD COLUMN download INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN near_end INTEGER NOT NULL DEFAULT 1;
ALTER TABLE sessions ADD COLUMN id TEXT;
ALTER TABLE sessions ADD COLUMN device TEXT NOT NULL DEFAULT '';
ALTER TABLE sessions ADD COLUMN used REAL;
UPDATE sessions SET id=lower(hex(randomblob(16)));
CREATE TABLE IF NOT EXISTS ended (token TEXT PRIMARY KEY, expires REAL NOT NULL);
"""
# What is in each EPUB, what a person said it is, and those that are in no list, with the reason: "locked", "broken" or "twin"
TO_VERSION_21 = """
ALTER TABLE comics ADD COLUMN kind TEXT NOT NULL DEFAULT 'comic';
CREATE INDEX IF NOT EXISTS same_file ON comics (size, fingerprint);
CREATE TABLE IF NOT EXISTS epubs (fingerprint TEXT PRIMARY KEY, kind TEXT NOT NULL, found TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS epub_kinds (fingerprint TEXT PRIMARY KEY, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS left_out (library TEXT, path TEXT, size INTEGER NOT NULL, mtime INTEGER NOT NULL, fingerprint TEXT NOT NULL,
  reason TEXT NOT NULL, PRIMARY KEY (library, path));
"""
# The contents found in a book: `null` if its own are good, and an empty list if none were found, or they were removed
TO_VERSION_22 = """
CREATE TABLE IF NOT EXISTS made_contents (fingerprint TEXT PRIMARY KEY, entries TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS highlights (user_id TEXT, id TEXT, comic_id TEXT NOT NULL, chapter INTEGER NOT NULL, panel INTEGER NOT NULL,
  start INTEGER NOT NULL, end INTEGER NOT NULL, text TEXT NOT NULL, color TEXT NOT NULL, note TEXT NOT NULL, created REAL NOT NULL,
  PRIMARY KEY (user_id, id));
CREATE INDEX IF NOT EXISTS highlighted ON highlights (comic_id, user_id);
"""
# What the admin calls a genre of the files, or nothing to leave it out. The key is the genre without capitals
TO_VERSION_17 = "CREATE TABLE IF NOT EXISTS genre_rules (key TEXT PRIMARY KEY, genre TEXT NOT NULL, name TEXT NOT NULL);"
TO_VERSION_16 = """
CREATE TABLE IF NOT EXISTS bookmarks (user_id TEXT, comic_id TEXT, page INTEGER, panel INTEGER, note TEXT NOT NULL, created REAL NOT NULL,
  PRIMARY KEY (user_id, comic_id, page, panel));
"""
# `missing` of a comic: 0 its file is there, 1 it is not, 2 the admin deleted it
MAX_ATTEMPTS = 3
USED_SECONDS = 3600      # how exactly the last use of a sign-in, or a key, is known
MOST_HIGHLIGHTS, MOST_HIGHLIGHTS_IN_ALL = 5000, 50_000      # of one user, in one book and in all
# How far in a book one is, from 0 to 1, by the length of its text, and the last paragraph that began on the screen
TO_VERSION_23 = """
ALTER TABLE progress ADD COLUMN share REAL;
ALTER TABLE progress ADD COLUMN upto INTEGER;
"""
# The stars that the files give, and those of each user. Look into each file again for them. What a person said an EPUB is stays
TO_VERSION_24 = """
ALTER TABLE comics ADD COLUMN stars REAL;
CREATE TABLE IF NOT EXISTS ratings (user_id TEXT, comic_id TEXT, stars INTEGER NOT NULL, at REAL NOT NULL, PRIMARY KEY (user_id, comic_id));
CREATE TABLE IF NOT EXISTS forgotten (library TEXT, path TEXT, size INTEGER NOT NULL, mtime INTEGER NOT NULL, PRIMARY KEY (library, path));
DELETE FROM comic_info;
DELETE FROM epubs;
"""
# How sure the finder is of each page that is shown whole but could be split: a JSON list. NULL until the panels are found again
TO_VERSION_25 = "ALTER TABLE comics ADD COLUMN splits TEXT;"
# `files`: what KOReader calls a file, and how many pages a comic has
TO_VERSION_26 = """
CREATE TABLE IF NOT EXISTS keys (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, opens TEXT NOT NULL UNIQUE, sync TEXT NOT NULL,
  sync_plain TEXT NOT NULL, created REAL NOT NULL, expires REAL, used REAL);
CREATE TABLE IF NOT EXISTS files (fingerprint TEXT PRIMARY KEY, sum TEXT, pages INTEGER);
CREATE INDEX IF NOT EXISTS file_sums ON files (sum);
CREATE TABLE IF NOT EXISTS synced (user_id TEXT, document TEXT, progress TEXT NOT NULL, percentage REAL NOT NULL, device TEXT NOT NULL,
  device_id TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (user_id, document));
"""
# `published`: the whole date. `sorts`: how the names of authors sort, where nobody would guess it. `own`: one's own columns of Calibre.
# `more`: what only the comic's page shows. The last three are JSON. Look into each file again
TO_VERSION_27 = """
ALTER TABLE comics ADD COLUMN language TEXT NOT NULL DEFAULT '';
ALTER TABLE comics ADD COLUMN isbn TEXT NOT NULL DEFAULT '';
ALTER TABLE comics ADD COLUMN published TEXT NOT NULL DEFAULT '';
ALTER TABLE comics ADD COLUMN sorts TEXT NOT NULL DEFAULT '';
ALTER TABLE comics ADD COLUMN own TEXT NOT NULL DEFAULT '';
ALTER TABLE comics ADD COLUMN more TEXT NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS comic_characters (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_teams (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS comic_arcs (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
CREATE TABLE IF NOT EXISTS saved_filters (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, library TEXT NOT NULL, name TEXT NOT NULL, home INTEGER NOT NULL,
  view TEXT NOT NULL, created REAL NOT NULL);
DELETE FROM comic_info;
DELETE FROM epubs;
"""
# A view is of a series in a library, or of one comic that has none
TO_VERSION_28 = """
CREATE TABLE IF NOT EXISTS own_settings (user_id TEXT PRIMARY KEY, settings TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS looks (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, colors TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS views (user_id TEXT, library TEXT, series TEXT, comic_id TEXT, view TEXT NOT NULL, PRIMARY KEY (user_id, library, series, comic_id));
"""
# `credit`: JSON, whose photo it is. `edited`: a person changed the words of the source. `state`: "person" when one saved it,
# else what the look-up of all authors came to: "found", "check" or "none"
TO_VERSION_29 = """
CREATE TABLE IF NOT EXISTS authors (name TEXT PRIMARY KEY, text TEXT NOT NULL, years TEXT NOT NULL, photo TEXT NOT NULL, source TEXT NOT NULL,
  link TEXT NOT NULL, credit TEXT NOT NULL, edited INTEGER NOT NULL, state TEXT NOT NULL, looked REAL NOT NULL);
"""
# `files`: JSON, each with its old place and size, the title's own first. `mark`: the same for copies that were kept together
TO_VERSION_30 = """
CREATE TABLE IF NOT EXISTS trash (key TEXT PRIMARY KEY, comic_id TEXT, library TEXT NOT NULL, title TEXT NOT NULL, files TEXT NOT NULL, size INTEGER NOT NULL,
  deleted REAL NOT NULL, uploaded INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS not_twice (comic_id TEXT PRIMARY KEY, mark TEXT NOT NULL);
"""
# The new name of an author, a series or a publisher. `library` is empty but for a series. `typed`: a correction as it was before a new name changed it to `now`
TO_VERSION_31 = """
CREATE TABLE IF NOT EXISTS name_rules (kind TEXT, library TEXT, key TEXT, old TEXT NOT NULL, now TEXT NOT NULL, PRIMARY KEY (kind, library, key));
CREATE TABLE IF NOT EXISTS typed (comic_id TEXT, field TEXT, value TEXT NOT NULL, now TEXT NOT NULL, PRIMARY KEY (comic_id, field));
CREATE TABLE IF NOT EXISTS lookups (comic_id TEXT PRIMARY KEY, state TEXT NOT NULL, wanted TEXT NOT NULL, results TEXT NOT NULL, tries INTEGER NOT NULL, at REAL NOT NULL);
ALTER TABLE users ADD COLUMN share INTEGER NOT NULL DEFAULT 0;
ALTER TABLE collections ADD COLUMN shared INTEGER NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS collection_gaps (id INTEGER PRIMARY KEY, collection_id TEXT NOT NULL, position INTEGER NOT NULL,
  series TEXT NOT NULL, number TEXT NOT NULL, volume TEXT NOT NULL, year TEXT NOT NULL);
"""
# The tags of the files were among the genres (`comic_tags`). The next scan parts them, also in
# what was corrected, which `part:` marks. What EPUBs say were all tags; a ComicInfo.xml with some is read again
TO_VERSION_32 = """
CREATE TABLE IF NOT EXISTS comic_labels (comic_id TEXT, position INTEGER, name TEXT NOT NULL, PRIMARY KEY (comic_id, position));
DELETE FROM comic_info WHERE json_extract(found, '$.tags') IS NOT NULL;
UPDATE epubs SET found=json_set(json_remove(found, '$.details.tags'), '$.details.labels', json_extract(found, '$.details.tags')) WHERE json_extract(found, '$.details.tags') IS NOT NULL;
INSERT OR REPLACE INTO settings SELECT 'part:' || comic_id, 'true' FROM corrected WHERE field='genres';
"""
# What a scan saw of a title, see `scan._seen`
TO_VERSION_33 = "CREATE TABLE IF NOT EXISTS looked (comic_id TEXT PRIMARY KEY, mark TEXT NOT NULL);"
TO_VERSION_34 = "ALTER TABLE users ADD COLUMN watch INTEGER NOT NULL DEFAULT 0;"
# The panel finder that did a comic. NULL if none did, or one from before it saved how sure it is
TO_VERSION_35 = """
ALTER TABLE comics ADD COLUMN finder TEXT;
UPDATE comics SET finder='pair-1' WHERE splits IS NOT NULL;
"""
TO_VERSION_36 = "CREATE INDEX IF NOT EXISTS shelved ON comics (library, missing, kind, state);"      # for counting
# The contents that were made for a book by title, as another copy can be hidden. And where a password was right
TO_VERSION_37 = """
CREATE TABLE made_for (comic_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, entries TEXT NOT NULL);
INSERT INTO made_for SELECT c.id, c.fingerprint, max(m.entries) FROM made_contents m JOIN comics c ON c.fingerprint=m.fingerprint GROUP BY c.id;
DROP TABLE made_contents;
ALTER TABLE made_for RENAME TO made_contents;
CREATE TABLE IF NOT EXISTS places (name TEXT, place TEXT, at REAL NOT NULL, PRIMARY KEY (name, place));
"""
TO_VERSION_38 = "ALTER TABLE users ADD COLUMN admin INTEGER NOT NULL DEFAULT 0;"
TO_VERSION_39 = "ALTER TABLE keys ADD COLUMN admin INTEGER NOT NULL DEFAULT 0;"      # manages the library, through the API
TO_VERSION_40 = "CREATE TABLE IF NOT EXISTS sync_marks (id TEXT PRIMARY KEY, key_id TEXT NOT NULL, at REAL NOT NULL, marks BLOB NOT NULL);"      # what an app knew
TO_VERSION_41 = "CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, action TEXT NOT NULL, who TEXT, key TEXT, about TEXT, count INTEGER NOT NULL DEFAULT 1, place TEXT);"      # what admins can look up, see audit.py
TO_VERSION_42 = "CREATE TABLE IF NOT EXISTS matched (comic_id TEXT PRIMARY KEY, provider TEXT NOT NULL, id TEXT NOT NULL, at REAL NOT NULL);"
TO_VERSION_43 = "ALTER TABLE comics ADD COLUMN magazine INTEGER NOT NULL DEFAULT 0;CREATE TABLE IF NOT EXISTS magazines (fingerprint TEXT PRIMARY KEY, comic_id TEXT NOT NULL);"
TO_VERSION_44 = """ALTER TABLE libraries ADD COLUMN guided INTEGER NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS columns (fingerprint TEXT PRIMARY KEY, state TEXT NOT NULL, asked INTEGER NOT NULL DEFAULT 0, priority REAL NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '', pages_done INTEGER NOT NULL DEFAULT 0, page_count INTEGER NOT NULL DEFAULT 0, finder TEXT);
"""
# The pages of a file that could not be read, as [number, name], when its panels or its `columns` were found. No row: nobody looked yet
TO_VERSION_45 = "CREATE TABLE IF NOT EXISTS damaged (fingerprint TEXT, columns INTEGER, pages TEXT NOT NULL, PRIMARY KEY (fingerprint, columns));"
TO_VERSION_46 = "ALTER TABLE collections ADD COLUMN library TEXT;"      # none: its first title decides
LISTING = Turns(1, 30, 20)     # several long lists at the same time take far longer than one after the other. Only some wait, as the threads they wait in are needed by all others
MOST_FILTERS = 50
MOST_BOOKMARKS, MOST_BOOKMARKS_IN_ALL = 2000, 50_000        # of one user, in one title and in all
MOST_COLLECTIONS, MOST_GAPS = 500, 50_000       # of one user
MOST_COUNTED = 20_000       # the reading reports of one user that are remembered, in case they are sent again
MOST_FINISHES = 500         # of one user and title
MOST_LOOKS = 20
FINDER_KEYS = {finder: "own" if finder == OWN else "sure" for finder in SURENESS}      # `sure` is from before there was a choice
FROM_FILES = "SELECT comic_id, tag AS name FROM comic_tags UNION ALL SELECT comic_id, name FROM comic_labels"     # genres and tags, which are renamed alike
HIGHLIGHT = "id, chapter, panel, start, end, text, color, note, created"
FORGOTTEN = "EXISTS (SELECT 1 FROM forgotten f WHERE f.library=o.library AND f.path=o.path AND f.size=o.size AND f.mtime=o.mtime)"
FEW = 500
# A mark from later than now is from before the server's clock was set back, and would keep out all that is read
NOT_UNREAD_SINCE = "WHERE NOT EXISTS (SELECT 1 FROM unread WHERE user_id=? AND comic_id=? AND at>? AND at<=strftime('%s','now')+60)"


def _split(sure, asked):
    """Whether a page that the finder is this `sure` of is split in a library that asks for so many percent."""
    return sure * 100 >= asked


def _damaged(pages):
    """Those that could not be read have no size."""
    return json.dumps([[n, page["name"]] for n, page in enumerate(pages, 1) if not page["width"]], ensure_ascii=False)


def _asked(chosen, finder):
    """How sure this finder must be of a page to split it, in percent. `chosen`: what was set for the library, for each finder."""
    return (chosen or {}).get(FINDER_KEYS[finder], SURENESS[finder])


def _hidden(db, user):
    """Since when this user hid what from Home."""
    return {(r["library"], r["series"], r["comic_id"]): r["since"] for r in db.execute("SELECT * FROM hidden WHERE user_id=?", (user["id"],))}


def _finished(db, user):
    """When this user first finished each comic."""
    return dict(db.execute("SELECT comic_id, min(finished) FROM finishes WHERE user_id=? AND finished>0 GROUP BY comic_id", (user["id"],)).fetchall())


# Not part of the store, which is copied to the worker process
CORRECTING = threading.Lock()
COVERING = threading.Lock()


class Replaced(Exception):
    """The comic has another file now."""


def _remember(db, comic_id, source):
    """The provider that something of this title is from now, and its id there."""
    db.execute("INSERT OR REPLACE INTO matched (comic_id, provider, id, at) VALUES (?,?,?,?)", (comic_id, *source, time.time()))


def _forget(db, comic_id):
    """Where it was looked up, once nothing can be from there: no detail is corrected, and it has no cover of its own."""
    db.execute("DELETE FROM matched WHERE comic_id=? AND NOT EXISTS (SELECT 1 FROM corrected c WHERE c.comic_id=matched.comic_id) "
               "AND NOT EXISTS (SELECT 1 FROM comics c WHERE c.id=matched.comic_id AND c.own_cover<>'')", (comic_id,))


class Store:
    """Opens a short connection per operation, so threads and processes can share it."""

    def __init__(self, data):
        self.data = Path(data)
        self.panels = self.data / "panels"
        self.corrections = self.data / "corrections"
        self.covers = self.data / "covers"
        self.panels.mkdir(parents=True, exist_ok=True)
        self.given = self.data / "given"
        self.column_files = self.data / "columns"
        self.file = self.data / "panelglide.db"
        self.unreadable = {}        # fingerprints of files whose ComicInfo.xml cannot be read, and until when they are left alone
        self.arriving = set()       # uploads that are being added, as (library, path). Scans leave them alone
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
            script, old = SCHEMA, False
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='comics'").fetchone():
                self._copy()
                old = True
                later = ((5, TO_VERSION_5), (6, TO_VERSION_6), (7, TO_VERSION_7), (8, TO_VERSION_8), (9, TO_VERSION_9),
                         (10, TO_VERSION_10), (11, TO_VERSION_11), (12, TO_VERSION_12), (13, TO_VERSION_13), (14, TO_VERSION_14),
                         (15, TO_VERSION_15), (16, TO_VERSION_16), (17, TO_VERSION_17), (18, TO_VERSION_18), (20, TO_VERSION_20), (21, TO_VERSION_21), (22, TO_VERSION_22), (23, TO_VERSION_23), (24, TO_VERSION_24), (25, TO_VERSION_25), (26, TO_VERSION_26), (27, TO_VERSION_27), (28, TO_VERSION_28), (29, TO_VERSION_29), (30, TO_VERSION_30), (31, TO_VERSION_31), (32, TO_VERSION_32), (33, TO_VERSION_33), (34, TO_VERSION_34), (35, TO_VERSION_35), (36, TO_VERSION_36), (37, TO_VERSION_37), (38, TO_VERSION_38), (39, TO_VERSION_39), (40, TO_VERSION_40), (41, TO_VERSION_41), (42, TO_VERSION_42), (43, TO_VERSION_43), (44, TO_VERSION_44), (45, TO_VERSION_45), (46, TO_VERSION_46))
                script = "".join(change for version, change in later if before < version) if before > 3 else "".join((
                                  TO_VERSION_1 if before < 1 else "", TO_VERSION_3 if before < 3 else "",
                                  BEFORE_VERSION_4, SCHEMA, AFTER_VERSION_4, TO_VERSION_9, TO_VERSION_10, TO_VERSION_11, TO_VERSION_12, SWITCHES))
            # executescript would end the transaction, so run the statements one by one
            for statement in filter(str.strip, script.split(";")):
                db.execute(statement)
            if old and before < 46:
                self._split_collections(db)
            if old:     # version 19 stores names in one form
                details.mend(db)
                details.look_again(db)      # what changed here can come from the files
            db.execute(f"PRAGMA user_version={VERSION}")

    @staticmethod
    def _split_collections(db):
        """Gives each collection the library of its titles. One with titles of several becomes one for each: that with the most keeps it, with its gaps."""
        for one in db.execute("SELECT * FROM collections ORDER BY created, id").fetchall():
            by_library, deleted = {}, {}
            for r in db.execute("SELECT c.id, c.library, c.missing FROM collection_comics l JOIN comics c ON c.id=l.comic_id WHERE l.collection_id=? ORDER BY l.position", (one["id"],)):
                (deleted if r["missing"] == 2 else by_library).setdefault(r["library"], []).append(r["id"])
            for library in by_library:      # those can be put back, but decide nothing where there are others
                by_library[library] += deleted.get(library, [])
            if by_library := by_library or deleted:
                Store._divide(db, one, by_library)

    @staticmethod
    def leave_removed(db):
        """A collection whose library was removed goes where its titles are found now, such as after its folder got another name or was divided into several.

        Not while most of them still wait in the removed one, which can come back. Those that were missing already do not count, but wait there in one of
        their own, as they can turn up in a library that is scanned later. One without any title is for no library then: nothing else could lead it to another."""
        db.execute("UPDATE collections SET library=NULL WHERE library IN (SELECT id FROM libraries WHERE removed=1) AND NOT EXISTS (SELECT 1 FROM collection_comics WHERE collection_id=id)")
        rows = db.execute("SELECT o.id AS collection, c.id, c.library, c.missing, x.removed FROM collections o JOIN libraries lost ON lost.id=o.library AND lost.removed=1 "
                          "JOIN collection_comics l ON l.collection_id=o.id JOIN comics c ON c.id=l.comic_id JOIN libraries x ON x.id=c.library WHERE c.missing<2 ORDER BY o.id, l.position").fetchall()
        for key, titles in itertools.groupby(rows, key=lambda r: r["collection"]):
            by_library, found = {}, 0
            for r in titles:
                by_library.setdefault(r["library"], []).append(r["id"])
                if not (r["removed"] and r["missing"]):
                    found += -1 if r["removed"] else 1
            if found > 0:
                Store._divide(db, db.execute("SELECT * FROM collections WHERE id=?", (key,)).fetchone(), by_library)

    @staticmethod
    def _divide(db, one, by_library):
        """Gives this collection the library with the most of these titles, one that is there if it can be, and makes another one of it for each other library."""
        libraries = {r["id"]: r for r in db.execute("SELECT * FROM libraries")}
        first, *others = sorted(by_library, key=lambda key: (key not in libraries or libraries[key]["removed"], -len(by_library[key])))
        db.execute("UPDATE collections SET library=? WHERE id=?", (first, one["id"]))
        for library in others:
            used = {alike(r[0]) for r in db.execute("SELECT name FROM collections WHERE user_id=? UNION ALL SELECT name FROM saved_filters WHERE user_id=?", (one["user_id"], one["user_id"]))}
            ends = (f" ({libraries[library]['name'] if library in libraries else library}){f' {n}' if n > 1 else ''}"[-100:] for n in itertools.count(1))
            name = next(name for end in ends if alike(name := one["name"][:100 - len(end)] + end) not in used)
            key = uuid.uuid4().hex
            db.execute("INSERT INTO collections (id, user_id, name, created, shared, library) VALUES (?,?,?,?,?,?)", (key, one["user_id"], name, one["created"], one["shared"], library))
            db.executemany("UPDATE collection_comics SET collection_id=? WHERE collection_id=? AND comic_id=?", [(key, one["id"], comic) for comic in by_library[library]])

    def _copy(self):
        """Keep the database as it was. Reads through its own connection, which sees nothing of the upgrade."""
        temporary = self.data / "panelglide-before.tmp"
        temporary.unlink(missing_ok=True)
        with closing(sqlite3.connect(self.file, timeout=30)) as db, closing(sqlite3.connect(temporary)) as copy:
            db.backup(copy)
            if copy.execute("SELECT 1 FROM sqlite_master WHERE name='sessions'").fetchone():        # one that ended since must not work again when someone goes back
                copy.execute("PRAGMA secure_delete=ON")
                copy.execute("DELETE FROM sessions")
                copy.commit()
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

    def largest_page(self):
        """How many pixels a page may have."""
        return self.get("largest_page", LARGE // 1_000_000) * 1_000_000

    def comic(self, comic_id):
        """For the app's own work. For a person, use `seen`."""
        with self.db() as db:
            return db.execute("SELECT c.*, l.folder FROM comics c JOIN libraries l ON l.id=c.library WHERE c.id=?",
                              (comic_id,)).fetchone()

    def seen(self, user, comic_id):
        """The comic if this user may see it, else None."""
        allowed, values = rule(user)
        with self.db() as db:
            return db.execute("SELECT c.*, l.folder FROM comics c JOIN libraries l ON l.id=c.library "
                              f"WHERE c.id=? AND {allowed}", (comic_id, *values)).fetchone()

    # --- queue ---
    # A comic is worked on when finding is on for its library, or when the admin asked for this one: a setting `asked:<its id>`.
    # One that a Rescan without panels found waits, also when finding is on: a setting `later:<its id>`

    def recover(self):
        """Requeue what a stopped worker left half done; give up on a comic that keeps killing it."""
        with self.db() as db:
            killers = db.execute("SELECT id FROM comics WHERE state='processing' AND attempts>=?", (MAX_ATTEMPTS,)).fetchall()
        for one in killers:
            self.fail(one["id"], "The worker stopped unexpectedly on this comic")
        with self.db() as db:
            db.execute("UPDATE comics SET state='queued', pages_done=0 WHERE state='processing'")
            db.execute(ANSWERED)
            db.execute("UPDATE columns SET state='failed', asked=0, error='The worker stopped unexpectedly on this magazine' WHERE state='processing' AND attempts>=?", (MAX_ATTEMPTS,))
            db.execute("UPDATE columns SET state='waiting', pages_done=0 WHERE state='processing'")

    @staticmethod
    def _next(away):
        """The next comic to process: asked for, or from the libraries where panels are looked for, but not from those in `away`."""
        return ("(SELECT c.id FROM comics c JOIN libraries l ON l.id=c.library WHERE c.state='queued' AND c.missing=0 AND c.kind='comic' AND c.magazine=0 "
                f"AND l.removed=0 AND (l.finding=1 AND NOT {LATER} OR {ASKED}) AND l.id NOT IN ({','.join('?' * len(away))}) "
                "ORDER BY c.priority DESC, c.path LIMIT 1)")

    def waits(self, away=()):
        """Whether `claim` would give a comic."""
        with self.db() as db:
            return db.execute(f"SELECT {self._next(away)}", tuple(away)).fetchone()[0] is not None

    def claim(self, away=()):
        with self.db() as db:
            row = db.execute(
                f"UPDATE comics SET state='processing', attempts=attempts+1, pages_done=0, error='' WHERE id={self._next(away)} RETURNING id", tuple(away)).fetchone()
        return row and self.comic(row["id"])

    def finding(self, library=None):
        """Whether panels are looked for in this library, or in any."""
        with self.db() as db:
            return db.execute("SELECT 1 FROM libraries WHERE removed=0 AND finding=1 AND (id=? OR ? IS NULL)", (library, library)).fetchone() is not None

    def wanted(self):
        """Whether there can be work: finding is on somewhere, or a comic was asked for."""
        with self.db() as db:
            # From the few settings, not from all the comics: this runs every second
            asked = db.execute("SELECT 1 FROM settings s JOIN comics c ON c.id=substr(s.key, 7) JOIN libraries l ON l.id=c.library "
                               "WHERE s.key>='asked:' AND s.key<'asked;' AND c.state='queued' AND c.magazine=0 AND c.missing=0 AND l.removed=0").fetchone()
        return asked is not None or self.finding()

    def asked(self, comic_id):
        return self.get(f"asked:{comic_id}", False)

    def finds(self, comic):
        """Whether the panels of this comic are looked for now. Never those of a magazine, which it can have become meanwhile."""
        with self.db() as db:
            if db.execute("SELECT 1 FROM comics WHERE id=? AND magazine=1", (comic["id"],)).fetchone():
                return False
        return self.asked(comic["id"]) or (self.finding(comic["library"]) and not self.get(f"later:{comic['id']}", False))

    def not_later(self, library=None):
        """The comics that a Rescan without panels left here, or in all, are in line like any other."""
        with self.db() as db:
            db.execute("DELETE FROM settings WHERE key>='later:' AND key<'later;' AND (? IS NULL OR substr(key, 7) IN "
                       "(SELECT id FROM comics WHERE library=?))", (library, library))

    def ask(self, comic_id):
        """Find the panels of this comic, or find them again, also when finding is off for its library."""
        self._mark_file(self.comic(comic_id))
        self.retry(comic_id)
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO settings SELECT 'asked:' || id, 'true' FROM comics WHERE id=? AND kind='comic' AND magazine=0", (comic_id,))
        self.bump(comic_id)

    def set_finding(self, on, library=None):
        """Start or pause in this library, or in all. A pause also drops the comics that were asked for there."""
        if on:
            self.not_later(library)
        else:
            self._drop_asked(library)
        with self.db() as db:
            db.execute("UPDATE libraries SET finding=? WHERE removed=0 AND (id=? OR ? IS NULL)", (bool(on), library, library))

    def _drop_asked(self, library=None):
        with self.db() as db:
            dropped = db.execute("DELETE FROM settings WHERE key>='asked:' AND key<'asked;' AND (? IS NULL OR substr(key, 7) IN "
                                 "(SELECT id FROM comics WHERE library=?)) RETURNING substr(key, 7) id", (library, library)).fetchall()
        self._as_before([one["id"] for one in dropped])

    def _as_before(self, comic_ids):
        """Comics that wait to be found again, but will not be now, are done with the panels they have."""
        with self.db() as db:
            comics = [db.execute("SELECT id, size, mtime, fingerprint, direction FROM comics WHERE id=?", (one,)).fetchone() for one in comic_ids]
        same = [(c["id"], c["size"], c["mtime"]) for c in comics if c and self._same_file(c) and not self._use_given(c, "queued")]
        with self.db() as db:
            db.executemany("UPDATE comics SET state='done', attempts=0, pages_done=page_count WHERE id=? AND state='queued' AND size=? AND mtime=?", same)

    def _use_given(self, comic, state, error=""):
        """A comic in this state that keeps the panels from before gets the pages that came from another instance meanwhile, and is done. False without any."""
        given = self.given_pages(comic, (self.read_panels(comic["id"]) or {}).get("detector"))
        if not given:
            return False
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM comics WHERE id=? AND state=? AND size=? AND mtime=?", (comic["id"], state, comic["size"], comic["mtime"])).fetchone():
                return False
            saved = self.read_panels(comic["id"])
            self.write_json(self.panels / f"{comic['id']}.json", {**saved, "pages": [given.get(p["name"], p) for p in saved["pages"]]})
            db.execute("UPDATE comics SET state='done', attempts=0, error=?, pages_done=page_count, unsure_pages=?, splits=? WHERE id=?",
                       (error, *self._unsure(comic["id"]), comic["id"]))
            self._keep_damaged(db, comic["fingerprint"], self.read_panels(comic["id"])["pages"])
            db.execute(ANSWERED)
            self.drop_given(comic["id"])
        return True

    def _same_file(self, comic):
        """Whether the panels that are saved are of the file as it is now. A new date alone does not make it another."""
        file = (self.read_panels(comic["id"]) or {}).get("comic")
        mark = "fingerprint" if file and "fingerprint" in file else "mtime"     # versions before 1.4 saved no fingerprint
        return bool(file) and (file["size"], file[mark]) == (comic["size"], comic[mark])

    def _mark_file(self, comic):
        """The panels of a comic that is done are of its file. From here on that shows, whatever its date was when they were found."""
        saved = self.read_panels(comic["id"])
        if saved and comic["state"] == "done" and "fingerprint" not in saved["comic"]:
            self.write_json(self.panels / f"{comic['id']}.json",
                            {**saved, "comic": {**saved["comic"], **{k: comic[k] for k in ("size", "mtime", "fingerprint")}}})

    def found_before(self, comic, finder):
        """The pages as they were found the last time, by name, if the file is still the same. How sure another finder was means nothing for this one."""
        if not self._same_file(comic):
            return {}
        result = self.read_panels(comic["id"])
        same = by(result.get("detector")) == by(finder)
        return {p["name"]: p if same else {k: v for k, v in p.items() if k != "sure"} for p in result["pages"]}

    def release(self, comic_id):
        """Put a comic back because of a pause or shutdown, which is not its fault."""
        with self.db() as db:
            db.execute("UPDATE comics SET state='queued', attempts=0, pages_done=0 WHERE id=? AND state='processing'",
                       (comic_id,))
        comic = self.comic(comic_id)
        if comic and not self.finds(comic):
            self._as_before([comic_id])

    def page_done(self, comic_id, done, total):
        """False if the comic changed or vanished since it was claimed."""
        with self.db() as db:
            return db.execute("UPDATE comics SET pages_done=?, page_count=? "
                              "WHERE id=? AND state='processing' AND missing=0", (done, total, comic_id)).rowcount == 1

    def finish(self, comic, result):
        """False if the comic changed meanwhile, or got its panels from another instance."""
        pages = result["pages"]
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")       # a correction meanwhile is counted here, or counts after this. An import is before or after all of it
            if not db.execute("SELECT 1 FROM comics WHERE id=? AND state='processing' AND size=? AND mtime=?", (comic["id"], comic["size"], comic["mtime"])).fetchone():
                return False
            self.write_json(self.panels / f"{comic['id']}.json", result)
            db.execute("UPDATE comics SET state='done', attempts=0, page_count=?, pages_done=?, unsure_pages=?, splits=?, finder=?, processed=? WHERE id=?",
                       (len(pages), len(pages), *self._unsure(comic["id"]), result.get("detector"), time.time(), comic["id"]))
            self._keep_damaged(db, comic["fingerprint"], pages)
            db.execute(ANSWERED)
            self.drop_given(comic["id"])
        return True

    def fail(self, comic_id, error):
        """A comic that has panels from before is done with those, and says why they were not found again."""
        comic = self.comic(comic_id)
        state = "done" if comic and self._same_file(comic) else "failed"
        if state == "done" and self._use_given(comic, "processing", str(error)[:500]):
            return
        with self.db() as db:
            db.execute("UPDATE comics SET state=?, error=? WHERE id=? AND state='processing'", (state, str(error)[:500], comic_id))
            db.execute(ANSWERED)

    def retry(self, comic_id):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM comics WHERE id=? AND state='done'", (comic_id,)).fetchone():
                self.drop_given(comic_id)       # all pages are looked at now. After a failure, those that wait are still to be used
            db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0 "
                       "WHERE id=? AND kind='comic' AND magazine=0 AND state IN ('failed','done')", (comic_id,))

    def bump(self, comic_id):
        with self.db() as db:
            db.execute("UPDATE comics SET priority=? WHERE id=? AND state='queued'", (time.time(), comic_id))

    def set_direction(self, comic_id, direction):
        """Re-sort the saved panels; the boxes themselves do not depend on the direction. Of the corrected pages, those that have an order of their own keep it."""
        with CORRECTING, self.db() as db:
            db.execute("BEGIN IMMEDIATE")       # the worker or an import saves its panels before or after all of this
            before = db.execute("SELECT direction FROM comics WHERE id=?", (comic_id,)).fetchone()
            # A comic being worked on starts again, so its panels are not saved in the old order
            db.execute("UPDATE comics SET direction=?, attempts=CASE state WHEN 'processing' THEN 0 ELSE attempts END, "
                       "state=CASE state WHEN 'processing' THEN 'queued' ELSE state END WHERE id=?",
                       (direction, comic_id))
            fixed = self._corrections(comic_id) if before and before[0] != direction else {}
            turned = {name: self.turned(fix, before[0], direction) for name, fix in fixed.items()}
            if turned != fixed:
                self.write_json(self.corrections / f"{comic_id}.json", {"schema": 1, "pages": turned})
            result = self.read_panels(comic_id)
            if result and result["direction"] != direction:
                for page in result["pages"]:
                    self._sort(page, direction)
                self.write_json(self.panels / f"{comic_id}.json", {**result, "direction": direction})
                db.execute("UPDATE progress SET panel=0 WHERE comic_id=?", (comic_id,))      # the panel with that number is another one now

    # --- columns of magazines ---
    # By fingerprint, so that they survive whatever happens to the title, and copies are done once. A magazine without a row was never looked at.
    # `comics.state` is about panels, and stays as it is

    def set_guided(self, on, library=None):
        """Look for columns in the magazines of this library, or of all, or stop. That also drops those that were asked for there."""
        with self.db() as db:
            db.execute("UPDATE libraries SET guided=? WHERE removed=0 AND (id=? OR ? IS NULL)", (bool(on), library, library))
            if not on:      # with the columns from before, where there are any
                db.execute("UPDATE columns SET asked=0, state=CASE WHEN state='waiting' AND finder IS NOT NULL THEN 'done' ELSE state END "
                           "WHERE fingerprint IN (SELECT fingerprint FROM comics WHERE library=? OR ? IS NULL)", (library, library))

    def guiding(self):
        """Whether there can be magazines to do. This runs every second."""
        with self.db() as db:
            return bool(db.execute("SELECT EXISTS (SELECT 1 FROM libraries WHERE removed=0 AND guided=1) OR EXISTS (SELECT 1 FROM columns WHERE asked=1 AND state='waiting')").fetchone()[0])

    def claim_magazine(self, away=()):
        """The next magazine to find columns in, but none from the libraries in `away`. Those that were opened or asked for go first."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT c.id, c.fingerprint FROM comics c JOIN libraries l ON l.id=c.library LEFT JOIN columns k ON k.fingerprint=c.fingerprint "
                             "WHERE c.magazine=1 AND c.kind='comic' AND c.missing=0 AND l.removed=0 AND (k.state IS NULL AND l.guided=1 OR k.state='waiting' AND (k.asked=1 OR l.guided=1)) "
                             f"AND l.id NOT IN ({','.join('?' * len(away))}) ORDER BY coalesce(k.priority, 0) DESC, c.path LIMIT 1", tuple(away)).fetchone()
            if row:
                db.execute("INSERT INTO columns (fingerprint, state, attempts) VALUES (?, 'processing', 1) "
                           "ON CONFLICT (fingerprint) DO UPDATE SET state='processing', attempts=attempts+1, pages_done=0, error=''", (row["fingerprint"],))
        return row and self.comic(row["id"])

    def guides(self, comic):
        """Whether columns are still wanted in this one: it can be a comic by now, or switched off."""
        with self.db() as db:
            return db.execute("SELECT 1 FROM comics c JOIN libraries l ON l.id=c.library LEFT JOIN columns k ON k.fingerprint=c.fingerprint "
                              "WHERE c.id=? AND c.fingerprint=? AND c.magazine=1 AND l.removed=0 AND (l.guided=1 OR k.asked=1)", (comic["id"], comic["fingerprint"])).fetchone() is not None

    def columns_page_done(self, comic, done, count):
        with self.db() as db:
            db.execute("UPDATE columns SET pages_done=?, page_count=? WHERE fingerprint=? AND state='processing'", (done, count, comic["fingerprint"]))

    def finish_columns(self, comic, result):
        self.column_files.mkdir(exist_ok=True)
        self.write_json(self._columns_file(comic), result)
        count = len(result["pages"])
        with self.db() as db:
            db.execute("UPDATE columns SET state='done', asked=0, attempts=0, priority=0, error='', pages_done=?, page_count=?, finder=? WHERE fingerprint=?",
                       (count, count, result["finder"], comic["fingerprint"]))
            self._keep_damaged(db, comic["fingerprint"], result["pages"], columns=True)

    def fail_columns(self, comic, error):
        """It is not tried again until somebody asks. Columns from before stay."""
        with self.db() as db:
            db.execute("UPDATE columns SET state='failed', asked=0, error=? WHERE fingerprint=? AND state='processing'", (str(error)[:500], comic["fingerprint"]))

    def release_columns(self, comic, left=False):
        """Put it back, because of a pause or a shutdown. Or it is `left` for a comic: then the times that the worker ended on it still count."""
        with self.db() as db:
            db.execute("UPDATE columns SET state=CASE WHEN asked=0 AND finder IS NOT NULL THEN 'done' ELSE 'waiting' END, attempts=CASE WHEN ? THEN attempts-1 ELSE 0 END, pages_done=0 "
                       "WHERE fingerprint=? AND state='processing'", (left, comic["fingerprint"]))

    def ask_columns(self, comic_id):
        """Find the columns of this magazine, or find them again, also where that is off for its library."""
        with self.db() as db:
            db.execute("INSERT INTO columns (fingerprint, state, asked, priority) SELECT fingerprint, 'waiting', 1, ? FROM comics WHERE id=? AND magazine=1 "
                       "ON CONFLICT (fingerprint) DO UPDATE SET state='waiting', asked=1, priority=excluded.priority, attempts=0, error='', pages_done=0 WHERE state<>'processing'",
                       (time.time(), comic_id))

    def bump_columns(self, comic_id):
        """Somebody opens this magazine, so it goes first, if it waits."""
        with self.db() as db:
            db.execute("INSERT INTO columns (fingerprint, state, priority) SELECT c.fingerprint, 'waiting', ? FROM comics c JOIN libraries l ON l.id=c.library "
                       "WHERE c.id=? AND c.magazine=1 AND l.guided=1 ON CONFLICT (fingerprint) DO UPDATE SET priority=excluded.priority WHERE state='waiting'", (time.time(), comic_id))

    def columns_state(self, comic):
        """How far it is, or None if it is no magazine, or nobody wants its columns."""
        if not comic["magazine"]:
            return None
        with self.db() as db:
            row = db.execute("SELECT * FROM columns WHERE fingerprint=?", (comic["fingerprint"],)).fetchone()
            guided = db.execute("SELECT guided FROM libraries WHERE id=?", (comic["library"],)).fetchone()[0]
        if (not row or row["state"] == "waiting" and not row["asked"]) and not guided:
            return None
        return {"state": row["state"] if row else "waiting", "done": row["pages_done"] if row else 0, "count": row["page_count"] if row else 0, "error": row["error"] if row else ""}

    def guided_pages(self, comic):
        """The pages of a magazine with what guides through each: its `flow` and the `boxes` in order. None if nothing was found yet.

        Which comic pages have their panels is decided here, by how sure the finder must be in this library."""
        if not comic["magazine"]:
            return None
        try:
            saved = json.loads(self._columns_file(comic).read_text("utf-8"))["pages"]
        except FileNotFoundError:
            return None
        asked = self.sureness(comic["library"], OWN)

        def shown(page):
            flow, boxes = "", []
            if page["mode"] == "columns":
                flow, boxes = "columns", page["pieces"]
            elif page["mode"] == "panels" and _split(page["sure"], asked):
                flow, boxes = "panels", page["panels"]
            return {"name": page["name"], "width": page["width"], "height": page["height"], "mode": "full", "panels": [], "flow": flow, "boxes": boxes}
        return [shown(page) for page in saved]

    # --- pages that could not be read ---

    @staticmethod
    def _keep_damaged(db, fingerprint, pages, columns=False):
        db.execute("INSERT OR REPLACE INTO damaged VALUES (?,?,?)", (fingerprint, columns, _damaged(pages)))

    def know_damaged(self):
        """Looks in what was found before versions kept which pages could not be read. Takes a while for a large library, but only once."""
        with self.db() as db:
            old = [(r, False) for r in db.execute("SELECT id, fingerprint FROM comics c WHERE kind='comic' AND state='done' AND missing=0 "
                                                  "AND NOT EXISTS (SELECT 1 FROM damaged d WHERE d.fingerprint=c.fingerprint AND d.columns=0)")]
            old += [(r, True) for r in db.execute("SELECT fingerprint FROM columns k WHERE state='done' "
                                                  "AND NOT EXISTS (SELECT 1 FROM damaged d WHERE d.fingerprint=k.fingerprint AND d.columns=1)")]
        for i in range(0, len(old), 200):
            found = [(r["fingerprint"], columns, self._found_damaged(r, columns)) for r, columns in old[i:i + 200]]
            with self.db() as db:       # one that was done meanwhile knows better
                db.executemany("INSERT OR IGNORE INTO damaged VALUES (?,?,?)", [one for one in found if one[2] is not None])

    def _found_damaged(self, row, columns):
        """None if that cannot be told now, so that the next scan looks again."""
        try:
            found = json.loads(self._columns_file(row).read_text("utf-8")) if columns else self.read_panels(row["id"])
            # Panels from before 1.4 say nothing of a fingerprint. As the title is done, they are of its file, see `_mark_file`
            if not columns and found["comic"].get("fingerprint", row["fingerprint"]) != row["fingerprint"]:
                return None
            return _damaged(found["pages"])
        except FileNotFoundError:
            return "[]"
        except OSError:
            return None
        except (ValueError, KeyError, TypeError):      # there is nothing in it, or it is broken
            return "[]"

    def damaged(self, library=None):
        """The pages that could not be read, as [number, name], by title. Of a magazine those from finding its columns, if that was done."""
        with self.db() as db:
            rows = db.execute("SELECT c.id, CASE WHEN c.magazine=1 THEN coalesce(k.pages, p.pages) ELSE p.pages END AS pages FROM comics c "
                              "LEFT JOIN damaged p ON p.fingerprint=c.fingerprint AND p.columns=0 LEFT JOIN damaged k ON k.fingerprint=c.fingerprint AND k.columns=1 "
                              "WHERE c.kind='comic' AND (c.library=? OR ? IS NULL)", (library, library)).fetchall()
        return {key: json.loads(pages) for key, pages in rows if pages and pages != "[]"}

    def without_columns(self, library=None):
        """Why the columns of a magazine were not found, by title. Not of one that still has those from before."""
        with self.db() as db:
            return dict(db.execute("SELECT c.id, k.error FROM comics c JOIN columns k ON k.fingerprint=c.fingerprint "
                                   "WHERE c.magazine=1 AND k.state='failed' AND k.finder IS NULL AND (c.library=? OR ? IS NULL)", (library, library)).fetchall())

    def _columns_file(self, comic):
        return self.column_files / f"{comic['fingerprint']}.json"

    # --- details ---

    def details(self, comic_id):
        """The details in use, and what the scan found for the corrected ones."""
        with self.db() as db:
            return details.read(db, comic_id), details.found(db, comic_id)

    def matched(self, comic_id):
        """Where its details were looked up the last time, and when. None if they were not, or before this was kept."""
        with self.db() as db:
            row = db.execute("SELECT provider, id, at FROM matched WHERE comic_id=?", (comic_id,)).fetchone()
        return row and dict(row)

    def edit(self, user, comic_ids, changes, back=(), version=None, source=None):
        """Correct comics: `changes` gives the new values from the position in the list and the values now.

        All of them, or none and False if the user cannot see one. With `version`, only for that file. `source` gives, from the position, the provider and
        its id for what was found there, or None."""
        allowed, values = rule(user)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            seen = {r[0] for r in db.execute(f"SELECT c.id FROM comics c WHERE {allowed}", values)}
            if not seen.issuperset(comic_ids):
                return False
            for comic_id in comic_ids if version is not None else ():
                if db.execute("SELECT fingerprint FROM comics WHERE id=?", (comic_id,)).fetchone()[0] != version:
                    raise Replaced
            for i, comic_id in enumerate(dict.fromkeys(comic_ids)):
                details.change(db, comic_id, changes(i, details.read(db, comic_id)), back)
                if source and (where := source(i)):
                    _remember(db, comic_id, where)
                _forget(db, comic_id)       # also right away, where what was found is what the file says
            return True

    # --- reading ---

    def outline(self, user, library=None):
        """Every comic the user may see, in the order of `library`, with only what `shelves.outline` needs: in a large library all the rest takes long to read."""
        allowed, values = rule(user, library)
        with LISTING.turn(), self.db() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT c.id, c.library, c.title, c.series, c.series_index, c.added, c.missing, p.page, p.updated, p.started, p.finished FROM comics c "
                f"LEFT JOIN progress p ON p.comic_id=c.id AND p.user_id=? WHERE {allowed} ORDER BY c.title COLLATE NOCASE, c.id", (user["id"], *values))]
            hidden, first = _hidden(db, user), _finished(db, user)
        for r in rows:
            r["first_finished"] = first.get(r["id"])
            r["hidden_at"], r["series_hidden_at"] = hidden.get(("", "", r["id"])), hidden.get((r["library"], series_key(r["series"]), ""))
        return rows

    def library(self, user, library=None, beside=None, only=None, whole=False):
        """Every comic the user may see, with their place, its genres, authors and the tags of its file (`labels`), and for the admin the admin's own `tags`. With `beside`, only this comic and its series, and with `only` those with these ids. `whole` is for taking details along: an admin also gets the columns of Calibre that nobody sees."""
        allowed, values = rule(user, library)
        if only is not None:
            allowed, values = f"c.id IN ({','.join('?' * len(only))}) AND {allowed}", [*only, *values]
        with nullcontext() if beside or only is not None else LISTING.turn(), self.db() as db:
            if beside:
                key = series_key(beside["series"])
                spelled = [r[0] for r in db.execute("SELECT DISTINCT series FROM comics WHERE library=?", (beside["library"],)) if key and series_key(r[0]) == key]
                allowed, values = f"(c.id=? OR c.series IN ({','.join('?' * len(spelled))})) AND {allowed}", [beside["id"], *spelled, *values]
            # Not the descriptions themselves: they are longer than all the rest, and a list only tells whether there is one
            columns = ", ".join("c.description<>'' AS description" if d[0] == "description" else f"c.{d[0]}" for d in db.execute("SELECT * FROM comics LIMIT 0").description)
            rows = [dict(r) for r in db.execute(
                f"SELECT {columns}, p.page, p.panel, p.share, p.upto, p.updated, p.started, p.finished, r.stars AS own_stars, f.pages AS counted FROM comics c "
                f"LEFT JOIN progress p ON p.comic_id=c.id AND p.user_id=? LEFT JOIN ratings r ON r.comic_id=c.id AND r.user_id=? LEFT JOIN files f ON c.magazine=1 AND f.fingerprint=c.fingerprint WHERE {allowed} "
                "ORDER BY c.title COLLATE NOCASE, c.id", (user["id"], user["id"], *values))]
            lists = {"tags": {}, **{name: {} for name in details.LISTS}}
            only = f" WHERE comic_id IN ({','.join('?' * len(rows))})" if len(rows) < FEW else ""     # else reading all is faster
            ids = [r["id"] for r in rows] if only else []
            for name, (table, column) in details.LISTS.items():
                for r in db.execute(f"SELECT comic_id, {column} FROM {table}{only} ORDER BY comic_id, position", ids):
                    lists[name].setdefault(r[0], []).append(r[1])
            if runs(user):
                for r in db.execute(f"SELECT comic_id, tag_id FROM tagged{only}", ids):
                    lists["tags"].setdefault(r[0], []).append(r[1])
            hidden, first = _hidden(db, user), _finished(db, user)
            views = {(r["library"], r["series"], r["comic_id"]): r["view"] for r in db.execute("SELECT * FROM views WHERE user_id=?", (user["id"],))}
            asked = {r["key"].partition(":")[2]: json.loads(r["value"]) for r in db.execute("SELECT * FROM settings WHERE key>='splitting:' AND key<'splitting;'")}
            opened = {r["key"].partition(":")[2]: json.loads(r["value"]) for r in db.execute("SELECT * FROM settings WHERE key>='columns:' AND key<'columns;'")}
            ignored = {r["key"].partition(":")[2]: json.loads(r["value"]) for r in db.execute("SELECT * FROM settings WHERE key>='ignored:' AND key<'ignored;'")}
        some = limited(user)
        for r in rows:
            if (counted := r.pop("counted")) and not r["page_count"]:      # the panel finder counts the pages of others
                r["page_count"] = counted
            if some and r["uploaded"]:      # it counts for who sees it, but can be from a copy that they do not see
                r["age_set"] = None
            if r["splits"]:
                least = _asked(asked.get(r["library"]), by(r["finder"]))
                r["unsure_pages"] -= sum(_split(sure, least) for sure in json.loads(r["splits"]))
            # Comics from before the upgrade have no author rows until the next scan
            r["authors"] = lists["authors"].get(r["id"]) or ([r["authors"]] if r["authors"] else [])
            for name in ("genres", "labels", "tags", *details.NAMED):
                r[name] = lists[name].get(r["id"], [])
            r["sorts"], r["own"] = r["sorts"] and json.loads(r["sorts"]), r["own"] and json.loads(r["own"])
            if r["own"] and not runs(user):
                r["own"] = {name: value for name, value in r["own"].items() if name in opened.get(r["library"], ())}
            elif r["own"] and not whole and (unwanted := ignored.get(r["library"])):
                r["own"] = {name: value for name, value in r["own"].items() if name not in unwanted}
            r["first_finished"] = first.get(r["id"])
            series = series_key(r["series"])
            r["opens"] = views.get((r["library"], series, "") if series else ("", "", r["id"]))
            r["hidden_at"], r["series_hidden_at"] = hidden.get(("", "", r["id"])), hidden.get((r["library"], series, ""))
        return rows

    def hide(self, user_id, wanted, comic_id="", library="", series=""):
        """Leave a comic, or a series of a library, out of what Home continues. Reading it again brings it back."""
        with self.db() as db:
            if wanted:
                db.execute("INSERT OR REPLACE INTO hidden VALUES (?,?,?,?,?)", (user_id, library, series, comic_id, time.time()))
            else:
                db.execute("DELETE FROM hidden WHERE user_id=? AND library=? AND series=? AND comic_id=?", (user_id, library, series, comic_id))

    def save_place(self, user_id, comic_id, page, panel, age=0, share=None, upto=None):
        """A finished comic stays finished until it is read past its first page again.

        `age` is how many seconds ago the reader was there. A place that was held up, such as by a
        lost connection, does not replace one that is newer by more than a slow request explains, and
        does not bring back a comic marked as unread since."""
        now = time.time() - age
        with self.db() as db:
            db.execute(f"INSERT INTO progress (user_id, comic_id, page, panel, share, upto, updated, started) SELECT ?,?,?,?,?,?,?,? {NOT_UNREAD_SINCE} "
                       "ON CONFLICT(user_id, comic_id) DO UPDATE SET page=excluded.page, panel=excluded.panel, share=excluded.share, upto=excluded.upto, "
                       "updated=excluded.updated, finished=NULL, "
                       "started=CASE WHEN finished IS NULL THEN started ELSE excluded.started END "
                       "WHERE (finished IS NULL OR excluded.page>0) AND excluded.updated>updated-30",
                       (user_id, comic_id, page, panel, share, upto, now, now, user_id, comic_id, now))

    def learn_share(self, user_id, comic_id, page, panel, share):
        """Of a place that was saved without it, unless it is another one by now."""
        with self.db() as db:
            db.execute("UPDATE progress SET share=? WHERE user_id=? AND comic_id=? AND page=? AND panel=? AND share IS NULL", (share, user_id, comic_id, page, panel))

    def set_finished(self, user_id, comic_id, finished, age=0):
        """Reading a finished comic again keeps that it was finished; marking it as unread does not.

        `age` is how many seconds ago it was finished, see `save_place`."""
        now = time.time() - age
        with self.db() as db:
            if finished:
                db.execute(f"INSERT INTO progress (user_id, comic_id, page, updated, started, finished) SELECT ?,?,0,?,?,? {NOT_UNREAD_SINCE} "
                           "ON CONFLICT(user_id, comic_id) DO UPDATE SET updated=excluded.updated, finished=excluded.finished "
                           "WHERE excluded.updated>updated-30",
                           (user_id, comic_id, now, now, now, user_id, comic_id, now))
                if db.execute("SELECT count(*) FROM finishes WHERE user_id=? AND comic_id=?", (user_id, comic_id)).fetchone()[0] < MOST_FINISHES:
                    db.execute("DELETE FROM finishes WHERE user_id=? AND comic_id=? AND abs(finished-?)<2", (user_id, comic_id, now))      # sent again, as the answer was lost
                    db.execute(f"INSERT OR IGNORE INTO finishes SELECT ?,?,? {NOT_UNREAD_SINCE}", (user_id, comic_id, now, user_id, comic_id, now))
            else:
                # If reading this brought its hidden series back to Home, it stays there
                comic = db.execute("SELECT c.library, c.series, p.updated FROM comics c JOIN progress p ON p.comic_id=c.id "
                                   "WHERE c.id=? AND p.user_id=?", (comic_id, user_id)).fetchone()
                if comic:
                    db.execute("DELETE FROM hidden WHERE user_id=? AND library=? AND series=? AND comic_id='' AND since<?",
                               (user_id, comic["library"], series_key(comic["series"]), comic["updated"]))
                db.execute("DELETE FROM finishes WHERE user_id=? AND comic_id=?", (user_id, comic_id))
                db.execute("DELETE FROM progress WHERE user_id=? AND comic_id=?", (user_id, comic_id))
                db.execute("INSERT OR REPLACE INTO unread VALUES (?,?,?)", (user_id, comic_id, now))

    def undo_finish(self, user_id, comic_id, page, panel, age=0, share=None, upto=None):
        """Takes back that a comic was just finished, and keeps the place. That it was finished earlier stays.

        `age` is how many seconds ago that was decided, see `save_place`."""
        now = time.time() - age
        with self.db() as db:
            db.execute("DELETE FROM finishes WHERE user_id=? AND comic_id=? AND finished=(SELECT finished FROM progress "
                       "WHERE user_id=? AND comic_id=? AND updated-30<?)", (user_id, comic_id, user_id, comic_id, now))
            db.execute(f"INSERT INTO progress (user_id, comic_id, page, panel, share, upto, updated, started) SELECT ?,?,?,?,?,?,?,? {NOT_UNREAD_SINCE} ON CONFLICT(user_id, comic_id) "
                       "DO UPDATE SET page=excluded.page, panel=excluded.panel, share=excluded.share, upto=excluded.upto, updated=excluded.updated, finished=NULL WHERE updated-30<excluded.updated",
                       (user_id, comic_id, page, panel, share, upto, now, now, user_id, comic_id, now))

    def add_reading(self, user_id, comic_id, seconds, pages, day=None, once=None):
        """`once` is the number of this time. It is the same when it is sent again because the answer was lost."""
        with self.db() as db:
            if once:
                if not db.execute("INSERT OR IGNORE INTO counted VALUES (?,?,?)", (user_id, once, time.time())).rowcount:
                    return
                db.execute("DELETE FROM counted WHERE user_id=? AND at<?", (user_id, time.time() - 400 * 86400))      # no older day is taken
                db.execute("DELETE FROM counted WHERE user_id=? AND at<(SELECT at FROM counted WHERE user_id=? ORDER BY at DESC LIMIT 1 OFFSET ?)", (user_id, user_id, MOST_COUNTED))
            db.execute("INSERT INTO reading VALUES (?,?,?,?,?) ON CONFLICT(user_id, comic_id, day) DO UPDATE SET "
                       "seconds=seconds+excluded.seconds, pages=pages+excluded.pages",
                       (user_id, comic_id, day or time.strftime("%Y-%m-%d"), seconds, pages))

    # --- bookmarks ---

    def bookmark(self, user_id, comic_id, page, panel, note):
        """Mark this spot, or change the note of its mark. False when there are too many."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM bookmarks WHERE user_id=? AND comic_id=? AND page=? AND panel=?", (user_id, comic_id, page, panel)).fetchone():
                every, here = db.execute("SELECT count(*), coalesce(sum(comic_id=?), 0) FROM bookmarks WHERE user_id=?", (comic_id, user_id)).fetchone()
                if here >= MOST_BOOKMARKS or every >= MOST_BOOKMARKS_IN_ALL:
                    return False
            db.execute("INSERT INTO bookmarks VALUES (?,?,?,?,?,?) ON CONFLICT(user_id, comic_id, page, panel) DO UPDATE SET note=excluded.note",
                       (user_id, comic_id, page, panel, note, time.time()))
            return True

    def unmark(self, user_id, comic_id, page, panel):
        with self.db() as db:
            db.execute("DELETE FROM bookmarks WHERE user_id=? AND comic_id=? AND page=? AND panel=?", (user_id, comic_id, page, panel))

    def bookmarks(self, user_id, comic_id=None):
        """This user's bookmarks of one comic in its order, or of all, the newest first."""
        with self.db() as db:
            if comic_id:
                return [dict(r) for r in db.execute("SELECT page, panel, note, created FROM bookmarks WHERE user_id=? AND comic_id=? ORDER BY page, panel", (user_id, comic_id))]
            return [dict(r) for r in db.execute("SELECT comic_id, page, panel, note, created FROM bookmarks WHERE user_id=? ORDER BY created DESC", (user_id,))]

    # --- highlights ---

    def highlight(self, user_id, comic_id, key, chapter, panel, start, end, text, color, note):
        """Keep this one, or change its color and note. Returns False when there are too many, or it is in another book."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            before = db.execute("SELECT comic_id FROM highlights WHERE user_id=? AND id=?", (user_id, key)).fetchone()
            if before:
                db.execute("UPDATE highlights SET color=?, note=? WHERE user_id=? AND id=? AND comic_id=?", (color, note, user_id, key, comic_id))
                return before[0] == comic_id
            every, here = db.execute("SELECT count(*), coalesce(sum(comic_id=?), 0) FROM highlights WHERE user_id=?", (comic_id, user_id)).fetchone()
            if here >= MOST_HIGHLIGHTS or every >= MOST_HIGHLIGHTS_IN_ALL:
                return False
            db.execute("INSERT INTO highlights VALUES (?,?,?,?,?,?,?,?,?,?,?)", (user_id, key, comic_id, chapter, panel, start, end, text, color, note, time.time()))
            return True

    def remove_highlight(self, user_id, comic_id, key):
        with self.db() as db:
            db.execute("DELETE FROM highlights WHERE user_id=? AND id=? AND comic_id=?", (user_id, key, comic_id))

    def highlights(self, user_id, comic_id=None):
        """This user's highlights of one book in its order, or of all, the newest first."""
        with self.db() as db:
            if comic_id:
                return [dict(r) for r in db.execute(f"SELECT {HIGHLIGHT} FROM highlights WHERE user_id=? AND comic_id=? ORDER BY chapter, start, id", (user_id, comic_id))]
            return [dict(r) for r in db.execute(f"SELECT comic_id, {HIGHLIGHT} FROM highlights WHERE user_id=? ORDER BY created DESC", (user_id,))]

    # --- contents of books ---

    def made_contents(self, comic):
        """The contents that were made for this title, while its file is the same."""
        with self.db() as db:
            found = db.execute("SELECT entries FROM made_contents WHERE comic_id=? AND fingerprint=?", (comic["id"], comic["fingerprint"])).fetchone()
        return json.loads(found[0]) if found else None

    def keep_contents(self, comic, entries, again=True):
        with self.db() as db:
            db.execute("DELETE FROM made_contents WHERE comic_id=? AND fingerprint<>?", (comic["id"], comic["fingerprint"]))
            db.execute(f"INSERT OR {'REPLACE' if again else 'IGNORE'} INTO made_contents VALUES (?,?,?)", (comic["id"], comic["fingerprint"], json.dumps(entries)))

    def books_to_look_at(self, library):
        """The books whose contents nobody looked at."""
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT c.id, c.path, c.fingerprint, l.folder FROM comics c JOIN libraries l ON l.id=c.library WHERE c.library=? AND c.kind='book' "
                                                "AND c.missing=0 AND NOT EXISTS (SELECT 1 FROM made_contents m WHERE m.comic_id=c.id AND m.fingerprint=c.fingerprint) ORDER BY c.path", (library,))]

    # --- saved filters ---
    # What they show is up to the browser, which has the lists

    def filters(self, user_id):
        with self.db() as db:
            rows = db.execute("SELECT * FROM saved_filters WHERE user_id=?", (user_id,)).fetchall()
        return sorted(({"id": r["id"], "name": r["name"], "library": r["library"], "home": bool(r["home"]), "view": json.loads(r["view"])} for r in rows), key=lambda f: f["name"].casefold())

    def save_filter(self, user_id, key=None, name=None, library=None, home=None, view=None):
        """A new one, or a change to the one with this key. Returns its key, or None if there is no such one. ValueError says why it cannot be."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            now = db.execute("SELECT * FROM saved_filters WHERE id=? AND user_id=?", (key, user_id)).fetchone() if key else None
            if key and not now:
                return None
            if not key and db.execute("SELECT count(*) FROM saved_filters WHERE user_id=?", (user_id,)).fetchone()[0] >= MOST_FILTERS:
                raise ValueError(f"You have {MOST_FILTERS} collections that fill themselves. Delete one first")
            library = now["library"] if now else library
            if name is not None and not (now and name == now["name"]) and self._name_used(db, user_id, name, library, key):
                raise ValueError("There is already a collection with that name")
            if now:
                db.execute("UPDATE saved_filters SET name=coalesce(?,name), home=coalesce(?,home), view=coalesce(?,view) WHERE id=?",
                           (name, home, view and json.dumps(view), key))
                return key
            key = uuid.uuid4().hex
            db.execute("INSERT INTO saved_filters VALUES (?,?,?,?,?,?,?)", (key, user_id, library, name, home, json.dumps(view), time.time()))
            return key

    def delete_filter(self, user_id, key):
        with self.db() as db:
            return db.execute("DELETE FROM saved_filters WHERE id=? AND user_id=?", (key, user_id)).rowcount == 1

    # --- settings that go with the account ---

    def own_settings(self, user_id):
        with self.db() as db:
            row = db.execute("SELECT settings FROM own_settings WHERE user_id=?", (user_id,)).fetchone()
        return json.loads(row["settings"]) if row else None

    def save_settings(self, user_id, change):
        """Only what is in `change` changes, so that two devices do not undo each other. Returns all of them."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT settings FROM own_settings WHERE user_id=?", (user_id,)).fetchone()
            now = json.loads(row["settings"]) if row else {}
            now = {**now, **change, **({"book": {**now.get("book", {}), **change["book"]}} if "book" in change else {})}
            db.execute("INSERT OR REPLACE INTO own_settings (user_id, settings) VALUES (?,?)", (user_id, json.dumps(now)))
        return now

    def looks(self, user_id):
        with self.db() as db:
            rows = db.execute("SELECT * FROM looks WHERE user_id=?", (user_id,)).fetchall()
        return sorted(({"id": r["id"], "name": r["name"], **json.loads(r["colors"])} for r in rows), key=lambda one: one["name"].casefold())

    def save_look(self, user_id, name, colors, key=None):
        """A new one, or a change to the one with this key. Returns its key, or None if there is no such one. ValueError says why it cannot be."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if key and not db.execute("SELECT 1 FROM looks WHERE id=? AND user_id=?", (key, user_id)).fetchone():
                return None
            if not key and db.execute("SELECT count(*) FROM looks WHERE user_id=?", (user_id,)).fetchone()[0] >= MOST_LOOKS:
                raise ValueError(f"You have {MOST_LOOKS} looks of your own. Delete one first")
            if self._taken(db, "looks", name, key, " WHERE user_id=?", (user_id,)):
                raise ValueError("You already have a look with that name")
            key = key or uuid.uuid4().hex
            db.execute("INSERT INTO looks VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, colors=excluded.colors", (key, user_id, name, json.dumps(colors)))
            return key

    def delete_look(self, user_id, key):
        with self.db() as db:
            return db.execute("DELETE FROM looks WHERE id=? AND user_id=?", (key, user_id)).rowcount == 1

    def set_view(self, user_id, comic, view):
        """How the series of this comic opens for this user, or only this one if it has none. None is as everything else."""
        series = series_key(comic["series"])
        where = (user_id, comic["library"], series, "") if series else (user_id, "", "", comic["id"])
        with self.db() as db:
            if view:
                db.execute("INSERT OR REPLACE INTO views VALUES (?,?,?,?,?)", (*where, view))
            else:
                db.execute("DELETE FROM views WHERE user_id=? AND library=? AND series=? AND comic_id=?", where)

    # --- one's own columns of Calibre ---

    def columns(self):
        """Those that comics have, by library. `yes` is on how many it is ticked, where it is a yes or no."""
        found = {}
        with self.db() as db:
            for r in db.execute("SELECT c.library, j.key AS name, count(*) AS n, total(j.type IN ('true','false')) AS either, total(j.type='true') AS yes "
                                "FROM comics c, json_each(c.own) j WHERE c.own<>'' AND c.missing=0 GROUP BY c.library, j.key"):
                found.setdefault(r["library"], []).append({"name": r["name"], "comics": r["n"], "yes": int(r["yes"]) if r["either"] else None})
        for key, some in found.items():
            opened, ignored = self.get(f"columns:{key}", []), self.get(f"ignored:{key}", [])
            found[key] = [{**c, "seen": "nobody" if c["name"] in ignored else "everyone" if c["name"] in opened else "admins"} for c in sorted(some, key=lambda c: c["name"].casefold())]
        return found

    def show_column(self, library, name, seen):
        """Who sees it: "admins", "everyone" or "nobody"."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")       # or two choices at once could leave it in both lists
            for key, on in ((f"columns:{library}", seen == "everyone"), (f"ignored:{library}", seen == "nobody")):
                row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
                now = [n for n in (json.loads(row[0]) if row else []) if n != name]
                db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps([*now, name] if on else now)))

    def finish_marked(self, user_id, library, name):
        """The titles that are ticked in this column count as finished, where nothing is known of reading them. Returns how many.

        Not in the figures or the history, as nobody knows when they were read. So 0 stands for that time, but `progress` has none that is finished without one."""
        now = time.time()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            marked = db.execute(
                "INSERT INTO progress (user_id, comic_id, page, updated, started, finished) SELECT ?, c.id, 0, 0, ?, ? FROM comics c, json_each(c.own) j "
                "WHERE c.library=? AND c.missing=0 AND c.own<>'' AND j.key=? AND j.type='true' "
                "AND NOT EXISTS (SELECT 1 FROM progress p WHERE p.user_id=? AND p.comic_id=c.id) "
                "AND NOT EXISTS (SELECT 1 FROM finishes f WHERE f.user_id=? AND f.comic_id=c.id) "
                "AND NOT EXISTS (SELECT 1 FROM unread u WHERE u.user_id=? AND u.comic_id=c.id)",
                (user_id, now, now, library, name, user_id, user_id, user_id)).rowcount
            # It stays known when one of them is read again
            db.execute("INSERT OR IGNORE INTO finishes SELECT user_id, comic_id, 0 FROM progress WHERE user_id=? AND updated=0 AND finished IS NOT NULL", (user_id,))
            return marked

    # --- collections ---

    def collections(self, user, others=False):
        """This user's own. With `others` also those that others share, as far as this user may see what is in them, and never that there is more.

        `owner` is the name of the one whose it is, or None for one's own. `gaps` are only told to the owner: `at` is how many titles come before it.
        `library` is None as long as none is decided. Titles that are in another one now are left out, and so are one's own of libraries one does not have."""
        allowed, values = rule(user)
        with self.db() as db:
            found = {r["id"]: {"id": r["id"], "name": r["name"], "comics": [], "shared": bool(r["shared"]), "owner": None, "library": r["library"], "gaps": []}
                     for r in db.execute("SELECT * FROM collections WHERE user_id=?", (user["id"],)) if r["library"] is None or self._has_library(db, user, r["library"])}
            mine = set(found)
            if others:
                found |= {r["id"]: {"id": r["id"], "name": r["name"], "comics": [], "shared": True, "owner": r["owner"], "library": r["library"], "gaps": []}
                          for r in db.execute("SELECT l.*, u.name AS owner FROM collections l JOIN users u ON u.id=l.user_id "
                                              "WHERE l.shared=1 AND l.user_id<>? AND (u.id=? OR u.admin=1 OR u.share=1)", (user["id"], ADMIN))}
            gaps = {}
            for r in db.execute("SELECT g.* FROM collection_gaps g JOIN collections l ON l.id=g.collection_id WHERE l.user_id=? ORDER BY g.position, g.id", (user["id"],)):
                gaps.setdefault(r["collection_id"], []).append(r)
            for r in db.execute("SELECT l.collection_id, l.comic_id, l.position FROM collection_comics l "
                                f"JOIN comics c ON c.id=l.comic_id JOIN collections o ON o.id=l.collection_id AND o.library=c.library WHERE (o.shared=1 OR o.user_id=?) AND {allowed} ORDER BY l.position", (user["id"], *values)):
                if one := found.get(r[0]):
                    self._gaps(one, gaps.get(r[0]), r[2])
                    one["comics"].append(r[1])
            for key in mine:
                self._gaps(found[key], gaps.get(key))
        return sorted((c for key, c in found.items() if key in mine or c["comics"]), key=lambda c: (c["owner"] is not None, c["name"].casefold()))

    @staticmethod
    def _gaps(one, waiting, before=None):
        """Moves the gaps that come before this position to the collection."""
        while waiting and (before is None or waiting[0]["position"] < before):
            gap = waiting.pop(0)
            one["gaps"].append({**{k: gap[k] for k in ("id", "series", "number", "volume", "year")}, "at": len(one["comics"])})

    def import_collection(self, user, name, entries, library=None):
        """Makes a collection of `entries`: a title each, or what a title that is not here is called. Returns its key, None if the name is taken, or False if the user cannot see a title, or it is of another library. Without one the first title decides."""
        allowed, values = rule(user)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            first = next((e["comic"] for e in entries if e["comic"]), None)
            if first and library is None:
                library = (db.execute("SELECT library FROM comics WHERE id=?", (first,)).fetchone() or [None])[0]
            if self._name_used(db, user["id"], name, library):
                return None
            self._room(db, user["id"], sum(not e["comic"] and bool(e["series"]) for e in entries))
            seen = {r[0] for r in db.execute(f"SELECT c.id FROM comics c WHERE {allowed} AND c.library=?", (*values, library))}
            if not seen.issuperset(e["comic"] for e in entries if e["comic"]):
                return False
            key = uuid.uuid4().hex
            db.execute("INSERT INTO collections (id, user_id, name, created, library) VALUES (?,?,?,?,?)", (key, user["id"], name, time.time(), library))
            for i, e in enumerate(entries):
                if e["comic"]:
                    db.execute("INSERT OR IGNORE INTO collection_comics VALUES (?,?,?)", (key, e["comic"], i))
                elif e["series"]:
                    db.execute("INSERT INTO collection_gaps (collection_id, position, series, number, volume, year) VALUES (?,?,?,?,?,?)", (key, i, e["series"], e["number"], e["volume"], e["year"]))
            return key

    @staticmethod
    def _room(db, user_id, gaps=0):
        """ValueError if this user has too many collections for another one, or too much that is missing in them."""
        if db.execute("SELECT count(*) FROM collections WHERE user_id=?", (user_id,)).fetchone()[0] >= MOST_COLLECTIONS:
            raise ValueError("You have 500 collections. Delete one first")
        if gaps and gaps + db.execute("SELECT count(*) FROM collection_gaps g JOIN collections l ON l.id=g.collection_id WHERE l.user_id=?", (user_id,)).fetchone()[0] > MOST_GAPS:
            raise ValueError("Your reading lists have too many titles that are not here. Delete one first")

    def share_collection(self, key, shared):
        with self.db() as db:
            db.execute("UPDATE collections SET shared=? WHERE id=?", (shared, key))

    def remove_gap(self, key, gap):
        with self.db() as db:
            db.execute("DELETE FROM collection_gaps WHERE collection_id=? AND id=?", (key, gap))

    def name_collection(self, user_id, name, key=None, library=None):
        """Make a collection in this library, or rename the one with this key. Returns its key, or None if the name is taken."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if key:
                now, library = db.execute("SELECT name, library FROM collections WHERE id=?", (key,)).fetchone()
                if name == now:     # also if another one has it, from before names had to differ
                    return key
            if self._name_used(db, user_id, name, library, key):
                return None
            if key:
                db.execute("UPDATE collections SET name=? WHERE id=?", (name, key))
                return key
            self._room(db, user_id)
            key = uuid.uuid4().hex
            db.execute("INSERT INTO collections (id, user_id, name, created, library) VALUES (?,?,?,?,?)", (key, user_id, name, time.time(), library))
            return key

    @classmethod
    def _name_used(cls, db, user_id, name, library, key=None):
        """Whether another collection of this user in this library has the name, made by hand or filled by rules. Where no library is decided, one of any that the user has."""
        user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        had = "library IN (SELECT id FROM libraries WHERE removed=0 AND (:every OR id IN (SELECT library_id FROM user_libraries WHERE user_id=:user)))"
        here = "(SELECT id, name FROM collections WHERE user_id=:user AND (library IS NULL OR :library IS NULL OR library=:library) AND (library IS NULL OR " + had + ") " \
               "UNION ALL SELECT id, name FROM saved_filters WHERE user_id=:user AND (:library IS NULL OR library=:library) AND " + had + ")"
        return cls._taken(db, here, name, key, values={"user": user_id, "library": library, "every": bool(runs(user) or user["all_libraries"])})

    @staticmethod
    def _taken(db, table, name, key, where="", values=()):
        # SQLite only compares ASCII letters without regard to case
        same = {r["id"]: r["name"].casefold() for r in db.execute(f"SELECT id, name FROM {table}{where}", values) if alike(r["name"]) == alike(name)}
        if key not in same:
            return bool(same)
        # Two from before may be alike already, which must not stop other changes to them. But they never get one name
        return any(other == name.casefold() for k, other in same.items() if k != key)

    def has_collection(self, user, key):
        """Whether it is this user's own, and of a library they have."""
        with self.db() as db:
            one = db.execute("SELECT library FROM collections WHERE id=? AND user_id=?", (key, user["id"])).fetchone()
            return bool(one) and (one["library"] is None or self._has_library(db, user, one["library"]))

    @staticmethod
    def _has_library(db, user, key):
        every = runs(user) or user["all_libraries"]
        return bool(db.execute("SELECT 1 FROM libraries l WHERE id=? AND removed=0 AND (? OR EXISTS (SELECT 1 FROM user_libraries WHERE user_id=? AND library_id=l.id))", (key, bool(every), user["id"])).fetchone())

    def delete_collection(self, key):
        with self.db() as db:
            for table in ("collection_comics", "collection_gaps"):
                db.execute(f"DELETE FROM {table} WHERE collection_id=?", (key,))
            db.execute("DELETE FROM collections WHERE id=?", (key,))

    def collect(self, key, comic_id, wanted):
        """ValueError if this title is of another library. The first one decides which it is."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if wanted:
                db.execute("UPDATE collections SET library=(SELECT library FROM comics WHERE id=?) WHERE id=? AND library IS NULL", (comic_id, key))
                if not db.execute("SELECT 1 FROM collections o JOIN comics c ON c.library=o.library WHERE o.id=? AND c.id=?", (key, comic_id)).fetchone():
                    raise ValueError("This collection is for titles of another library")
                db.execute("INSERT OR IGNORE INTO collection_comics SELECT ?, ?, coalesce(max(position), 0)+1 FROM "
                           "(SELECT position FROM collection_comics WHERE collection_id=? UNION ALL SELECT position FROM collection_gaps WHERE collection_id=?)", (key, comic_id, key, key))
            else:
                db.execute("DELETE FROM collection_comics WHERE collection_id=? AND comic_id=?", (key, comic_id))

    def order_collection(self, key, comic_ids, user=None, missing=True):
        """Comics that are not in the given order, such as one added from another screen, go last. A gap stays after the comic before it, and so does a comic that this user does not see.

        Without `missing`, those whose files are gone count as not seen."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            now = [tuple(r) for r in db.execute("SELECT position, comic_id, NULL FROM collection_comics WHERE collection_id=? "
                                                "UNION ALL SELECT position, NULL, id FROM collection_gaps WHERE collection_id=? ORDER BY 1, 3", (key, key))]
            allowed, values = rule(user) if user else ("1", ())
            here = [r[0] for r in db.execute(f"SELECT l.comic_id FROM collection_comics l JOIN comics c ON c.id=l.comic_id WHERE l.collection_id=? AND c.library=(SELECT library FROM collections WHERE id=l.collection_id) AND {allowed}{'' if missing else ' AND c.missing=0'} ORDER BY l.position", (key, *values))]
            there = set(here)
            wanted = dict.fromkeys([*(c for c in comic_ids if c in there), *here])
            after, last = {None: [], **{c: [] for c in wanted}}, None
            for _, comic, gap in now:
                if comic in wanted:
                    last = comic
                else:
                    after[last].append((comic, gap))
            every = [*after[None], *(each for c in wanted for each in [(c, None), *after[c]])]
            db.executemany("UPDATE collection_comics SET position=? WHERE collection_id=? AND comic_id=?", [(i, key, c) for i, (c, _) in enumerate(every) if c])
            db.executemany("UPDATE collection_gaps SET position=? WHERE id=?", [(i, gap) for i, (_, gap) in enumerate(every) if gap])

    # --- users ---

    def first_password(self, password=None):
        """Gives the admin this password if there is none yet. Without one it makes one up, to be replaced, and returns it."""
        made = None if password else made_up()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT password FROM users WHERE id=?", (ADMIN,)).fetchone()[0]:
                self._set_password(db, ADMIN, password or made, change=bool(made))
                return made

    @staticmethod
    def _end(db, user_id, but=""):
        """Signs a user out everywhere. Where the token is not `but`, the device hears that it was, and keeps no comics."""
        db.execute("INSERT OR IGNORE INTO ended SELECT token, expires FROM sessions WHERE user_id=? AND token<>?", (user_id, but))
        db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))

    @classmethod
    def _set_password(cls, db, user_id, password, but="", change=False):
        db.execute("UPDATE users SET password=?, must_change=? WHERE id=?", (hashed(password), change or password == STANDARD, user_id))
        db.execute("DELETE FROM keys WHERE user_id=?", (user_id,))
        cls._end(db, user_id, but)

    def set_password(self, user_id, password, before=None, but="", change=False):
        """With `change` they have to choose another. Also ends every session of this user. Returns it as it is stored.

        With `before`, the one they had as it was stored, it is None if that was changed meanwhile."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            now = db.execute("SELECT password FROM users WHERE id=?", (user_id,)).fetchone()
            if not now or (before is not None and now[0] != before):
                return None
            self._set_password(db, user_id, password, but, change)
            return db.execute("SELECT password FROM users WHERE id=?", (user_id,)).fetchone()[0]

    def user(self, user_id):
        with self.db() as db:
            return db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()

    def user_named(self, name):
        with self.db() as db:
            found = [r for r in db.execute("SELECT * FROM users") if alike(r["name"]) == alike(name)]
            # Two from before may have names that look the same. Each signs in with their own
            return next((r for r in found if r["name"].casefold() == name.strip().casefold()), found[0] if found else None)

    def users(self):
        """Everyone with their access, without the passwords."""
        with self.db() as db:
            found = [dict(r) for r in db.execute("SELECT * FROM users")]
            for u in found:
                del u["password"]
                allowed, values = rule(u)
                u["comics"] = db.execute(f"SELECT count(*) FROM comics c WHERE {allowed}", values).fetchone()[0]
                allowed, values = rule({**u, "unrated": 1})
                u["without_rating"] = db.execute(f"SELECT count(*) FROM comics c WHERE {allowed}", values).fetchone()[0] - u["comics"]     # hidden for that
                for name, table, column in (("tags", "user_tags", "tag_id"), ("libraries", "user_libraries", "library_id")):
                    u[name] = [r[0] for r in db.execute(f"SELECT {column} FROM {table} WHERE user_id=? ORDER BY 1", (u["id"],))]
        return sorted(found, key=lambda u: (u["id"] != ADMIN, u["name"].casefold()))

    def save_user(self, key=None, *, name=None, password=None, tags=None, libraries=None, change=False, **flags):
        """Make a user, or change the one with this key. Returns the key, or None if the name is taken. With `change` they have to choose another password."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if name is not None and self._taken(db, "users", name, key):
                return None
            if not key:
                key = uuid.uuid4().hex
                db.execute("INSERT INTO users (id, name) VALUES (?,?)", (key, name))
            if name is not None:
                before = db.execute("SELECT name FROM users WHERE id=?", (key,)).fetchone()
                db.execute("UPDATE users SET name=? WHERE id=?", (name, key))
                if before and (old := before[0].strip().casefold()) != (new := name.strip().casefold()):
                    db.execute("DELETE FROM places WHERE name=?", (new,))
                    db.execute("UPDATE places SET name=? WHERE name=?", (new, old))
            for flag in ("admin", "disabled", "fix", "edit", "upload", "download", "share", "watch", "all_libraries", "tag_access", "unrated"):
                if flags.get(flag) is not None:
                    db.execute(f"UPDATE users SET {flag}=? WHERE id=?", (flags[flag], key))
            if (limit := flags.get("age_limit")) is not None:
                db.execute("UPDATE users SET age_limit=? WHERE id=?", (None if limit == "none" else limit, key))
            if flags.get("disabled"):
                self._end(db, key)
            for chosen, table, every in ((tags, "user_tags", "tags"), (libraries, "user_libraries", "libraries")):
                if chosen is not None:
                    db.execute(f"DELETE FROM {table} WHERE user_id=?", (key,))
                    db.executemany(f"INSERT OR IGNORE INTO {table} SELECT ?, id FROM {every} WHERE id=?", [(key, c) for c in chosen])
            if password is not None:
                self._set_password(db, key, password, change=change)
            if flags.get("admin") is False:
                db.execute("DELETE FROM keys WHERE user_id=? AND admin=1", (key,))
            return key

    def save_preferences(self, key, whole_page=None, near_end=None):
        with self.db() as db:
            db.execute("UPDATE users SET whole_page=coalesce(?,whole_page), near_end=coalesce(?,near_end) WHERE id=?", (whole_page, near_end, key))

    def sessions(self, user_id):
        """Where a user is signed in, the last used first."""
        with self.db() as db:
            return db.execute("SELECT * FROM sessions WHERE user_id=? AND expires>? ORDER BY used DESC", (user_id, time.time())).fetchall()

    def end_sessions(self, user_id, but, session_id=None):
        """Signs a user out on one device, or on all, but not where the token is `but`."""
        which, values = "user_id=? AND token<>? AND coalesce(?,id)=id", (user_id, but, session_id)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(f"INSERT OR IGNORE INTO ended SELECT token, expires FROM sessions WHERE {which}", values)
            db.execute(f"DELETE FROM sessions WHERE {which}", values)

    # --- KOReader ---

    def keep_synced(self, user_id, document, progress, percentage, device, device_id, most):
        """What KOReader sent last for a file. Of at most so many files."""
        now = time.time()
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO synced VALUES (?,?,?,?,?,?,?)", (user_id, document, progress, percentage, device, device_id, now))
            db.execute("DELETE FROM synced WHERE user_id=? AND rowid NOT IN (SELECT rowid FROM synced WHERE user_id=? ORDER BY at DESC, rowid DESC LIMIT ?)", (user_id, user_id, most))
        return now

    def synced(self, user_id, document):
        with self.db() as db:
            found = db.execute("SELECT document, progress, percentage, device, device_id, at FROM synced WHERE user_id=? AND document=?", (user_id, document)).fetchone()
        return found and dict(found)

    # --- keys for other apps ---

    def uncounted(self):
        """The comics whose pages nobody counted."""
        with self.db() as db:
            return [dict(r) for r in db.execute(
                "SELECT c.path, c.size, c.mtime, c.fingerprint, l.folder FROM comics c JOIN libraries l ON l.id=c.library LEFT JOIN files f ON f.fingerprint=c.fingerprint "
                "WHERE c.kind='comic' AND c.state<>'done' AND c.missing=0 AND l.removed=0 AND f.pages IS NULL ORDER BY c.added DESC")]

    def know_file(self, fingerprint, sum=None, pages=None):
        """Keep what KOReader calls this file, or how many pages it has."""
        with self.db() as db:
            db.execute("INSERT INTO files VALUES (?,?,?) ON CONFLICT(fingerprint) DO UPDATE SET sum=coalesce(excluded.sum,sum), pages=coalesce(excluded.pages,pages)",
                       (fingerprint, sum, pages))

    def add_key(self, user_id, name, days, password=None, admin=False):
        """The new key, which nobody can read again, and its id. None if there are too many, or `password`, as it was stored, was changed meanwhile."""
        key, now, key_id = keys.made(), time.time(), uuid.uuid4().hex
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM keys WHERE user_id=?", (user_id,)).fetchone()[0] >= keys.MOST:
                return None
            if not db.execute("INSERT INTO keys SELECT ?,id,?,?,?,?,?,?,NULL,? FROM users WHERE id=? AND password=coalesce(?,password)",
                              (key_id, name, *keys.sums(key), now, days and now + days * 86400, admin, user_id, password)).rowcount:
                return None
        return {"id": key_id, "key": key}

    def keys(self, user_id):
        with self.db() as db:
            return [{**r, "admin": bool(r["admin"])} for r in db.execute("SELECT id, name, created, expires, used, admin FROM keys WHERE user_id=? ORDER BY created DESC", (user_id,))]

    def end_key(self, user_id, key_id):
        """Returns its name, or None if this user has no such key."""
        with self.db() as db:
            row = db.execute("SELECT name FROM keys WHERE user_id=? AND id=?", (user_id, key_id)).fetchone()
            db.execute("DELETE FROM keys WHERE user_id=? AND id=?", (user_id, key_id))
        return row and row["name"]

    def sync_marks(self, key_id, since):
        """What an app knew at that time, or None when that is too long ago."""
        with self.db() as db:
            row = db.execute("SELECT marks FROM sync_marks WHERE id=? AND key_id=?", (since, key_id)).fetchone()
        return row and json.loads(zlib.decompress(row[0]))

    def keep_marks(self, key_id, marks, since=None):
        """Returns the name to ask for them with. The last few stay, and `since`, as an answer can be lost on its way."""
        name, data = secrets.token_hex(12), zlib.compress(json.dumps(marks, separators=(",", ":")).encode(), 1)
        with self.db() as db:
            db.execute("INSERT INTO sync_marks SELECT ?, id, ?, ? FROM keys WHERE id=?", (name, time.time(), data, key_id))
            db.execute("DELETE FROM sync_marks WHERE key_id=? AND id NOT IN (SELECT id FROM sync_marks WHERE key_id=? ORDER BY id=? DESC, at DESC, rowid DESC LIMIT 3)", (key_id, key_id, since))
            db.execute("DELETE FROM sync_marks WHERE key_id NOT IN (SELECT id FROM keys)")
        return name

    def key_user(self, sent, sync=False):
        """The user whose key this is, or None. `sync` is for what KOReader sends. An admin key only opens for an admin, and never the sync."""
        now = time.time()
        which, values = ("k.admin=0 AND (k.sync=? OR k.sync_plain=?)", [keys.syncs(sent)] * 2) if sync else ("k.opens=?", [keys.opens(sent)])
        with self.db() as db:
            found = db.execute(f"SELECT u.*, k.id AS key_id, k.used, k.admin AS key_admin FROM keys k JOIN users u ON u.id=k.user_id WHERE {which} "
                               "AND (k.expires IS NULL OR k.expires>?) AND u.disabled=0 AND u.must_change=0 AND (k.admin=0 OR u.admin=1 OR u.id=?)", (*values, now, ADMIN)).fetchone()
            if found and not now - USED_SECONDS < (found["used"] or 0) <= now:
                db.execute("UPDATE keys SET used=? WHERE id=?", (now, found["key_id"]))
        return found

    def delete_user(self, key):
        with self.db() as db:
            self._end(db, key)
            for table in ("collection_comics", "collection_gaps"):
                db.execute(f"DELETE FROM {table} WHERE collection_id IN (SELECT id FROM collections WHERE user_id=?)", (key,))
            for table in ("collections", "progress", "reading", "finishes", "hidden", "bookmarks", "highlights", "ratings", "unread", "counted", "sessions", "keys", "synced", "saved_filters", "own_settings", "looks", "views", "user_tags", "user_libraries"):
                db.execute(f"DELETE FROM {table} WHERE user_id=?", (key,))
            if gone := db.execute("SELECT name FROM users WHERE id=?", (key,)).fetchone():
                db.execute("DELETE FROM places WHERE name=?", (gone[0].strip().casefold(),))
            db.execute("DELETE FROM users WHERE id=?", (key,))

    # --- tags ---

    def tags(self):
        """Every tag, on how many comics it is, and the names of the users whose access it decides."""
        with self.db() as db:
            found = [{"id": r["id"], "name": r["name"], "comics": r["n"], "users": []} for r in db.execute(
                "SELECT t.*, (SELECT count(*) FROM tagged JOIN comics c ON c.id=comic_id JOIN libraries l ON l.id=c.library "
                "WHERE tag_id=t.id AND l.removed=0 AND c.missing<2) AS n FROM tags t")]
            for t in found:
                t["users"] = [r[0] for r in db.execute("SELECT name FROM users JOIN user_tags ON user_id=id WHERE tag_id=? "
                                                       "AND tag_access<>'all' AND admin=0 ORDER BY name COLLATE NOCASE", (t["id"],))]
        return sorted(found, key=lambda t: t["name"].casefold())

    def save_tag(self, name, key=None):
        """Make a tag, or rename the one with this key. Returns the key, or None if the name is taken."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._taken(db, "tags", name, key):
                return None
            if key:
                db.execute("UPDATE tags SET name=? WHERE id=?", (name, key))
                return key
            key = uuid.uuid4().hex
            db.execute("INSERT INTO tags VALUES (?,?)", (key, name))
            return key

    def delete_tag(self, key):
        with self.db() as db:
            for table in ("tagged", "user_tags"):
                db.execute(f"DELETE FROM {table} WHERE tag_id=?", (key,))
            db.execute("DELETE FROM tags WHERE id=?", (key,))

    def tag(self, key, comic_ids, wanted):
        with self.db() as db:
            if wanted:
                db.executemany("INSERT OR IGNORE INTO tagged SELECT id, ? FROM comics WHERE id=?", [(key, c) for c in comic_ids])
            else:
                db.executemany("DELETE FROM tagged WHERE tag_id=? AND comic_id=?", [(key, c) for c in comic_ids])

    def rate(self, comic_ids, age):
        """The age these comics are for, as the admin says. Without one, as their files say. Returns their titles."""
        with self.db() as db:
            changed = [db.execute("UPDATE comics SET age_set=? WHERE id=? RETURNING title", (age, c)).fetchall() for c in dict.fromkeys(comic_ids)]
        return [r["title"] for rows in changed for r in rows]

    def give_stars(self, user, comic_ids, stars):
        """This user's own rating of these comics, of those they may see. Without `stars`, none."""
        allowed, values = rule(user)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            seen = {r[0] for r in db.execute(f"SELECT c.id FROM comics c WHERE {allowed}", values)}
            chosen, now = [c for c in comic_ids if c in seen], time.time()
            if stars is None:
                db.executemany("DELETE FROM ratings WHERE user_id=? AND comic_id=?", [(user["id"], c) for c in chosen])
            else:
                db.executemany("INSERT OR REPLACE INTO ratings VALUES (?,?,?,?)", [(user["id"], c, stars, now) for c in chosen])

    def genres(self):
        """Every genre and tag of the files in use, which of them are `both`, whatever their capitals, and those that the admin changed."""
        with self.db() as db:
            used = [r[0] for r in db.execute(f"SELECT t.name FROM ({FROM_FILES}) t JOIN comics c ON c.id=t.comic_id "
                                             "JOIN libraries l ON l.id=c.library WHERE l.removed=0 AND c.missing<2 GROUP BY t.name ORDER BY count(*) DESC, t.name")]
            genres, tags = ({folded(r[0]) for r in db.execute(f"SELECT DISTINCT {name} FROM {table}")} for name, table in (("tag", "comic_tags"), ("name", "comic_labels")))
            changed = [dict(r) for r in db.execute("SELECT genre, name FROM genre_rules WHERE genre<>name")]
        spelled = {folded(n): n for n in reversed(used)}.values()       # as in most titles
        return {"genres": sorted(spelled, key=str.casefold), "both": [n for n in used if folded(n) in genres & tags], "changed": sorted(changed, key=lambda g: g["genre"].casefold())}

    def name_genre(self, genre, name):
        """Give a genre, or a tag of the files, another name in all comics, also later ones, or leave it out if there is none.

        False if there is no such genre. ValueError if the name is that of a genre that was changed itself."""
        key, wanted = folded(genre), folded(name)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            spelled = [r[0] for r in db.execute(f"SELECT name FROM ({FROM_FILES}) GROUP BY name ORDER BY count(*) DESC, name")]
            if not any(folded(s) == key for s in spelled):
                return False
            rules = {r["key"]: r["name"] for r in db.execute("SELECT * FROM genre_rules")}
            if name and wanted != key:
                if wanted in rules and folded(rules[wanted]) not in (key, wanted):
                    raise ValueError(name)
                name = next((s for s in spelled if folded(s) == wanted), name)
            if name:
                names.genre_along(db, key, name)
            # What was changed to this genre goes along
            for k in [k for k, now in rules.items() if now and folded(now) == key]:
                db.execute("UPDATE genre_rules SET name=? WHERE key=?", (name, k))
            details.look_again(db)
            db.execute("INSERT INTO genre_rules VALUES (?,?,?) ON CONFLICT (key) DO UPDATE SET name=excluded.name",
                       (key, genre if genre in spelled else next(s for s in spelled if folded(s) == key), name))
            for r in db.execute(f"SELECT DISTINCT comic_id FROM ({FROM_FILES})").fetchall():
                values = details.read(db, r[0])
                for field in ("genres", "labels"):
                    if (new := details.renamed(values[field], {key: name})) != values[field]:
                        details.write(db, r[0], field, new)
            for r in db.execute("SELECT * FROM corrected WHERE field IN ('genres', 'labels')").fetchall():
                db.execute("UPDATE corrected SET found=? WHERE comic_id=? AND field=?",
                           (json.dumps(details.renamed(json.loads(r["found"]), {key: name})), r["comic_id"], r["field"]))
        return True

    def undo_genre(self, genre):
        """The next scan brings back what the files say."""
        with self.db() as db:
            details.look_again(db)
            return db.execute("DELETE FROM genre_rules WHERE key=?", (folded(genre),)).rowcount == 1

    def names(self, kind):
        with self.db() as db:
            return names.listed(db, kind)

    def change_name(self, kind, name, now, library=""):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            details.look_again(db)
            return names.change(db, kind, name, now, library)

    def undo_name(self, kind, name, library=""):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            details.look_again(db)
            return names.undo(db, kind, name, library)

    def clear(self, comic_ids, gone):
        """Take the comics off the lists whose files are missing, if `gone` agrees. What was read stays, as for deleted ones. Returns their titles."""
        with self.db() as db:
            found = [r for r in db.execute("SELECT c.*, l.folder FROM comics c JOIN libraries l ON l.id=c.library WHERE c.missing=1 AND l.removed=0")
                     if r["id"] in comic_ids and gone(r)]
            return [r["title"] for r in found if db.execute("UPDATE comics SET missing=2 WHERE id=? AND missing=1", (r["id"],)).rowcount]

    # --- libraries ---

    def libraries(self, user=None, removed=False):
        """Those of one user, or all of them."""
        with self.db() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT l.*, (SELECT count(*) FROM comics WHERE library=l.id AND missing=0 AND kind='comic') AS comics, "
                "(SELECT count(*) FROM comics WHERE library=l.id AND missing=0 AND kind='book') AS books, "
                "(SELECT count(*) FROM comics WHERE library=l.id AND missing=1) AS missing FROM libraries l")]
            mine = {r[0] for r in db.execute("SELECT library_id FROM user_libraries WHERE user_id=?", (user["id"],))} if user else ()
        every = not user or runs(user) or user["all_libraries"]
        return sorted((r for r in rows if (removed or not r["removed"]) and (every or r["id"] in mine)),
                      key=lambda r: r["name"].casefold())

    def named_libraries(self, user, also=()):
        """Those whose names this user may know: a name can tell what is hidden. `also` has the keys of more."""
        mine = self.libraries(user)
        if runs(user) or not user["all_libraries"] or user["tag_access"] == "all" and user["age_limit"] is None:
            return mine
        allowed, values = rule(user)
        with self.db() as db:
            shown = {r[0] for r in db.execute(f"SELECT DISTINCT c.library FROM comics c WHERE {allowed}", values)}
        return [one for one in mine if one["id"] in shown.union(also)]

    def name_library(self, name, key=None, folder=None):
        """Rename a library, or add the one in `folder`. One that was removed comes back with all it had, but who may see it is to be chosen anew."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not key:
                row = db.execute("SELECT id FROM libraries WHERE folder=?", (folder,)).fetchone()
                key = row["id"] if row else None
            if self._taken(db, "libraries", name, key, " WHERE removed=0"):
                return None
            if not key:
                key = uuid.uuid4().hex
                db.execute("INSERT INTO libraries (id, name, folder) VALUES (?,?,?)", (key, name, folder))
            db.execute("DELETE FROM user_libraries WHERE library_id=(SELECT id FROM libraries WHERE id=? AND removed=1)", (key,))
            db.execute("UPDATE libraries SET name=?, removed=0 WHERE id=?", (name, key))
            return key

    def own_cover(self, comic):
        """The file of a comic's own cover picture, or None."""
        return self.covers / f"{comic['id']}-{comic['own_cover']}.jpg" if comic["own_cover"] else None

    def set_own_cover(self, comic_id, data=None, source=None):
        """Keep this picture as the cover, or go back to the others without one."""
        with COVERING:      # else one request could remove the picture that another just saved
            self._set_own_cover(comic_id, data)
            with self.db() as db:
                if source:
                    _remember(db, comic_id, source)
                elif data is None:
                    _forget(db, comic_id)

    def _set_own_cover(self, comic_id, data):
        mark = hashlib.sha256(data).hexdigest()[:16] if data else ""
        if data:
            self.covers.mkdir(parents=True, exist_ok=True)
            temporary = self.covers / f"{uuid.uuid4().hex}.tmp"
            try:
                temporary.write_bytes(data)
                os.replace(temporary, self.covers / f"{comic_id}-{mark}.jpg")
            finally:
                temporary.unlink(missing_ok=True)
        with self.db() as db:
            db.execute("UPDATE comics SET own_cover=? WHERE id=?", (mark, comic_id))
        for old in self.covers.glob(f"{comic_id}-*.jpg"):
            if old.name != f"{comic_id}-{mark}.jpg":
                old.unlink(missing_ok=True)

    def left_out(self, key=None):
        """The EPUBs that are in no list of a library, or of all, by path. Not those that someone forgot, until the file is another."""
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT o.* FROM left_out o JOIN libraries l ON l.id=o.library "
                                                f"WHERE l.removed=0 AND (o.library=? OR ? IS NULL) AND NOT {FORGOTTEN} "
                                                "ORDER BY o.path COLLATE NOCASE", (key, key))]

    def count_left_out(self):
        """How many EPUBs are in no list, by library, without those that someone forgot."""
        with self.db() as db:
            return dict(db.execute(f"SELECT o.library, count(*) FROM left_out o WHERE NOT {FORGOTTEN} GROUP BY o.library").fetchall())

    def forget_left_out(self, key, path):
        """Take this EPUB, or without `path` all, off the list of those that were left out. The files are not touched."""
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO forgotten SELECT library, path, size, mtime FROM left_out WHERE library=? AND (path=? OR ? IS NULL)", (key, path, path))

    def say_kind(self, fingerprints, kind):
        """What a person says these EPUBs are: "comic" or "book". The next scan acts on it."""
        with self.db() as db:
            db.executemany("INSERT OR REPLACE INTO epub_kinds VALUES (?,?)", [(f, kind) for f in fingerprints])

    def say_magazine(self, ids, on):
        """These comics are magazines, or comics again, and so are other copies of their files. Returns the titles of those that were not so yet.

        The pages are the same, so places, bookmarks and the panels that were found stay. Only the panel in a place goes, as a magazine has none."""
        changed, all_of_them = [], []
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for comic_id in dict.fromkeys(ids):
                row = db.execute(f"SELECT title, fingerprint, size, magazine FROM comics WHERE id=? AND {ABLE}", (comic_id,)).fetchone()
                if not row or bool(row["magazine"]) == on:
                    continue
                if on:
                    db.execute("INSERT OR IGNORE INTO magazines VALUES (?,?)", (row["fingerprint"], comic_id))
                else:
                    db.execute("DELETE FROM magazines WHERE fingerprint=?", (row["fingerprint"],))
                all_of_them += [r[0] for r in db.execute(f"UPDATE comics SET magazine=? WHERE {ABLE} AND size=? AND fingerprint=? RETURNING id", (on, row["size"], row["fingerprint"])).fetchall()]
                changed.append(row["title"])
            these = (json.dumps(all_of_them),)
            if not on:      # nor are the files that they had before, or they would be magazines again with those
                db.execute("DELETE FROM magazines WHERE comic_id IN (SELECT value FROM json_each(?)) AND fingerprint NOT IN (SELECT fingerprint FROM comics WHERE magazine=1)", these)
            db.execute("UPDATE progress SET panel=0 WHERE panel<>0 AND comic_id IN (SELECT value FROM json_each(?))", these)
            if on:
                db.execute("DELETE FROM settings WHERE key IN (SELECT 'asked:' || value FROM json_each(?))", these)
                # What the worker is at is taken from it, as it could be done before it looks again
                db.execute("UPDATE comics SET state='queued', attempts=0, pages_done=0 WHERE state='processing' AND id IN (SELECT value FROM json_each(?))", these)
        if on:      # or one that waited to be found again would do so for good, if it is a comic again where finding is off
            self._as_before(all_of_them)
        return changed

    def remove_library(self, key):
        self._drop_asked(key)
        with self.db() as db:
            db.execute("UPDATE libraries SET removed=1, finding=0, guided=0 WHERE id=?", (key,))
            db.execute("DELETE FROM user_libraries WHERE library_id=?", (key,))

    # --- panel files ---

    def any_done(self):
        """Whether panels were ever found here, also of comics that wait to be done again."""
        with self.db() as db:
            return bool(db.execute("SELECT 1 FROM comics WHERE kind='comic' AND (state='done' OR processed IS NOT NULL) LIMIT 1").fetchone())

    def sureness(self, library, finder):
        """How sure this finder must be of a page in this library to split it, in percent. A comic follows the finder that did it."""
        return _asked(self.get(f"splitting:{library}"), finder)

    def set_sureness(self, library, finder, sure):
        """Takes effect at once: panels are chosen when a comic is opened, and pages counted when comics are listed."""
        self.set(f"splitting:{library}", {**(self.get(f"splitting:{library}") or {}), FINDER_KEYS[finder]: sure})

    def find_again(self, library, finder):
        """Find the panels again of the comics that another finder did, or an older version of this one, after all others, if finding is on
        in this library. Not of those where that failed before: their page says why, and can try again. Returns how many."""
        with self.db() as db:
            old = db.execute("SELECT c.* FROM comics c JOIN libraries l ON l.id=c.library WHERE l.id=? AND l.finding=1 AND c.kind='comic' AND c.magazine=0 "
                             "AND c.state='done' AND c.missing=0 AND c.finder IS NOT ? AND c.error=''", (library, DONE_BY[finder])).fetchall()
        for one in old:
            self._mark_file(one)
            self.drop_given(one["id"])
        asked = []
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for one in old:
                asked += db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0, priority=-1 WHERE id=? AND state='done' AND magazine=0 "
                                    "RETURNING 'asked:' || id", (one["id"],)).fetchall()
            db.executemany("INSERT OR REPLACE INTO settings VALUES (?, 'true')", asked)
        return len(asked)

    def _corrections(self, comic_id):
        try:
            return json.loads((self.corrections / f"{comic_id}.json").read_text("utf-8"))["pages"]
        except FileNotFoundError:
            return {}

    def corrections_of(self, comic_id):
        return self._corrections(comic_id)

    def kept_panels(self, comic):
        """What was found in this comic, and the corrections that count, by the name of the page. None without panels for the file as it is now."""
        if comic["kind"] != "comic" or not self._same_file(comic):
            return None
        result, fixed = self.read_panels(comic["id"]), self._corrections(comic["id"])
        return result, {p["name"]: fix for p in result["pages"] if (fix := fixed.get(p["name"])) and (fix["width"], fix["height"]) == (p["width"], p["height"])}

    def take_panels(self, comic, plan):
        """Save the panels that `exchange` planned from another instance. False if the comic changed meanwhile, and it must be planned again.

        If they are of all pages, or there were some already, the comic is done. Else they wait for the worker, which finds the rest."""
        key = comic["id"]
        file = {k: comic[k] for k in ("path", "size", "mtime", "fingerprint")}
        with CORRECTING, self.db() as db:
            db.execute("BEGIN IMMEDIATE")       # the worker is another process, and saves before or after all of this
            now = db.execute("SELECT * FROM comics WHERE id=?", (key,)).fetchone()
            if not now or now["missing"] or any(now[k] != comic[k] for k in ("size", "mtime", "fingerprint", "direction", "state", "magazine")):
                return False
            before = {p["name"]: p for p in self.read_panels(key)["pages"]} if plan["done"] else {}
            pages = [plan["pages"].get(n) or before.get(n) for n in plan["names"]]
            waits = not plan["whole"] and not plan["done"]
            if None in pages and not waits:
                return False
            fixed = self._corrections(key)
            sizes = {n: (p["width"], p["height"]) for n, p in plan["pages"].items()}
            for name, fix in plan["fixes"].items():
                if name not in fixed or fixed[name] == plan["again"].get(name) or (fixed[name]["width"], fixed[name]["height"]) != sizes[name]:
                    fixed[name] = fix
            if plan["fixes"]:
                self.corrections.mkdir(exist_ok=True)
                self.write_json(self.corrections / f"{key}.json", {"schema": 1, "pages": fixed})
            if waits:
                self.given.mkdir(exist_ok=True)
                self.write_json(self.given / f"{key}.json", {"comic": file, "detector": plan["finder"], "direction": comic["direction"], "pages": plan["pages"]})
                db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0 WHERE id=?", (key,))       # begins again, with these
                return True
            self.write_json(self.panels / f"{key}.json", {"schema": 1, "comic": file, "detector": plan["finder"], "direction": comic["direction"], "pages": pages})
            self.drop_given(key)
            db.execute("UPDATE comics SET state='done', attempts=0, error='', page_count=?, pages_done=?, unsure_pages=?, splits=?, finder=?, processed=? WHERE id=?",
                       (len(pages), len(pages), *self._unsure(key), plan["finder"], time.time(), key))
            self._keep_damaged(db, comic["fingerprint"], pages)
            db.execute(ANSWERED)
            return True

    @staticmethod
    def _sort(page, direction):
        for key in page.keys() & {"panels", "maybe"}:
            page[key] = [b._asdict() for b in order([[p[k] for k in "xywh"] for p in page[key]], direction, page["width"] > page["height"])]

    @staticmethod
    def turned(fix, before, direction):
        """A corrected page once its comic is read in another direction. An order that somebody chose, so not the usual one of the direction `before`, stays."""
        usual, other = ({**fix, "panels": [*fix["panels"]]} for _ in range(2))
        Store._sort(usual, before)
        Store._sort(other, direction)
        return other if usual == fix else fix

    def given_pages(self, comic, finder):
        """The pages of this file that came from another instance, by name, and need not be looked at."""
        try:
            given = json.loads((self.given / f"{comic['id']}.json").read_text("utf-8"))
        except FileNotFoundError:
            return {}
        if (given["comic"]["size"], given["comic"]["fingerprint"]) != (comic["size"], comic["fingerprint"]):
            return {}
        if given["direction"] != comic["direction"]:
            for page in given["pages"].values():
                self._sort(page, comic["direction"])
        return {n: p if given["detector"] == finder else {k: v for k, v in p.items() if k != "sure"} for n, p in given["pages"].items()}

    def drop_given(self, comic_id):
        (self.given / f"{comic_id}.json").unlink(missing_ok=True)

    def pages(self, comic_id):
        """The pages with the panels to show: corrected ones where there are any, else those found. None if not processed."""
        result = self.read_panels(comic_id)
        if not result:
            return None
        fixed, asked = self._corrections(comic_id), self.sureness(self.comic(comic_id)["library"], by(result.get("detector")))

        def shown(page):
            fix = fixed.get(page["name"])
            # A replaced file can hold another page under the same name
            if not fix or (fix["width"], fix["height"]) != (page["width"], page["height"]):
                if page["mode"] == "full" and "sure" in page and _split(page["sure"], asked):
                    return {**page, "mode": "panels", "panels": page["maybe"]}
                return page
            return {**page, "mode": fix["mode"], "panels": fix["panels"], "corrected": True}
        return [shown(p) for p in result["pages"]]

    def ready_pages(self, comic_id):
        """As `pages`, and None while there are none. Those found before serve until they are found again, if the file is the same."""
        comic = self.comic(comic_id)
        if comic["kind"] != "comic" or comic["state"] == "failed":
            return None
        if comic["state"] != "done" and not self._same_file(comic):
            return None
        pages = self.pages(comic_id)
        if comic["magazine"] and pages:       # its panels stay, in case it is a comic again
            return [{"name": p["name"], "width": p["width"], "height": p["height"], "mode": "full", "panels": []} for p in pages]
        return pages

    def _unsure(self, comic_id):
        """How many pages are not split by themselves, in doubt, and for those that could be split how sure the finder is."""
        fixed, whole = self._corrections(comic_id), []
        for page in self.read_panels(comic_id)["pages"]:
            fix = fixed.get(page["name"])
            if page["mode"] == "full" and page["reason"] not in ("no panels", "single image") and not (
                    fix and (fix["width"], fix["height"]) == (page["width"], page["height"])):
                whole.append(page)
        return len(whole), json.dumps([p["sure"] for p in whole if "sure" in p])

    def correct(self, comic_id, number, fix):
        """Save the owner's panels for a page, or go back to the ones found when `fix` is None."""
        page = self.read_panels(comic_id)["pages"][number]
        with CORRECTING:
            pages = self._corrections(comic_id)
            if fix:
                pages[page["name"]] = {"width": page["width"], "height": page["height"], **fix}
            else:
                pages.pop(page["name"], None)
            self.corrections.mkdir(exist_ok=True)
            self.write_json(self.corrections / f"{comic_id}.json", {"schema": 1, "pages": pages})
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE comics SET unsure_pages=?, splits=iif(splits IS NULL, NULL, ?) WHERE id=?", (*self._unsure(comic_id), comic_id))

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
