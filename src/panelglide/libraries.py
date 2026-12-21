"""Where the libraries are. Each folder directly in the mount is one; files beside them belong to none."""
from pathlib import Path

MARKER = ".panelglide"      # in that folder, to tell an empty one from one that is not mounted
MAIN = "main"       # the library of the whole mount before version 9. It stays, removed, so its comics can move to the new ones
NOWHERE = Path("/nowhere")      # never made: the folder of a library from before version 9


class Folders:
    def __init__(self, mount):
        self.mount = Path(mount)

    @classmethod
    def of(cls, value):
        return value if isinstance(value, cls) else cls(value)

    def root(self, folder):
        """`folder` as it is stored: the name of a folder in the mount. Never one that leads out of it, through a link."""
        if not folder or any(c in folder for c in "/\\:") or folder.startswith(".") or not self._inside(self.mount / folder):
            return NOWHERE
        return self.mount / folder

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

    def available(self, used):
        """Names of the folders that could be added, without those in `used`."""
        try:
            found = sorted(f.name for f in self.mount.iterdir() if f.is_dir() and not f.name.startswith(".") and self._inside(f))
        except OSError:
            return []
        return [f for f in found if f not in used]
