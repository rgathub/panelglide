"""The files of a comic in its folder, and deleting those that only support it. Never a comic, nor what could be a book."""
import logging
import os
import stat
from pathlib import PurePath

from .details import hold, look_again
from .scan import described, without_opf
from .uploads import Problem

log = logging.getLogger(__name__)

COMICS = (".cbz", ".cbr")
BOOKS = (".cb7", ".cba", ".cbc", ".cbt", ".pdf", ".epub", ".kepub", ".mobi", ".azw", ".azw1", ".azw3", ".azw4", ".azw8", ".kfx", ".prc", ".pdb",
         ".lit", ".lrf", ".djv", ".djvu", ".fb2", ".fbz", ".doc", ".docx", ".odt", ".rtf", ".htmlz", ".txtz")
BACKUP = ".original_"       # what Calibre calls the book as it was before a conversion
# Only these can be deleted. A list of what cannot be would always miss some kind of book
SUPPORTING = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".bmp", ".tif", ".tiff", ".opf", ".xml", ".json", ".nfo", ".txt", ".md", ".url",
              ".sfv", ".md5", ".sha1", ".sha256", ".log", ".bak", ".tmp")
PICTURES = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".bmp", ".tif", ".tiff")      # those that can be shown
LEFTOVERS = ("thumbs.db", "desktop.ini")        # of Windows
ORDER = ("comic", "book", "unknown", "other")


def _kind(name, stem):
    """`stem` is the name of the comic: a text called the same can be the book."""
    name = PurePath(name)
    ending = name.suffix.lower()
    if ending in COMICS:
        return "comic"
    if ending in BOOKS or ending.startswith(BACKUP) or ending == ".txt" and name.stem == stem:
        return "book"
    return "other" if ending in SUPPORTING or name.name.lower() in LEFTOVERS else "unknown"


def _found(store, folders, comic):
    """The files, by name, and whether other comics share the folder. Then only those that are named like this one."""
    root, path = folders.root(comic["folder"]), folders.path(comic)
    # A folder that became a link leads elsewhere, maybe out of the mount
    if os.path.normcase(path.parent.resolve(strict=True)) != os.path.normcase(root.resolve(strict=True) / PurePath(comic["path"]).parent):
        raise OSError("the folder is a link")
    files, shared = {}, path.parent == root
    with store.db() as db:      # an EPUB of the same name can be a book of its own
        listed = {r[0] for r in db.execute("SELECT path FROM comics WHERE library=? AND missing=0 AND id<>? AND path LIKE '%.epub'", (comic["library"], comic["id"]))}
    with os.scandir(path.parent) as entries:
        for e in entries:
            kind = "comic" if e.name == path.name else _kind(e.name, path.stem)
            if e.name.lower().endswith(".epub") and PurePath(comic["path"]).with_name(e.name).as_posix() in listed:     # it has a page of its own, or is hidden from this user
                shared = True
                continue
            if e.name.lower().endswith(".epub") and PurePath(e.name).stem != path.stem:     # it can have a page of its own too
                shared = True
            if kind == "comic" and e.name != path.name:     # it has a page of its own, or is hidden from this user
                shared = shared or not e.is_dir()
                continue
            try:
                e.name.encode()     # or it could not be shown, nor asked for
                about = (path.parent / e.name).lstat()      # on Windows an entry can be out of date
            except (UnicodeEncodeError, FileNotFoundError):
                continue
            if stat.S_ISREG(about.st_mode) and not e.name.startswith("."):
                files[e.name] = {"name": e.name, "kind": kind, "size": about.st_size, "modified": about.st_mtime_ns // 1_000_000,
                                 "picture": e.name.lower().endswith(PICTURES)}
    if shared:
        files = {name: f for name, f in files.items() if PurePath(name).stem == path.stem}
    return files, shared


def files(store, folders, comic):
    folder = folders.path(comic).parent
    try:
        found, shared = _found(store, folders, comic)
    except OSError as e:
        raise Problem(409, "The folder of this comic is not there now") from e
    return {"folder": PurePath(comic["path"]).parent.as_posix().removeprefix("."), "shared": shared,
            "files": sorted(found.values(), key=lambda f: (ORDER.index(f["kind"]), f["name"].casefold())),
            "problem": None if os.access(folder, os.W_OK | os.X_OK) else "The app may only read this folder, so nothing in it can be deleted"}


def picture(store, folders, comic, name):
    """The path of a listed picture, and the file as it was listed."""
    try:
        file = _found(store, folders, comic)[0].get(name)
    except OSError as e:
        raise Problem(409, "The folder of this comic is not there now") from e
    if not file or not file["picture"]:
        raise Problem(404, "This picture is not there")
    return folders.path(comic).with_name(name), file


def _is(file, name):
    """Whether this is the file that a scan reads as `name`: capitals can matter or not."""
    try:
        return file.name.lower() == name and file.samefile(file.with_name(name))
    except OSError:
        return False


def delete(store, folders, comic, name, size, modified):
    """Delete a supporting file for good, if it is still the one that was shown. The comic keeps the details that were in it."""
    try:
        file = _found(store, folders, comic)[0].get(name)
        if not file:
            raise Problem(404, "This file is not there any more")
        if file["kind"] != "other":
            raise Problem(409, "Only supporting files can be deleted here, not the comic or what could be a book")
        if (file["size"], file["modified"]) != (size, modified):
            raise Problem(409, "This file has changed since the list was opened, so it was not deleted")
        target = folders.path(comic).with_name(name)
        cover, path, opf = _is(target, "cover.jpg"), folders.path(comic), _is(target, "metadata.opf")
        entries = (described(store, path, comic["path"], comic["fingerprint"]), without_opf(store, path, comic)) if opf else None
        with store.db() as db:      # both or neither
            db.execute("BEGIN IMMEDIATE")
            if entries:
                hold(db, comic["id"], *entries)
            if cover:
                db.execute("UPDATE comics SET cover=0 WHERE id=?", (comic["id"],))
            if entries or cover:
                look_again(db, comic["id"])
            target.unlink()
    except FileNotFoundError as e:
        raise Problem(404, "This file is not there any more") from e
    except OSError as e:
        log.error("cannot delete %s beside %s: %s", name, comic["path"], e)
        raise Problem(409, "The file could not be deleted. It may be in use, or the app may only read this folder") from e
