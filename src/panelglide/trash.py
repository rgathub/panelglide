"""Titles that the admin deleted, with their files. They stay in a hidden folder of the same library for 30 days, and can be put back.

Each has a folder of its own there, with the files and a note, `about.json`, of where they were. The note is written first, so whatever
stops halfway can be undone at the next start. Files are only moved, never copied, and never take the place of another."""
import json
import logging
import math
import os
import re
import sqlite3
import stat
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path, PurePath, PurePosixPath

from .files import ORDER, _found
from .libraries import MARKER
from .scan import _wait, fingerprint
from .uploads import BESIDE, Problem

log = logging.getLogger(__name__)

TRASH = ".panelglide-trash"
NOTE, FILES = "about.json", "files"
KEY = re.compile("[0-9a-f]{32}")
DAY = 24 * 3600
KEPT = 30 * DAY
AWAY = 2 * DAY          # not looked at for longer than this: the app was off, or the library not there
PATIENCE = 5            # seconds to wait for a scan
AWAY_NOW = "The folder of this library is not there now"
READ_ONLY = "The app may only read this folder, so nothing in it can be deleted"
NOT_ALL = "Its files in the trash are not there any more, or not as they were"


def _disk(path):
    return os.stat(path).st_dev


def _fits(path):
    """Whether a path from a note is one of a file in the library, and nothing else. Notes are files, so anyone can have written one."""
    if not isinstance(path, str) or not path or "\0" in path or os.name == "nt" and any(c in path for c in "\\:"):
        return False
    return all(part and not part.startswith(".") for part in path.split("/"))


def _size(path):
    """Of a file, or None if there is none. A link is none."""
    try:
        about = os.lstat(path)
    except OSError:
        return None
    return about.st_size if stat.S_ISREG(about.st_mode) else None


def _put(source, target):
    """Moves a file to a place that must be free."""
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    try:
        os.replace(source, target)
    except OSError:
        Path(target).unlink(missing_ok=True)
        raise


def _within(path, root):
    """Whether this is really there, without a link on the way that leads elsewhere."""
    return os.path.normcase(os.path.realpath(path)) == os.path.normcase(os.path.normpath(os.path.join(os.path.realpath(root), os.path.relpath(path, root))))


def _clear(folder, root):
    """Removes this folder and those around it, as long as they are empty."""
    try:
        while folder != root:
            folder.rmdir()
            folder = folder.parent
    except OSError:
        pass


def _is_access(one):
    """Whether this part of a note can be what the app wrote."""
    return isinstance(one, dict) and one.get("kind") in ("comic", "book") and all(one.get(k) is None or type(one[k]) is int and 0 <= one[k] < 1000 for k in ("age", "age_set")) \
        and isinstance(one.get("tags"), list) and all(isinstance(t, str) for t in one["tags"])


