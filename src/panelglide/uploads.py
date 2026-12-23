"""Files that arrive in pieces from the browser, for any library whose folder can be written to.

Pieces are kept in a hidden folder there, which scans skip. A file gets its name only once it is complete and opens as a
comic, and never takes the name of another."""
import errno
import hashlib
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
from .pages import picture
from .details import SCANNED
from .epub import LOCKED
from .scan import MAX_OPF, OPF, add, fingerprint, ignored, parsed, told, unknown, what

PIECES = ".panelglide-incoming"
KEY = re.compile("[0-9a-f]{32}")
MAX_BYTES = 4 * 1024 ** 3
MAX_PIECE = 8 * 1024 ** 2
KEEP_FREE = 1024 ** 3
BESIDE = {"cover.jpg": ("jpg", 20 * 1024 ** 2), "metadata.opf": ("opf", MAX_OPF)}     # how the pieces call them, and their limit
KINDS = ("part", *(kind for kind, _ in BESIDE.values()), "json")
MOST = 5                    # uploads that one user can have open
STALE, LEFT = 600, 24 * 3600
PATIENCE = 2                # seconds for a folder to answer, which can be on another machine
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
    if not dot or kind not in ("cbz", "cbr", "epub"):
        raise Problem(422, "Only CBZ, CBR and EPUB files can be uploaded")
    return f"{_clean(stem) or 'Comic'}.{kind}"


def _clean(stem):
    """A name for a file or folder that every file system takes. Empty if nothing is left of it."""
    stem = unicodedata.normalize("NFC", stem)
    stem = _bare("".join("_" if c in '<>:"|?*/\\' + TURNS or unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c for c in stem))
    stem = _bare(stem.encode("utf-8", "ignore")[:200].decode("utf-8", "ignore"))
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", stem, re.I):
        stem = "_" + stem
    return stem


def _details(data):
    """Refuse what is not a metadata.opf, or could be an attack."""
    if b"\0" in data:
        raise Problem(422, "This is not a metadata.opf that can be read")
    try:
        if parsed(data).tag != OPF + "package":
            raise ValueError
    except ValueError as e:
        raise Problem(422, "This is not a metadata.opf that can be read") from e
    return data


