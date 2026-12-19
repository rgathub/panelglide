"""Page images, resized for the screen and cached."""
import io
import os
import threading
import uuid
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .archive import ArchiveError, decode, list_pages, read_page

WIDTHS = (400, 800, 1200, 1600, 2400, 3200)
COVER_WIDTHS = (200, 400, 800)
MAX_COVER_BYTES = 50_000_000


@lru_cache(maxsize=256)
def _names(path, size, mtime):
    return tuple(list_pages(path))


def page_names(path, comic):
    return _names(str(path), comic["size"], comic["mtime"])


class PageCache:
    def __init__(self, folder, limit):
        self.folder, self.limit = Path(folder), limit
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(4)  # a burst of page requests must not exhaust memory
        for leftover in self.folder.glob("*.tmp"):
            leftover.unlink(missing_ok=True)
        self.size = sum(f.stat().st_size for f in self.folder.iterdir())

    def get(self, path, comic, number, width):
        """JPEG bytes for a page number, at the nearest offered width at or above the one asked for."""
        names = page_names(path, comic)
        if not 0 <= number < len(names):
            raise IndexError(number)
        return self._cached(f"{comic['fingerprint'][:32]}-{number}", WIDTHS, width,
                            lambda: read_page(path, names[number]))

    def cover(self, path, comic, width, found=False):
        """The page chosen as the cover. Without one, or with `found`, the cover.jpg beside the comic or its first page."""
        if comic["cover_page"] is not None and not found:
            try:
                name = page_names(path, comic)[comic["cover_page"]]
                return self._cached(f"{comic['fingerprint'][:32]}-cover-{comic['cover_page']}", COVER_WIDTHS, width,
                                    lambda: read_page(path, name))
            except (ArchiveError, OSError, IndexError):
                pass
        file = Path(path).with_name("cover.jpg")
        try:
            stat = file.stat()
            if stat.st_size <= MAX_COVER_BYTES:
                return self._cached(f"{comic['id']}-cover-{stat.st_mtime_ns}-{stat.st_size}", COVER_WIDTHS, width,
                                    file.read_bytes)
        except (ArchiveError, OSError):
            pass
        names = page_names(path, comic)
        if not names:
            raise ArchiveError("no pages")
        return self._cached(f"{comic['fingerprint'][:32]}-cover", COVER_WIDTHS, width,
                            lambda: read_page(path, names[0]))

    def _cached(self, name, widths, width, read):
        width = next((w for w in widths if w >= width), widths[-1])
        file = self.folder / f"{name}-{width}.jpg"
        try:
            data = file.read_bytes()
            os.utime(file)
            return data
        except OSError:
            pass
        with self.slots:
            im = Image.fromarray(decode(read()))
            if im.width > width:
                im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=88)
        data = out.getvalue()
        self._save(file, data)
        return data

    def _save(self, file, data):
        temporary = self.folder / f"{uuid.uuid4().hex}.tmp"
        try:
            temporary.write_bytes(data)
            os.replace(temporary, file)
        except OSError as e:  # a full disk must not stop reading
            temporary.unlink(missing_ok=True)
            print(f"page not cached: {e}", flush=True)
            return
        with self.lock:
            self.size += len(data)
            if self.size > self.limit:
                self._prune()

    def _prune(self):
        entries = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in self.folder.glob("*.jpg")),
                         key=lambda e: e[0])
        self.size = sum(e[1] for e in entries)
        for _, size, f in entries:
            if self.size <= self.limit * 0.9:
                break
            f.unlink(missing_ok=True)
            self.size -= size