class Trash:
    def __init__(self, store, folders, scanner, finishing=None, now=time.time):
        """`finishing` is held while an upload makes its folder."""
        self.store, self.folders, self.scanner, self.now = store, folders, scanner, now
        self.lock, self.finishing = threading.Lock(), finishing or threading.Lock()

    # --- what there is ---

    def _rows(self, key=None):
        with self.store.db() as db:
            return [{**r, "files": json.loads(r["files"])} for r in db.execute(
                "SELECT t.*, l.folder FROM trash t JOIN libraries l ON l.id=t.library WHERE l.removed=0 AND (t.key=? OR ? IS NULL) ORDER BY t.deleted DESC, t.key", (key, key))]

    def _row(self, key):
        return next(iter(self._rows(key)), None)

    def _where(self, row):
        root = self.folders.root(row["folder"])
        return root, root / TRASH / row["key"]

    def all(self):
        """The newest first. `left` are its days, or None for one that stays until the admin decides."""
        now, there, titles = self.now(), {}, []
        for r in self._rows():
            if r["library"] not in there:
                there[r["library"]] = self.folders.there(r["folder"])
            problem = None if there[r["library"]] else AWAY_NOW
            if not problem and not self._whole(r):
                problem = NOT_ALL
            left = None if r["deleted"] > now + 60 or problem == NOT_ALL and not self._halfway(r) else max(0, math.ceil((r["deleted"] + KEPT - now) / DAY))
            titles.append({**{k: r[k] for k in ("key", "title", "library", "size", "deleted")}, "files": [PurePosixPath(f["path"]).name for f in r["files"]],
                           "left": left, "problem": problem})
        return {"titles": titles, "size": sum(t["size"] for t in titles)}

    def _whole(self, row):
        folder = self._where(row)[1] / FILES
        return all(_size(folder / PurePosixPath(f["path"]).name) == f["size"] for f in row["files"])

    def _halfway(self, row):
        """Whether it was being deleted for good, so that some of its files are gone already."""
        note = self._read(self._where(row)[1])
        return bool(note) and note["state"] == "deleting"

    # --- moving there ---

    def _asked(self, comics, left_out, me):
        """The titles that are meant, and those that are none."""
        found, refused = [], []
        for key in dict.fromkeys(comics):
            comic = self.store.seen(me, key)
            found.append(dict(comic)) if comic else refused.append({"id": key, "title": "", "problem": "No such title"})
        for item in left_out:
            with self.store.db() as db:
                row = db.execute("SELECT o.*, l.folder FROM left_out o JOIN libraries l ON l.id=o.library WHERE l.removed=0 AND o.library=? AND o.path=?",
                                 (item["library"], item["path"])).fetchone()
                known = db.execute("SELECT id FROM comics WHERE library=? AND path=? AND missing=0", (item["library"], item["path"])).fetchone()
            if row:
                found.append({**dict(row), "id": known["id"] if known else None, "title": PurePosixPath(row["path"]).stem, "missing": 0})
            else:
                refused.append({"id": None, "title": PurePosixPath(item["path"]).stem, "problem": "This file is not in the list any more"})
        return found, refused

    def _plan(self, comic):
        """The files that go: the title's own, and what only supports it."""
        root, path = self.folders.root(comic["folder"]), self.folders.path(comic)
        try:
            if not self.folders.there(comic["folder"]):
                raise Problem(409, AWAY_NOW)
            if comic["missing"] or not path.exists():
                raise Problem(409, "Its file is not there any more. Rescan the library")
            found, shared = _found(self.store, self.folders, comic)
            about = path.stat()
            if path.name not in found:
                raise Problem(409, "Its file is a link, which the app does not move")
            if (comic["size"], comic["mtime"], comic["fingerprint"]) != (about.st_size, int(about.st_mtime), fingerprint(path, about.st_size)):
                raise Problem(409, "This file has changed since the library was last looked through. Rescan the library")
            if not all(os.access(f, os.W_OK | os.X_OK) for f in (path.parent, root)):
                raise Problem(409, READ_ONLY)
            trash = root / TRASH
            if os.path.lexists(trash) and not (trash.is_dir() and _within(trash, root)):
                raise Problem(409, f"There is something else called {TRASH} in this library")
            if len({_disk(f) for f in (path.parent, trash if trash.is_dir() else root)}) > 1:
                raise Problem(409, "This title is on another disk than the library's folder, so it cannot be moved to the trash")
        except OSError as e:
            log.error("cannot look at %s: %s", comic["path"], e)
            raise Problem(409, "The folder of this title cannot be read, or is a link") from e
        beside = PurePosixPath(comic["path"]).parent
        with self.store.db() as db:
            twins = any(PurePosixPath(r[0]).parent == beside and PurePosixPath(r[0]).stem == path.stem for r in db.execute(
                "SELECT path FROM comics WHERE library=? AND missing=0 AND id IS NOT ? AND path<>?", (comic["library"], comic["id"], comic["path"])))
            # What lies beside the folders of other titles can be about all of them, but for the two that the app reads for the title itself
            below = any(beside in PurePosixPath(r[0]).parent.parents for r in db.execute("SELECT path FROM comics WHERE library=? AND missing=0", (comic["library"],)))
        # A book of another name can be a title of its own, which the app does not list
        shared = shared or any(f["kind"] == "book" and PurePath(name).stem != path.stem for name, f in found.items())
        files = [f for name, f in found.items() if name == path.name or not twins and f["kind"] != "unknown" and (
            PurePath(name).stem == path.stem or not shared and (not below or name.lower() in BESIDE))]
        files.sort(key=lambda f: (f["name"] != path.name, ORDER.index(f["kind"]), f["name"].casefold()))
        planned = [{"path": (beside / f["name"]).as_posix(), "size": f["size"]} for f in files]
        if not all(_fits(f["path"]) for f in planned):
            raise Problem(409, "The app cannot keep a file of this name in the trash")
        return planned

    def look(self, comics, me, left_out=()):
        """What would go, without changing anything."""
        found, refused = self._asked(comics, left_out, me)
        titles, total = [{**r, "files": []} for r in refused], 0
        for comic in found:
            one = {"id": comic["id"], "title": comic["title"], "files": [], "problem": None}
            try:
                one["files"] = [{"name": PurePosixPath(f["path"]).name, "size": f["size"]} for f in self._plan(comic)]
                total += sum(f["size"] for f in one["files"])
            except Problem as e:
                one["problem"] = str(e)
            titles.append(one)
        return {"titles": titles, "size": total, "calibre": any((self.folders.root(f) / "metadata.db").is_file() for f in {c["folder"] for c in found})}

    def move(self, comics, me, left_out=()):
        """Returns those that are in the trash now, and those that are not, with the reason. One that fails does not stop the others."""
        found, refused = self._asked(comics, left_out, me)
        moved, plans = [], []
        try:
            with self._alone():
                # All before the first one goes: the last of a folder would seem to be alone in it, and take what `look` did not tell of
                for comic in found:
                    try:
                        plans.append((comic, self._plan(comic)))
                    except Problem as e:
                        refused.append({"id": comic["id"], "title": comic["title"], "problem": str(e)})
                for comic, files in plans:
                    try:
                        moved.append({"key": self._move(comic, files), "title": comic["title"]})
                    except Problem as e:
                        refused.append({"id": comic["id"], "title": comic["title"], "problem": str(e)})
        except Problem as e:
            refused += [{"id": c["id"], "title": c["title"], "problem": str(e)} for c in found]
        return moved, refused

    @contextmanager
    def _alone(self, wait=None):
        """No scan or upload works on the libraries meanwhile. `wait` is in seconds, how long a scan may take."""
        with self.lock, self.scanner.paused(PATIENCE if wait is None else wait), self.finishing:
            yield

    def _patiently(self, does):
        """Does this when no scan goes on. Until then it holds nothing, or everyone who deletes or puts back would wait along."""
        while True:
            try:
                with self._alone(0):
                    return does()
            except Problem:
                time.sleep(PATIENCE)

    def _move(self, comic, files):
        root, key = self.folders.root(comic["folder"]), uuid.uuid4().hex
        # Never earlier than what the app has seen, or a clock that is behind would have it deleted at once
        deleted = max(self.now(), self.store.get(f"trash_seen:{comic['library']}") or 0)
        folder = root / TRASH / key
        note = {"version": 1, "state": "moving", "comic": comic["id"], "title": comic["title"], "deleted": deleted, "uploaded": int(comic.get("uploaded") or 0),
                "files": files, "access": self._access(comic["id"])}
        try:
            (root / MARKER).touch()     # so that a library with nothing left is not taken for one that is not mounted
            (folder / FILES).mkdir(parents=True)
            self._write(folder, note)
            for f in files:
                source = root / f["path"]
                if _size(source) != f["size"]:
                    raise OSError(f"{f['path']} changed meanwhile")
                os.replace(source, folder / FILES / source.name)
            self._note_down(key, comic["library"], note)
        except (OSError, sqlite3.Error) as e:
            log.error("cannot move %s to the trash: %s", comic["path"], e)
            self._undo(root, folder, note)
            raise Problem(409, "Its files could not be moved, so all is as it was. They may be in use; try again in a moment") from e
        self._say(folder, note, "in")
        _clear((root / files[0]["path"]).parent, root)
        return key

    def _access(self, comic_id):
        """What decides who may see this title, as it is now."""
        with self.store.db() as db:
            row = db.execute("SELECT kind, age, age_set FROM comics WHERE id=?", (comic_id,)).fetchone()
            tags = [r[0] for r in db.execute("SELECT tag_id FROM tagged WHERE comic_id=? ORDER BY tag_id", (comic_id,))]
        return {**dict(row), "tags": tags} if row else None

    def _note_down(self, key, library, note):
        with self.store.db() as db:
            db.execute("INSERT OR REPLACE INTO trash (key, comic_id, library, title, files, size, deleted, uploaded) VALUES (?,?,?,?,?,?,?,?)",
                       (key, note["comic"], library, note["title"], json.dumps(note["files"], ensure_ascii=False), sum(f["size"] for f in note["files"]),
                        note["deleted"], note["uploaded"]))
            db.execute("UPDATE comics SET missing=2, uploaded=0, pages_done=CASE state WHEN 'processing' THEN 0 ELSE pages_done END, "
                       "state=CASE state WHEN 'processing' THEN 'queued' ELSE state END WHERE id=? AND library=? AND path=?",
                       (note["comic"], library, note["files"][0]["path"]))
            db.executemany("DELETE FROM left_out WHERE library=? AND path=?", [(library, f["path"]) for f in note["files"]])

    # --- the notes ---

    @staticmethod
    def _write(folder, note):
        temporary = folder / f"{NOTE}.tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(note, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, folder / NOTE)

    def _say(self, folder, note, state):
        """The files and the database are right already, and the next start sees that."""
        try:
            self._write(folder, {**note, "state": state})
        except OSError as e:
            log.error("cannot write to %s: %s", folder, e)

    @staticmethod
    def _read(folder):
        """The note, or None if it cannot be what the app wrote."""
        try:
            with open(folder / NOTE, encoding="utf-8") as f:
                note = json.load(f)
            files = note["files"]
            json.dumps(note, ensure_ascii=False).encode()       # else the database could not hold it
            good = note["version"] == 1 and note["state"] in ("moving", "in", "back", "deleting") and isinstance(note["title"], str) \
                and (note["comic"] is None or isinstance(note["comic"], str)) and type(note["deleted"]) in (int, float) and 0 <= note["deleted"] < 1e11 \
                and note["uploaded"] in (0, 1) and files and all(_fits(f["path"]) and type(f["size"]) is int for f in files) \
                and len({PurePosixPath(f["path"]).parent for f in files}) == 1
            if good and not _is_access(note.get("access")):
                note["access"] = None
            return note if good else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return None

    def _undo(self, root, folder, note):
        """Undoes what was moved: out of the trash again, or into it again when it was being put back."""
        whole = True
        for f in note["files"]:
            place, kept = root / f["path"], folder / FILES / PurePosixPath(f["path"]).name
            here, there = _size(place), _size(kept)
            try:
                if here == 0 and there == f["size"]:      # the name was taken, and then the file did not come
                    place.unlink()
                    here = None
                if note["state"] == "moving" and there is not None and not os.path.lexists(place):
                    place.parent.mkdir(parents=True, exist_ok=True)
                    if not _within(place.parent, root):
                        raise OSError("the folder is a link")
                    _put(kept, place)
                elif note["state"] == "back" and there is None and here == f["size"]:
                    os.replace(place, kept)
                elif note["state"] == "moving" and there is not None:
                    raise OSError("there is another file in its place")
            except OSError as e:
                whole = False
                log.error("cannot undo the move of %s: %s", f["path"], e)
        if note["state"] == "back":
            self._say(folder, note, "in")
            _clear((root / note["files"][0]["path"]).parent, root)
        elif whole:
            self._drop(root, folder)
        return whole

    @staticmethod
    def _drop(root, folder):
        """Removes the note and the folders. What someone else put there stays."""
        for name in (NOTE, f"{NOTE}.tmp"):
            try:
                (folder / name).unlink(missing_ok=True)
            except OSError:
                pass
        _clear(folder / FILES, root)
        _clear(folder, root)

    # --- out of it ---

    def _each(self, keys, act):
        """With `_alone` around it. Returns the titles that it was done to, and those that were refused."""
        done, refused = [], []
        for key in dict.fromkeys(keys):
            row = self._row(key)
            try:
                if not row:
                    raise Problem(404, "This title is not in the trash any more")
                if not self.folders.there(row["folder"]):
                    raise Problem(409, AWAY_NOW)
                act(row)
                done.append(row["title"])
            except Problem as e:
                refused.append({"key": key, "title": row["title"] if row else "", "problem": str(e)})
        return done, refused

    def back(self, keys):
        with self._alone():
            done, refused = self._each(keys, self._back)
        return {"back": len(done), "refused": refused, "titles": done}

    def _back(self, row):
        root, folder = self._where(row)
        parent = (root / row["files"][0]["path"]).parent
        if not _within(folder, root) or not self._whole(row):
            raise Problem(409, NOT_ALL)
        for f in row["files"]:
            if os.path.lexists(root / f["path"]):
                raise Problem(409, f"There is another file called {PurePosixPath(f['path']).name} where it was. Move that one away first")
        note = {"version": 1, "state": "back", "comic": row["comic_id"], "title": row["title"], "deleted": row["deleted"], "uploaded": row["uploaded"], "files": row["files"],
                "access": (self._read(folder) or {}).get("access")}
        try:
            self._write(folder, note)
            parent.mkdir(parents=True, exist_ok=True)
            if not _within(parent, root):
                raise OSError("the folder is a link")
            for f in row["files"]:
                _put(folder / FILES / PurePosixPath(f["path"]).name, root / f["path"])
            known = self._note_back(row, root, note["access"])
        except (OSError, sqlite3.Error) as e:
            log.error("cannot put %s back: %s", row["title"], e)
            self._undo(root, folder, note)
            raise Problem(409, "Its files could not be put back, so they are still in the trash") from e
        self._drop(root, folder)
        if not known or sum(f["path"].lower().endswith(".epub") for f in row["files"]) > 1:
            self.scanner.start(row["library"], panels=None)

    def _note_back(self, row, root, access):
        """Returns whether the title is in its library again. Else a scan has to find it."""
        path = row["files"][0]["path"]
        with self.store.db() as db:
            db.execute("DELETE FROM trash WHERE key=?", (row["key"],))
            comic = db.execute("SELECT * FROM comics WHERE id=?", (row["comic_id"],)).fetchone()
            if comic and comic["library"] != row["library"]:
                self._apart(db, row, root / path, access or self._same_file(db, comic, root / path))
                return False
            if not comic or not comic["missing"] and comic["path"] != path:      # the same file was added again meanwhile
                return False
            db.execute("UPDATE comics SET path='.gone/' || id || '/' || path, missing=max(missing, 1) WHERE library=? AND path=? AND id<>?", (row["library"], path, row["comic_id"]))
            db.execute("UPDATE comics SET missing=0, path=?, uploaded=? WHERE id=?", (path, row["uploaded"], row["comic_id"]))
            return True

    @staticmethod
    def _apart(db, row, file, access):
        """The title went to another library with a file that was sent there. This one gets the tags and the rating it had
        when it was deleted, before a scan finds it, as they can hide it. What the other one got meanwhile is not about this file."""
        about, new, path, access = file.stat(), uuid.uuid4().hex, row["files"][0]["path"], access or {}
        book = access.get("kind") == "book"
        db.execute("UPDATE comics SET path='.gone/' || id || '/' || path, missing=max(missing, 1) WHERE library=? AND path=?", (row["library"], path))
        db.execute("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, added, kind, state, age, age_set, uploaded) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (new, row["library"], path, about.st_size, int(about.st_mtime), fingerprint(file, about.st_size), row["title"], time.time(),
                    "book" if book else "comic", "done" if book else "queued", access.get("age"), access.get("age_set"), row["uploaded"]))
        # The stricter of that and what the admin said about the same file since
        db.execute("UPDATE comics SET age_set=(SELECT max(o.age_set) FROM comics o WHERE o.size=comics.size AND o.fingerprint=comics.fingerprint) WHERE id=?", (new,))
        db.executemany("INSERT OR IGNORE INTO tagged (tag_id, comic_id) SELECT id, ? FROM tags WHERE id=?", [(new, tag) for tag in access.get("tags", ())])
        _wait(db, new)

    @staticmethod
    def _same_file(db, comic, file):
        """The same from the title that went away, for what was deleted before the notes had it. Not if that is another file by now."""
        if comic["fingerprint"] != fingerprint(file, file.stat().st_size):
            return None
        return {**{k: comic[k] for k in ("kind", "age", "age_set")}, "tags": [r[0] for r in db.execute("SELECT tag_id FROM tagged WHERE comic_id=?", (comic["id"],))]}

    def empty(self, keys):
        with self._alone():
            done, refused = self._each(keys, self._empty)
        return {"deleted": len(done), "refused": refused, "titles": done}

    def _empty(self, row):
        """Deletes the files that are noted, and only as they were when they came."""
        root, folder = self._where(row)
        try:
            if os.path.lexists(folder):
                if not _within(folder / FILES, root):
                    raise Problem(409, NOT_ALL)
                files = [(f, folder / FILES / PurePosixPath(f["path"]).name) for f in row["files"]]
                for f, path in files:
                    if os.path.lexists(path) and _size(path) != f["size"]:
                        raise Problem(409, f"{path.name} has changed in the trash, so it was not deleted. It is in {TRASH}, {row['key']}")
                self._say(folder, {"version": 1, "state": "deleting", "comic": row["comic_id"], "title": row["title"], "deleted": row["deleted"],
                                   "uploaded": row["uploaded"], "files": row["files"], "access": (self._read(folder) or {}).get("access")}, "deleting")
                for _, path in files:
                    path.unlink(missing_ok=True)
                self._drop(root, folder)
        except OSError as e:
            log.error("cannot delete %s for good: %s", row["title"], e)
            raise Problem(409, "Its files could not be deleted. They may be in use, or the app may only read this folder") from e
        with self.store.db() as db:
            db.execute("DELETE FROM trash WHERE key=?", (row["key"],))

    # --- by itself ---

    def tidy(self, now=None):
        """Undoes what was left halfway, takes in what only the notes know, and deletes what is over 30 days old."""
        now = self.now() if now is None else now
        self._patiently(self._mend_all)
        over = [r["key"] for r in self._rows() if self._over(r, now)]
        for one in self.store.libraries():
            if self.folders.there(one["folder"]):
                self._watch(one["id"], now)
        waits = {one["id"] for one in self.store.libraries() if now < self.store.get(f"trash_wait:{one['id']}", 0) or not self.folders.there(one["folder"])}
        over = [key for key in over if (row := self._row(key)) and row["library"] not in waits]
        if over:
            done, refused = self._patiently(lambda: self._each(over, lambda row: self._over(row, now) and self._empty(row)))
            log.log(logging.WARNING if refused else logging.INFO, "%s deleted for good, not %s", len(done), refused)

    def _mend_all(self):
        for one in self.store.libraries():
            try:
                if self.folders.there(one["folder"]):
                    self._mend(one)
            except (OSError, sqlite3.Error) as e:
                log.error("cannot look at the trash of %s: %s", one["name"], e)

    def _over(self, row, now):
        """A date that lies ahead, a note that cannot be read, or files that are not as they were never lead to deleting."""
        note = self._read(self._where(row)[1])
        return bool(note) and note["files"] == row["files"] and now >= row["deleted"] + KEPT and (note["state"] == "deleting" or self._whole(row))

    def _watch(self, library, now):
        """After a time in which nobody could see its trash, a library gets one more day before anything in it is deleted."""
        seen = self.store.get(f"trash_seen:{library}")
        if seen is None or not 0 <= now - seen <= AWAY:
            self.store.set(f"trash_wait:{library}", now + DAY)
        self.store.set(f"trash_seen:{library}", now)

    def _mend(self, one):
        root = self.folders.root(one["folder"])
        trash = root / TRASH
        if not trash.is_dir() or not _within(trash, root):
            return
        with self.store.db() as db:
            known = {r[0] for r in db.execute("SELECT key FROM trash WHERE library=?", (one["id"],))}
        for folder in [f for f in trash.iterdir() if KEY.fullmatch(f.name) and f.is_dir() and _within(f / FILES, root)]:
            try:
                self._mend_one(one, root, folder, folder.name in known)
            except (OSError, sqlite3.Error, ValueError, ArithmeticError) as e:      # the others are fine
                log.error("cannot look at %s: %s", folder, e)

    def _mend_one(self, one, root, folder, known):
        note = self._read(folder)
        if not note:
            return
        if known:
            if note["state"] == "back":
                self._undo(root, folder, note)
            elif note["state"] == "moving":
                self._say(folder, note, "in")
        elif note["state"] == "moving":
            self._undo(root, folder, note)
        elif note["state"] == "back" and not any(p.is_file() for p in (folder / FILES).iterdir()):
            self._drop(root, folder)        # it was put back, only the note was left
        elif all(_size(folder / FILES / PurePosixPath(f["path"]).name) == f["size"] for f in note["files"]):
            self._note_down(folder.name, one["id"], note)

    def repeat(self):
        def loop():
            while True:
                time.sleep(DAY)
                try:
                    self.tidy()
                except Exception:
                    log.exception("cannot tidy the trash")
        threading.Thread(target=loop, daemon=True).start()

