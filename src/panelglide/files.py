"""The files of a comic in its folder, and deleting those that only support it. Never a comic, nor the book in another format."""
import os
import stat
from pathlib import PurePath

from .uploads import Problem

COMICS = (".cbz", ".cbr")
BOOKS = (".cb7", ".cba", ".cbt", ".pdf", ".epub", ".kepub", ".mobi", ".azw", ".azw1", ".azw3", ".azw4", ".kfx", ".prc", ".pdb", ".lit", ".lrf",
         ".djv", ".djvu", ".fb2", ".fbz", ".doc", ".docx", ".odt", ".rtf")
DETAILS = ("cover.jpg", "metadata.opf")     # what a scan reads
ORDER = ("comic", "book", "other")


def _kind(name):
    ending = PurePath(name).suffix.lower()
    return "comic" if ending in COMICS else "book" if ending in BOOKS else "other"


def _found(folders, comic):
    """The files, by name, and whether other comics share the folder. Then only those that are named like this one."""
    root, path = folders.root(comic["folder"]), folders.path(comic)
    files, shared = {}, path.parent == root
    with os.scandir(path.parent) as entries:
        for e in entries:
            if e.name.startswith(".") or not e.is_file(follow_symlinks=False):
                continue
            try:
                e.name.encode()
            except UnicodeEncodeError:      # it could not be shown, nor asked for
                continue
            kind = _kind(e.name)
            if kind == "comic" and e.name != path.name:     # it has a page of its own, or is hidden from this user
                shared = True
                continue
            about = (path.parent / e.name).lstat()      # on Windows an entry can be out of date
            if stat.S_ISREG(about.st_mode):
                files[e.name] = {"name": e.name, "kind": kind, "size": about.st_size, "modified": about.st_mtime_ns // 1_000_000}
    if shared:
        files = {name: f for name, f in files.items() if PurePath(name).stem == path.stem}
    return files, shared


def files(folders, comic):
    folder = folders.path(comic).parent
    try:
        found, shared = _found(folders, comic)
    except OSError as e:
        raise Problem(409, "The folder of this comic is not there now") from e
    return {"folder": PurePath(comic["path"]).parent.as_posix().removeprefix("."), "shared": shared,
            "files": sorted(found.values(), key=lambda f: (ORDER.index(f["kind"]), f["name"].casefold())),
            "problem": None if os.access(folder, os.W_OK | os.X_OK) else "The app may only read this folder, so nothing in it can be deleted"}


def delete(folders, comic, name, size, modified):
    """Delete a supporting file for good, if it is still the one that was shown. Returns whether a scan reads it."""
    try:
        file = _found(folders, comic)[0].get(name)
        if not file:
            raise Problem(404, "This file is not there any more")
        if file["kind"] != "other":
            raise Problem(409, "Only supporting files can be deleted here, not the comic or a book")
        if (file["size"], file["modified"]) != (size, modified):
            raise Problem(409, "This file has changed since the list was opened, so it was not deleted")
        folders.path(comic).with_name(name).unlink()
    except FileNotFoundError as e:
        raise Problem(404, "This file is not there any more") from e
    except OSError as e:
        print(f"cannot delete {name} beside {comic['path']}: {e}", flush=True)
        raise Problem(409, "The file could not be deleted. It may be in use, or the app may only read this folder") from e
    return name.lower() in DETAILS
