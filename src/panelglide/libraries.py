"""Where the libraries are. Each folder directly in the mount is one; files beside them belong to none."""
import os
from pathlib import Path

MARKER = ".panelglide"      # in that folder, to tell an empty one from one that is not mounted
MAIN = "main"       # the library of the whole mount before version 9. It stays, removed, so its comics can move to the new ones
NOWHERE = Path("/nowhere")      # never made: the folder of a library from before version 9


class NameTooLong(ValueError):
    pass


def is_text(name):
    """A name in another encoding, such as from an old disk, could not be saved, shown or asked for."""
    try:
        name.encode()
        return True
    except UnicodeEncodeError:
        return False


class Folders:
    def __init__(self, mount):
        self.mount = Path(mount)

    @classmethod
    def of(cls, value):
        return value if isinstance(value, cls) else cls(value)

    @staticmethod
    def _name(folder):
        return bool(folder) and not any(c in folder for c in "/\\:") and not folder.startswith(".")

    def root(self, folder):
        """`folder` as it is stored: the name of a folder in the mount. Never one that leads out of it, through a link."""
        if not self._name(folder) or not self._inside(self.mount / folder):
            return NOWHERE
        return self.mount / folder

    def writable(self):
        """Whether the app may make folders in the mount."""
        return self.mount.is_dir() and os.access(self.mount, os.W_OK | os.X_OK)

    def make(self, folder):
        """Makes a new folder for a library. ValueError for a name that cannot be one, FileExistsError for one that is taken."""
        if not self._name(folder) or folder.strip() != folder:
            raise ValueError(folder)
        if len(folder) > 100 or len(folder.encode()) > 255:       # what Linux takes, in bytes
            raise NameTooLong(folder)
        path = self.mount / folder
        path.mkdir()
        (path / MARKER).touch()     # so that it is not taken for a folder that is not mounted
        return path

    def _inside(self, path):
        try:
            return path.resolve().parent == self.mount.resolve()
        except OSError:
            return False

    def there(self, folder):
        """A folder that is not mounted is missing, or empty."""
        try:
            return any(self.root(folder).iterdir())
        except OSError:
            return False

    def path(self, comic):
        """The file of a comic from `Store.comic`, which comes with its library's folder."""
        return self.root(comic["folder"]) / comic["path"]

    def real(self, comic):
        """Where its file really is, to send it as it is, or None if there is none. Never out of the library, through a link."""
        path, root = os.path.realpath(self.path(comic)), os.path.realpath(self.root(comic["folder"]))
        return path if path.startswith(root + os.sep) and os.path.isfile(path) else None

    def available(self, used):
        """Names of the folders that could be added, without those in `used`."""
        try:
            found = sorted(f.name for f in self.mount.iterdir() if f.is_dir() and not f.name.startswith(".") and is_text(f.name) and self._inside(f))
        except OSError:
            return []
        return [f for f in found if f not in used]
