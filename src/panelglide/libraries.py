"""Where the libraries are. Only folders that were given to the container can become one."""
from pathlib import Path

UPLOADS = "/uploads"        # stored as the folder of the library for uploads. Other folders are names, without a slash
MARKER = ".panelglide"      # in that folder, to tell an empty one from one that is not mounted
MAIN = "main"       # the library at PANELGLIDE_LIBRARY. Its folder is stored empty, because the setting decides


class Folders:
    def __init__(self, main, more=None, uploads=None):
        self.main, self.more = Path(main), Path(more) if more else None
        self.uploads = Path(uploads) if uploads else None

    @classmethod
    def of(cls, value):
        return value if isinstance(value, cls) else cls(value)

    def root(self, folder):
        """`folder` as it is stored: empty for the main one, else a name inside the folder with more libraries."""
        if not folder:
            return self.main
        if folder == UPLOADS:
            return self.uploads or Path("/nowhere")
        return self.more / folder if self.more else Path("/nowhere")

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
        """Stored names of the folders that could be added, without those in `used`."""
        found = [""] if self.main.is_dir() else []
        try:
            found += sorted(f.name for f in self.more.iterdir() if f.is_dir() and not f.name.startswith(".")
                            and not self._overlaps(f)) if self.more else []
        except OSError:
            pass
        if self.uploads and self.uploads.is_dir():
            found.append(UPLOADS)
        return [f for f in found if f not in used]

    def _overlaps(self, folder):
        a, b = folder.resolve(), self.main.resolve()
        return a == b or a in b.parents or b in a.parents
