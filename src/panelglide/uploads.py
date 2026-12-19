"""Files that arrive in pieces from the browser, for the library of uploads.

Pieces are kept in a hidden folder, which scans skip. A file gets its name only once it is complete and opens as a
comic, and never takes the name of another."""
import errno
import json
import os
import re
import shutil
import threading
import time
import unicodedata
import uuid

from .access import rule
from .accounts import ADMIN
from .archive import ArchiveError, decode, list_pages, read_page
from .libraries import MARKER
from .scan import add, fingerprint

LIBRARY = "uploads"
MAX_BYTES = 4 * 1024 ** 3
MAX_PIECE = 8 * 1024 ** 2
KEEP_FREE = 1024 ** 3
MOST = 5                    # uploads that one user can have open
STALE, LEFT = 600, 24 * 3600
FULL = "There is not enough space left for uploads"
GONE = "This upload is not known any more"
TURNS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"     # can make a name look like another


class Problem(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


def _bare(stem):
    return re.sub(r"^[\s.]+|[\s.]+$", "", stem)


def clean_name(name):
    """A name that every file system takes, without any folder."""
    name = unicodedata.normalize("NFC", re.split(r"[\\/]", name)[-1])
    stem, dot, kind = name.rpartition(".")
    kind = kind.strip().lower()
    if not dot or kind not in ("cbz", "cbr"):
        raise Problem(422, "Only CBZ and CBR files can be uploaded")
    stem = _bare("".join("_" if c in '<>:"|?*' + TURNS or unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c for c in stem))
    stem = _bare(stem.encode("utf-8", "ignore")[:200].decode("utf-8", "ignore")) or "Comic"
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", stem, re.I):
        stem = "_" + stem
    return f"{stem}.{kind}"


class Uploads:
    def __init__(self, store, folders, free=lambda folder: shutil.disk_usage(folder).free):
        self.store, self.folders, self.free = store, folders, free
        self.locks, self.lock, self.finishing = {}, threading.Lock(), threading.Lock()
        self.done = {}      # answers that may have been lost on the way

    @property
    def root(self):
        return self.folders.uploads

    @property
    def pieces(self):
        return self.root / ".incoming"

    def open(self):
        """Make the library if there is a folder for it."""
        try:
            if not self.root or not self.root.is_dir():
                return
            self.store.open_uploads()
            if not self._lost():
                self._mark()
            self.tidy()
        except OSError as e:        # the rest of the app works without it
            print(f"cannot read the upload folder: {e}", flush=True)

    def _lost(self):
        """The folder is empty, but should not be."""
        return not (self.root / MARKER).exists() and not any(self.root.iterdir()) and \
            any(one["comics"] for one in self.store.libraries(removed=True) if one["id"] == LIBRARY)

    def _mark(self):
        try:
            (self.root / MARKER).touch()
        except OSError as e:
            print(f"cannot write to the upload folder: {e}", flush=True)

    def problem(self):
        """Why nothing can be uploaded now, for the admin. None if all is well."""
        try:
            if not self.root or not self.root.is_dir():
                return "The upload folder is not there"
            if not os.access(self.root, os.W_OK | os.X_OK):
                return "The app may not write to this folder, so nothing can be uploaded"
            if self._lost():
                return "The upload folder is empty, so nothing can be uploaded. Is it mounted? " \
                       "If you emptied it yourself, put any file in it"
        except OSError:
            return "The upload folder cannot be read, so nothing can be uploaded"
        return None

    def allowed(self, user):
        """Whether they have the right to it. The folder can still have a problem."""
        return (user["id"] == ADMIN or bool(user["upload"])) and any(one["id"] == LIBRARY for one in self.store.libraries(user))

    def _about(self, key):
        if not re.fullmatch(r"[0-9a-f]{32}", key):
            return None
        try:
            return json.loads((self.pieces / f"{key}.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def _unfinished(self):
        """Every unfinished upload, as (key, about, received, when last touched)."""
        for file in self.pieces.glob("*.json"):
            about = self._about(file.stem)
            try:
                stat = file.with_suffix(".part").stat()
            except OSError:
                continue
            if about:
                yield file.stem, about, stat.st_size, stat.st_mtime

    def _drop(self, key):
        for kind in ("part", "json"):
            (self.pieces / f"{key}.{kind}").unlink(missing_ok=True)

    def tidy(self, now=None):
        """Remove what was left a day ago."""
        now = now or time.time()
        for file in list(self.pieces.glob("*")) if self.pieces.is_dir() else ():
            try:
                part = file.with_suffix(".part")
                if now - (part if part.exists() else file).stat().st_mtime > LEFT:
                    file.unlink()
            except OSError:
                pass

    def start(self, user, name, size):
        name = clean_name(name)
        if not 0 < size <= MAX_BYTES:
            raise Problem(422, "This file is empty" if size < 1 else "This file is larger than 4 GB")
        with self.lock:
            self.tidy()
            mine = sorted((u for u in self._unfinished() if u[1]["user"] == user["id"]), key=lambda u: u[3])
            while len(mine) >= MOST:
                if time.time() - mine[0][3] < STALE:
                    raise Problem(429, "Too many uploads at once. Wait until the others are done")
                self._drop(mine.pop(0)[0])
            waiting = sum(about["size"] - received for _, about, received, touched in self._unfinished()
                          if time.time() - touched < STALE)
            if self.free(self.root) - waiting - size < KEEP_FREE:
                raise Problem(507, FULL)
            key = uuid.uuid4().hex
            try:
                self.pieces.mkdir(exist_ok=True)
                self._mark()
                (self.pieces / f"{key}.part").touch(exist_ok=False)
                (self.pieces / f"{key}.json").write_text(json.dumps({"user": user["id"], "name": name, "size": size}), "utf-8")
            except OSError as e:
                raise self._cannot(e) from e
        return key

    @staticmethod
    def _cannot(error):
        print(f"upload: {error}", flush=True)
        return Problem(507, FULL) if error.errno in (errno.ENOSPC, errno.EDQUOT) else Problem(503, "The upload folder cannot be used now")

    def _mine(self, user, key):
        about = self._about(key)
        if not about or about["user"] != user["id"]:
            raise Problem(404, GONE)
        return about

    def _lock(self, key):
        with self.lock:
            return self.locks.setdefault(key, threading.Lock())

    def _forget(self, key):
        with self.lock:
            self.locks.pop(key, None)

    def piece(self, user, key, at, data):
        """Returns how much is there. A piece that does not follow on that is not used."""
        about, file = self._mine(user, key), self.pieces / f"{key}.part"
        with self._lock(key):
            try:
                there = file.stat().st_size
                if at != there:
                    return there
                if there + len(data) > about["size"]:
                    raise Problem(422, "This file is larger than it was said to be")
                if self.free(self.root) - len(data) < KEEP_FREE:
                    raise Problem(507, FULL)
                with open(file, "r+b", buffering=0) as f:
                    f.seek(there)
                    try:
                        if f.write(data) != len(data):
                            raise OSError(errno.ENOSPC, "only part of it was written")
                    except OSError:
                        f.truncate(there)
                        raise
                return there + len(data)
            except FileNotFoundError:
                raise Problem(404, GONE) from None
            except OSError as e:
                raise self._cannot(e) from e

    def cancel(self, user, key):
        self._mine(user, key)
        with self._lock(key):
            self._drop(key)
        self._forget(key)

    def finish(self, user, key):
        """Returns the name and the id of the comic, and whether it was there before. The id is None if hidden from them."""
        who = key, user["id"]
        if who in self.done:
            return self.done[who]
        about = self._mine(user, key)
        with self._lock(key):
            if who in self.done:
                return self.done[who]
            try:
                answer = self._finish(user, key, about)
            except FileNotFoundError:
                raise Problem(404, GONE) from None
            except OSError as e:
                raise self._cannot(e) from e
            with self.lock:
                self.done[who] = answer
                while len(self.done) > 1000:
                    del self.done[next(iter(self.done))]
        self._forget(key)
        return answer

    def _finish(self, user, key, about):
        file = self.pieces / f"{key}.part"
        if file.stat().st_size != about["size"]:
            raise Problem(409, "Part of this file is still missing")
        try:
            pages = list_pages(file)
            if not pages:
                raise ArchiveError("no pages")
            decode(read_page(file, pages[0]))
        except ArchiveError as e:
            print(f"upload refused: {about['name']}: {e}", flush=True)
            self._drop(key)
            raise Problem(422, "This file does not open as a comic. It may be damaged or have a password") from e
        with self.finishing:
            mark = fingerprint(file, about["size"])
            if same := self._same(user, about["size"], mark):
                self._drop(key)
                return {"name": about["name"], "id": same, "known": True}
            with self.store.db() as db:
                before = {r["id"] for r in db.execute("SELECT id FROM comics WHERE library=? AND size=? AND fingerprint=?",
                                                      (LIBRARY, about["size"], mark))}
            name = self._name(file, about["name"])
            try:
                comic = add(self.store, self.folders, LIBRARY, name, user, before)
            except BaseException:       # it can be finished again, without a second copy
                if file.exists():       # two names of one file: a rename would leave both
                    (self.root / name).unlink(missing_ok=True)
                else:
                    os.replace(self.root / name, file)
                raise
            self._drop(key)
        return {"name": name, "id": comic if self.store.seen(user, comic) else None, "known": False}

    def _same(self, user, size, mark):
        """This very file, if it is in a library where the user can see it."""
        allowed, values = rule(user)
        with self.store.db() as db:
            rows = db.execute("SELECT c.id, c.path, l.folder FROM comics c JOIN libraries l ON l.id=c.library "
                              f"WHERE c.missing=0 AND c.size=? AND c.fingerprint=? AND {allowed}", (size, mark, *values)).fetchall()
        return next((r["id"] for r in rows if self.folders.path(r).exists()), None)

    def _name(self, file, wanted):
        """Give the finished file its name, or the next free one."""
        stem, _, kind = wanted.rpartition(".")
        n = 1
        while True:
            name = wanted if n == 1 else f"{stem} ({n}).{kind}"
            try:
                self._link(file, self.root / name)
                return name
            except FileExistsError:
                n += 1

    @staticmethod
    def _link(file, target):
        try:
            os.link(file, target)
        except FileExistsError:
            raise
        except OSError:     # a file system without links: take the name first, then put the file there
            os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            try:
                os.replace(file, target)
            except OSError:
                target.unlink(missing_ok=True)
                raise

    def delete(self, comic):
        """Delete a comic's file for good."""
        try:
            self.folders.path(comic).unlink(missing_ok=True)
        except OSError as e:
            print(f"cannot delete {comic['path']}: {e}", flush=True)
            raise Problem(409, "The file could not be deleted. It may be in use; try again in a moment") from e
        self.store.delete_comic(comic["id"])
