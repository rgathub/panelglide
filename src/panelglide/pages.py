"""Page images, resized for the screen and cached."""
import hashlib
import io
import logging
import os
import threading
import uuid
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps

from . import epub
from .archive import MAX_PIXELS, ArchiveError, decode, list_pages, read_page

log = logging.getLogger(__name__)

WIDTHS = (400, 800, 1200, 1600, 2400, 3200)
COVER_WIDTHS = (200, 400, 800)
MAX_COVER_BYTES = 50_000_000
PICTURE_WIDTH = 1600
TOO_LARGE = f"This picture has more than {MAX_PIXELS // 1_000_000} megapixels. Choose a smaller one"


DECODING = threading.Semaphore(2)       # a large one takes some hundred MB


def picture(data):
    """A picture someone chose as a cover, as a JPEG the right way up."""
    with DECODING:
        return _picture(data)


def _picture(data):
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as im:
            if im.width * im.height > MAX_PIXELS:
                raise ArchiveError(TOO_LARGE)
            im = ImageOps.exif_transpose(im).convert("RGBA")
    except ArchiveError:
        raise
    except Image.DecompressionBombError as e:
        raise ArchiveError(TOO_LARGE) from e
    except Exception as e:
        raise ArchiveError("This is not a JPEG, PNG or WebP picture that can be read") from e
    im.thumbnail((PICTURE_WIDTH, 2 * PICTURE_WIDTH), Image.LANCZOS)
    out = io.BytesIO()
    Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


@lru_cache(maxsize=256)
def _names(path, size, mtime):
    return tuple(list_pages(path))


def page_names(path, comic):
    return _names(str(path), comic["size"], comic["mtime"])


class PageCache:
    """The names have the id of the comic: another file can be made to have the same fingerprint, and its pages are not those of this one."""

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
        return self._cached(f"{comic['id']}-{comic['fingerprint'][:32]}-{number}", WIDTHS, width,
                            lambda: read_page(path, names[number]))

    def cover(self, path, comic, width, found=False, own=None):
        """The own picture in the file `own`, or the page chosen as the cover. Without one, or with `found`, the cover.jpg beside the comic or its first page."""
        if own and not found:
            try:
                return self._cached(f"{own.stem}-own", COVER_WIDTHS, width, own.read_bytes)
            except (ArchiveError, OSError):
                pass
        if comic["cover_page"] is not None and comic["kind"] == "comic" and not found:
            try:
                name = page_names(path, comic)[comic["cover_page"]]
                return self._cached(f"{comic['id']}-{comic['fingerprint'][:32]}-cover-{comic['cover_page']}", COVER_WIDTHS, width,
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
        if comic["kind"] == "book":
            return self._cached(f"{comic['id']}-{comic['fingerprint'][:32]}-book", COVER_WIDTHS, width, lambda: epub.cover(path))
        names = page_names(path, comic)
        if not names:
            raise ArchiveError("no pages")
        return self._cached(f"{comic['id']}-{comic['fingerprint'][:32]}-cover", COVER_WIDTHS, width,
                            lambda: read_page(path, names[0]))

    def beside(self, path, comic, file):
        """A small one of a picture in the folder of the comic, as `files` lists it."""
        if file["size"] > MAX_COVER_BYTES:
            raise ArchiveError("this picture is too large")
        name = hashlib.sha256(f"{comic['id']}/{file['name']}/{file['size']}/{file['modified']}".encode()).hexdigest()[:32]
        return self._cached(f"{name}-beside", COVER_WIDTHS, COVER_WIDTHS[0], path.read_bytes)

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
            log.warning("page not cached: %s", e)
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
