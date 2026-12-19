"""Page images, resized for the screen and cached."""
import io
import os
import threading
import uuid
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .archive import decode, list_pages, read_page

WIDTHS = (400, 800, 1200, 1600, 2400, 3200)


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
        width = next((w for w in WIDTHS if w >= width), WIDTHS[-1])
        file = self.folder / f"{comic['fingerprint'][:32]}-{number}-{width}.jpg"
        try:
            data = file.read_bytes()
            os.utime(file)
            return data
        except OSError:
            pass
        with self.slots:
            im = Image.fromarray(decode(read_page(path, names[number])))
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