class Uploads:
    def __init__(self, store, folders, free=lambda folder: shutil.disk_usage(folder).free):
        self.store, self.folders, self.free = store, folders, free
        self.locks, self.lock, self.finishing = {}, threading.RLock(), threading.Lock()
        self.asking = threading.Lock()
        self.done = {}      # answers that may have been lost on the way
        self.asked = {}     # by library: when its folder was last looked at, whether that is over, and what came out
        self.where = {}     # the library of each upload since the start, to tell one that is away from one that is gone

    def open(self):
        self.tidy()

    def _root(self, one):
        return self.folders.root(one["folder"])

    def _lost(self, one):
        """The folder is empty, but should not be."""
        return not any(self._root(one).iterdir()) and bool(one["comics"])

    def _mark(self, root):
        try:
            (root / MARKER).touch()
        except OSError as e:
            print(f"cannot write to {root}: {e}", flush=True)

    def problem(self, one):
        """Why nothing can be uploaded to this library now, for the admin. None if all is well.

        A folder that does not answer is asked once, and must not hold up the rest of the app."""
        with self.asking:
            asked = self.asked.get(one["id"])
            if not asked or asked[1].is_set():
                asked = self.asked[one["id"]] = time.monotonic(), threading.Event(), []
                threading.Thread(target=self._ask, args=(one, *asked[1:]), daemon=True).start()
        began, over, found = asked
        if over.wait(max(0, began + PATIENCE - time.monotonic())):
            return found[0]
        return "The folder of this library does not answer, so nothing can be uploaded to it"

    def _ask(self, one, over, found):
        try:
            found.append(self._look(one))
        except Exception as e:
            print(f"cannot look at the folder of {one['name']}: {e}", flush=True)
            found.append("The folder of this library cannot be read, so nothing can be uploaded")
        over.set()

    def _look(self, one):
        root = self._root(one)
        try:
            if not root.is_dir():
                return "The folder of this library is not there"
            if not os.access(root, os.W_OK | os.X_OK):
                return "The app may only read the folder of this library. To upload to it, mount it without :ro (Read/Write on Unraid), " \
                       "writable for the user the container runs as"
            if self._lost(one):
                return "The folder of this library is empty, so nothing can be uploaded. Is it mounted? " \
                       "If you emptied it yourself, put any file in it"
        except OSError:
            return "The folder of this library cannot be read, so nothing can be uploaded"
        return None

    @staticmethod
    def may(user):
        """Whether they have the right to it, in the libraries they have."""
        return user["id"] == ADMIN or bool(user["upload"])

    def library(self, user, key):
        """The library with this id, if they may upload to it. It can still have a problem."""
        one = next((one for one in self.store.libraries(user) if one["id"] == key), None) if self.may(user) else None
        if not one:
            raise Problem(403, "You cannot upload comics to this library. Ask the admin")
        return one

    def says(self, user, one):
        """What to tell this user about a problem with the library, or None."""
        problem = self.problem(one)
        return problem if not problem or user["id"] == ADMIN else "Nothing can be uploaded to this library now. Ask the admin"

    def _ready(self, user, one):
        if problem := self.says(user, one):         # it can be over in a moment
            raise Problem(503, problem)
        return self._root(one)

    @staticmethod
    def _about(pieces, key):
        if not KEY.fullmatch(key):
            return None
        try:
            return json.loads((pieces / f"{key}.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def _usable(self):
        """The libraries whose folder can be used now. Also removed ones: something can be left there."""
        return [one for one in self.store.libraries(removed=True) if not self.problem(one)]

    def _unfinished(self):
        """Every unfinished upload, as (folder of its pieces, key, about, received, when last touched)."""
        for one in self._usable():
            pieces = self._root(one) / PIECES
            try:
                files = list(pieces.glob("*.json"))
            except OSError:
                continue
            for file in files:
                about = self._about(pieces, file.stem)
                try:
                    stat = file.with_suffix(".part").stat()
                except OSError:
                    continue
                if about:
                    yield pieces, file.stem, about, stat.st_size, stat.st_mtime

    def _drop(self, pieces, key):
        with self.lock:
            for kind in KINDS:
                (pieces / f"{key}.{kind}").unlink(missing_ok=True)
            self._leave(pieces)

    @staticmethod
    def _leave(pieces):
        try:
            pieces.rmdir()
        except OSError:     # not empty, or not there
            pass

    def tidy(self, now=None):
        """Remove what was left a day ago."""
        now = now or time.time()
        with self.lock:
            for one in self._usable():
                pieces = self._root(one) / PIECES
                try:
                    files = list(pieces.iterdir())
                except OSError:
                    continue
                for file in files:
                    try:
                        part = file.with_suffix(".part")
                        if KEY.fullmatch(file.stem) and file.suffix[1:] in KINDS \
                                and now - (part if part.exists() else file).stat().st_mtime > LEFT:
                            file.unlink()
                    except OSError:
                        pass
                self._leave(pieces)

    def start(self, user, library, name, size, details=None):
        """With `details` it gets a folder of its own: `values` of its fields, and which are only `guessed`."""
        root = self._ready(user, self.library(user, library))
        name = clean_name(name)
        if not 0 < size <= MAX_BYTES:
            raise Problem(422, "This file is empty" if size < 1 else "This file is larger than 4 GB")
        with self.lock:
            self.tidy()
            mine = sorted((u for u in self._unfinished() if u[2]["user"] == user["id"]), key=lambda u: u[4])
            while len(mine) >= MOST:
                if time.time() - mine[0][4] < STALE:
                    raise Problem(429, "Too many uploads at once. Wait until the others are done")
                self._drop(*mine.pop(0)[:2])
            key, pieces = uuid.uuid4().hex, root / PIECES
            try:
                disk = root.stat().st_dev       # libraries can share it
                waiting = sum(about["size"] - received for at, _, about, received, touched in self._unfinished()
                              if time.time() - touched < STALE and at.stat().st_dev == disk)
                if self.free(root) - waiting - size < KEEP_FREE:
                    raise Problem(507, FULL)
                pieces.mkdir(exist_ok=True)
                self._mark(root)
                (pieces / f"{key}.part").touch(exist_ok=False)
                (pieces / f"{key}.json").write_text(json.dumps({"user": user["id"], "name": name, "size": size, "details": details}), "utf-8")
            except OSError as e:
                raise self._cannot(e) from e
            self.where[key] = library
        return key

    @staticmethod
    def _cannot(error):
        print(f"upload: {error}", flush=True)
        return Problem(507, FULL) if error.errno in (errno.ENOSPC, errno.EDQUOT) else Problem(503, "The folder for this upload cannot be used now")

    def _mine(self, user, key):
        """The library, its folder and what is known about this upload, if it is theirs and can go on."""
        known = self.where.get(key)
        for one in self.store.libraries():
            if not known and self.problem(one):
                continue
            if known in (None, one["id"]) and (about := self._about(self._root(one) / PIECES, key)):
                if about["user"] != user["id"]:
                    break
                one = self.library(user, one["id"])
                return one["id"], self._ready(user, one), about
            if known == one["id"]:
                self._ready(user, self.library(user, known))       # its folder may be away for a moment
        raise Problem(404, GONE)

    def _lock(self, key):
        with self.lock:
            return self.locks.setdefault(key, threading.Lock())

    def _forget(self, key):
        with self.lock:
            self.locks.pop(key, None)
            self.where.pop(key, None)

    def piece(self, user, key, at, data):
        """Returns how much is there. A piece that does not follow on that is not used."""
        _, root, about = self._mine(user, key)
        file = root / PIECES / f"{key}.part"
        with self._lock(key):
            try:
                there = file.stat().st_size
                if at != there:
                    return there
                if there + len(data) > about["size"]:
                    raise Problem(422, "This file is larger than it was said to be")
                if self.free(root) - len(data) < KEEP_FREE:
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

    def beside(self, user, key, name, data):
        """Take a cover or metadata.opf, to go in the folder of this comic."""
        if name not in BESIDE:
            raise Problem(404, "Only a cover.jpg and a metadata.opf can go with a comic")
        _, root, about = self._mine(user, key)
        if not about.get("details"):
            raise Problem(409, "This comic gets no folder of its own, so nothing can go beside it")
        try:
            data = picture(data) if name == "cover.jpg" else _details(data)
        except ArchiveError as e:
            raise Problem(422, str(e)) from e
        pieces = root / PIECES
        with self._lock(key):
            if not (pieces / f"{key}.json").exists():
                raise Problem(404, GONE)
            file = pieces / f"{key}.{BESIDE[name][0]}"
            try:
                if self.free(root) - len(data) < KEEP_FREE:
                    raise Problem(507, FULL)
                file.write_bytes(data)
            except OSError as e:
                file.unlink(missing_ok=True)
                raise self._cannot(e) from e

    def cancel(self, user, key):
        _, root, _ = self._mine(user, key)
        with self._lock(key):
            self._drop(root / PIECES, key)
        self._forget(key)

    def finish(self, user, key):
        """Returns the name and the id of the comic, and whether it was there before. The id is None if hidden from them."""
        who = key, user["id"]
        if who in self.done:
            return self.done[who]
        library, root, about = self._mine(user, key)
        with self._lock(key):
            if who in self.done:
                return self.done[who]
            try:
                answer = self._finish(user, key, library, root, about)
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

    def _finish(self, user, key, library, root, about):
        pieces = root / PIECES
        file = pieces / f"{key}.part"
        if file.stat().st_size != about["size"]:
            raise Problem(409, "Part of this file is still missing")
        mark = fingerprint(file, about["size"])
        try:
            epub = what(self.store, file, mark)
            if epub["kind"] == "book":
                if not epub["chapters"]:
                    raise ArchiveError("no chapters")
            elif epub["kind"] == "comic":
                pages = list_pages(file)
                if not pages:
                    raise ArchiveError("no pages")
                decode(read_page(file, pages[0]))
        except ArchiveError as e:
            print(f"upload refused: {about['name']}: {e}", flush=True)
            self._drop(pieces, key)
            raise Problem(422, "This file does not open as a comic. It may be damaged or have a password") from e
        if about["name"].endswith(".epub") != epub["epub"]:
            self._drop(pieces, key)
            raise Problem(422, "This file is not what its name says. Give it the ending .epub if it is an EPUB, else .cbz or .cbr")
        if epub["kind"] == "locked":
            self._drop(pieces, key)
            raise Problem(422, LOCKED)
        if epub["kind"] == "book" and not self._books(library):
            self._drop(pieces, key)
            raise Problem(422, "This is a book, and this library takes only comics" + (
                ". To add it, switch on Include books in Settings, Libraries" if user["id"] == ADMIN else ""))
        with self.finishing:
            if same := self._same(user, about["size"], mark):
                self._drop(pieces, key)
                return {"name": about["name"], "id": same, "known": True}
            with self.store.db() as db:
                before = {r["id"] for r in db.execute("SELECT id FROM comics WHERE library=? AND size=? AND fingerprint=?",
                                                      (library, about["size"], mark))}
            details, made, sums = about.get("details"), [], {}
            try:
                if details:
                    known = told(self.store, file, mark, pieces / f"{key}.opf")
                    folder = self._folder(root, {field: value if field not in details["guessed"] or unknown(known, field) else known[SCANNED.get(field, field)]
                                                 for field, value in details["values"].items()}, made)
                    sums = self._bring(pieces, key, folder)
                    self._link(file, folder / about["name"])
                    name = (folder / about["name"]).relative_to(root).as_posix()
                else:
                    name = self._name(file, root, about["name"])
                try:
                    if details:
                        comic = add(self.store, self.folders, library, name, user, before, sent={**details, "beside": sums})
                    else:
                        comic = add(self.store, self.folders, library, name, user, before, named=about["name"])
                except BaseException:       # it can be finished again, without a second copy
                    self._take_back(file, root / name, (about["size"], mark))
                    raise
            except BaseException:
                self._unmake(made)
                raise
            self._drop(pieces, key)
        # "Name (2)" would tell them that there is another, which they may not see
        return {"name": name if user["id"] == ADMIN and not details else about["name"], "id": comic if self.store.seen(user, comic) else None, "known": False,
                "place": self._shown(folder, root, user) if details else None}

    def _books(self, library):
        return any(one["id"] == library and one["books"] for one in self.store.libraries())

    @staticmethod
    def _shown(folder, root, user):
        """The folder it went to. "Title (2)" only for the admin, as above."""
        place = folder.relative_to(root).as_posix() + "/"
        return place if user["id"] == ADMIN else re.sub(r" \(\d+\)/$", "/", place)

    @staticmethod
    def _folder(root, values, made):
        """A new folder for a comic: Author/Series/Title, or "Title (2)" if there is one. Notes in `made` what it makes."""
        folder = root
        for part in filter(None, (_clean(", ".join(values["authors"])), _clean(values["series"]))):
            parent, n = folder, 1
            folder = parent / part
            while ignored(root, folder):        # scans would not see it there
                n += 1
                folder = parent / f"{part} ({n})"
            try:
                folder.mkdir()
                made.append(folder)
            except FileExistsError:     # scans follow no links
                if not folder.is_dir() or folder.is_symlink() or not folder.resolve().is_relative_to(root.resolve()):      # nor out of the library
                    raise Problem(409, f"{part} in this library is not a folder that can be used") from None
        title, n = _clean(values["title"]) or "Comic", 1
        while True:
            own = folder / (title if n == 1 else f"{title} ({n})")
            try:
                own.mkdir()
                made.append(own)
                return own
            except FileExistsError:
                n += 1

    @staticmethod
    def _bring(pieces, key, folder):
        """Copy what was sent beside the comic to its new folder. Returns the sum of each."""
        sums = {}
        for name, (kind, _) in BESIDE.items():
            try:
                data = (pieces / f"{key}.{kind}").read_bytes()
            except FileNotFoundError:
                continue
            with open(folder / name, "xb") as f:
                f.write(data)
            sums[name] = hashlib.sha256(data).hexdigest()
        return sums

    @staticmethod
    def _unmake(made):
        """Remove the folders that were just made, the comic's own one last in the list."""
        for folder in reversed(made):
            try:
                if folder is made[-1]:
                    for name in BESIDE:
                        (folder / name).unlink(missing_ok=True)
                folder.rmdir()
            except OSError:     # someone else uses it by now
                return

    def _clear(self, comic):
        """After a comic was deleted: what was uploaded beside it, if that is all there is, and folders that are empty then."""
        root, folder = self._root(comic), self.folders.path(comic).parent
        with self.store.db() as db:
            sums = dict(db.execute("SELECT name, sum FROM beside WHERE comic_id=?", (comic["id"],)).fetchall())
        try:
            if folder != root and all(p.name in sums or p.is_dir() for p in folder.iterdir()):      # its title can be a series too
                for name, known in sums.items():
                    file = folder / name
                    if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == known:
                        file.unlink()
            while folder != root:
                folder.rmdir()
                folder = folder.parent
        except OSError:     # not empty, or not there
            pass

    def _same(self, user, size, mark):
        """This very file, if it is in a library where the user can see it."""
        allowed, values = rule(user)
        with self.store.db() as db:
            rows = db.execute("SELECT c.id, c.path, l.folder FROM comics c JOIN libraries l ON l.id=c.library "
                              f"WHERE c.missing=0 AND c.size=? AND c.fingerprint=? AND {allowed}", (size, mark, *values)).fetchall()
        return next((r["id"] for r in rows if self.folders.path(r).exists()), None)

    @staticmethod
    def _take_back(file, target, same):
        """Undo `_link`, unless someone put another file there meanwhile."""
        try:
            if file.exists():       # two names of one file: a rename would leave both
                if os.path.samefile(file, target):
                    target.unlink()
            elif same == (size := target.stat().st_size, fingerprint(target, size)):
                os.replace(target, file)
        except FileNotFoundError:
            pass

    def _name(self, file, root, wanted):
        """Give the finished file its name, or the next free one."""
        stem, _, kind = wanted.rpartition(".")
        n = 1
        while True:
            name = wanted if n == 1 else f"{stem} ({n}).{kind}"
            try:
                self._link(file, root / name)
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
        """Delete a comic's file for good: only one that was uploaded, and is still the same file."""
        file = self.folders.path(comic)
        try:
            if not file.exists():
                if not self.folders.there(comic["folder"]):
                    raise Problem(409, "The folder of this library is not there now, so nothing was deleted")
            else:
                stat = file.stat()
                if comic["missing"] or (comic["size"], comic["mtime"], comic["fingerprint"]) != (
                        stat.st_size, int(stat.st_mtime), fingerprint(file, stat.st_size)):
                    raise Problem(409, "This file is not the one that was uploaded, so it was not deleted")
            file.unlink(missing_ok=True)
        except OSError as e:
            print(f"cannot delete {comic['path']}: {e}", flush=True)
            raise Problem(409, "The file could not be deleted. It may be in use; try again in a moment") from e
        with self.finishing:        # not while an upload makes its folder there
            self._clear(comic)
        self.store.delete_comic(comic["id"])
