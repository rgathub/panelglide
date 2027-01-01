"""Page images, resized for the screen and cached."""
import hashlib
import io
import logging
import os
import threading
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageOps

from . import epub
from .archive import LARGE, ArchiveError, TooLarge, decode, list_pages, read_page, shape, why
from .busy import BUSY, ONLY_KEPT, Busy, NotKept, Turns

log = logging.getLogger(__name__)

WIDTHS = (400, 800, 1200, 1600, 2400, 3200)
COVER_WIDTHS = (200, 400, 800)
MAX_COVER_BYTES = 50_000_000
PICTURE_WIDTH = 1600
TOO_LARGE = f"This picture has more than {LARGE // 1_000_000} megapixels. Choose a smaller one"


DECODING = Turns(2, 20, 4)       # a large one takes some hundred MB
AGAIN, AT_LEAST = 600, 30       # seconds until what could not be read is tried again: twenty times as long as it took, within these
LISTS, WAITING = 12, 6       # comics whose files are listed at the same time, and how many wait for that
SLOTS, FOR_ONE, PATIENCE = 4, 3, 20      # pages made at the same time, those of one comic, and how many seconds others wait
LARGE_ONES = Turns(1, 60, 3)     # very large pages, which take 7 to 12 MB for each megapixel, and some seconds. Those that wait have read nothing yet


def small(read, most):
    """The file of a page, or None if it is a very large one, to be read and decoded in a turn of LARGE_ONES. `read` gets how many pixels are allowed."""
    try:
        page = read(min(most, LARGE))
    except TooLarge:
        if most <= LARGE:
            raise
        return None
    width, height = shape(page)
    return None if LARGE < width * height <= most else page


def picture(data):
    """A picture someone chose as a cover, as a JPEG the right way up."""
    with DECODING.turn():
        return _picture(data)


def _picture(data):
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as im:
            if im.width * im.height > LARGE:
                raise ArchiveError(TOO_LARGE)
            im = ImageOps.exif_transpose(im).convert("RGBA")
    except ArchiveError:
        raise
    except Exception as e:
        raise ArchiveError("This is not a JPEG, PNG or WebP picture that can be read") from e
    im.thumbnail((PICTURE_WIDTH, 2 * PICTURE_WIDTH), Image.LANCZOS)
    out = io.BytesIO()
    Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


class _Failed:
    """What could not be read lately, and why. A try can take minutes. One that failed at once, such as on a share with a hiccup, is soon tried again."""

    def __init__(self, most=10_000):
        self.most, self.known, self.lock = most, {}, threading.Lock()

    def why(self, key):
        """Nothing if it may be tried again."""
        found = self.known.get(key)
        return found[1] if found and found[0] > time.monotonic() else None

    def check(self, key):
        if (reason := self.why(key)) is not None:
            raise ArchiveError(reason)

    def add(self, key, error, path, began):
        now = time.monotonic()
        with self.lock:
            self.known.pop(key, None)
            self.known[key] = now + min(AGAIN, max(AT_LEAST, 20 * (now - began))), why(error, path)      # the file can be elsewhere by then
            while len(self.known) > self.most:
                del self.known[next(iter(self.known))]


class _Lists:
    """The pages of comics. Each comic is opened by one at a time: the others get what that one found."""

    def __init__(self, most=256):
        self.most, self.known, self.failed = most, {}, _Failed()
        self.turn, self.doing, self.waiting = threading.Condition(), set(), 0

    def _found(self, key):
        if (found := self.known.pop(key, None)) is not None:
            self.known[key] = found     # the last one used goes last
        else:
            self.failed.check(key)
        return found

    def get(self, key, patient):
        with self.turn:
            if (found := self._found(key)) is not None:
                return found
            if ONLY_KEPT.get():
                raise NotKept
            if key in self.doing or len(self.doing) >= LISTS:
                self._wait(key, patient)
                if (found := self._found(key)) is not None:
                    return found
            self.doing.add(key)
        began, found = time.monotonic(), None
        try:
            found = tuple(list_pages(key[0]))
        except ArchiveError as e:
            self.failed.add(key, e, key[0], began)
            raise
        finally:
            with self.turn:
                if found is not None:
                    self.known[key] = found
                    while len(self.known) > self.most:
                        del self.known[next(iter(self.known))]
                self.doing.discard(key)
                self.turn.notify_all()
        return found

    def _ready(self, key):
        return key not in self.doing and (len(self.doing) < LISTS or key in self.known or self.failed.why(key) is not None)

    def _wait(self, key, patient):
        if not patient and self.waiting >= WAITING:
            raise Busy(BUSY)
        self.waiting += not patient
        try:
            if not self.turn.wait_for(lambda: self._ready(key), None if patient else PATIENCE):
                raise Busy(BUSY)
        finally:
            self.waiting -= not patient


_lists = _Lists()


def page_names(path, comic, patient=False):
    """`patient` is for counting the pages of many, which waits as long as it takes."""
    return _lists.get((str(path), comic["size"], comic["mtime"]), patient)


class PageCache:
    """The names have the id of the comic: another file can be made to have the same fingerprint, and its pages are not those of this one."""

    def __init__(self, folder, limit, largest=lambda: LARGE):
        """`largest` tells how many pixels a page may have."""
        self.folder, self.limit, self.largest = Path(folder), limit, largest
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.turn, self.doing = threading.Condition(), Counter()      # a burst of page requests must not exhaust memory
        self.failed = _Failed()
        for leftover in self.folder.glob("*.tmp"):
            leftover.unlink(missing_ok=True)
        self.size = sum(f.stat().st_size for f in self.folder.iterdir())

    def get(self, path, comic, number, width):
        """JPEG bytes for a page number, at the nearest offered width at or above the one asked for."""
        return self._page(f"{comic['id']}-{comic['fingerprint'][:32]}-{number}", WIDTHS, width, path, comic, number)

    def _page(self, name, widths, width, path, comic, number):
        """The file is opened only if this one is not in the cache."""
        if number >= 0 and (data := self._kept(name, widths, width)):
            return data
        names = page_names(path, comic)
        if not 0 <= number < len(names):
            raise IndexError(number)
        return self._cached(name, widths, width, lambda pixels: read_page(path, names[number], pixels), path)

    def cover(self, path, comic, width, found=False, own=None):
        """The own picture in the file `own`, or the page chosen as the cover. Without one, or with `found`, the cover.jpg beside the comic or its first page."""
        if own and not found:
            try:
                return self._cached(f"{own.stem}-own", COVER_WIDTHS, width, lambda _: own.read_bytes())
            except (ArchiveError, OSError):
                pass
        if comic["cover_page"] is not None and comic["kind"] == "comic" and not found:
            try:
                return self._page(f"{comic['id']}-{comic['fingerprint'][:32]}-cover-{comic['cover_page']}", COVER_WIDTHS, width, path, comic, comic["cover_page"])
            except (ArchiveError, OSError, IndexError):
                pass
        file = Path(path).with_name("cover.jpg")
        try:
            stat = file.stat()
            if stat.st_size <= MAX_COVER_BYTES:
                return self._cached(f"{comic['id']}-cover-{stat.st_mtime_ns}-{stat.st_size}", COVER_WIDTHS, width,
                                    lambda _: file.read_bytes())
        except (ArchiveError, OSError):
            pass
        if comic["kind"] == "book":
            return self._cached(f"{comic['id']}-{comic['fingerprint'][:32]}-book", COVER_WIDTHS, width, lambda _: epub.cover(path), path)
        try:
            return self._page(f"{comic['id']}-{comic['fingerprint'][:32]}-cover", COVER_WIDTHS, width, path, comic, 0)
        except IndexError:
            raise ArchiveError("no pages") from None

    def beside(self, path, comic, file):
        """A small one of a picture in the folder of the comic, as `files` lists it."""
        if file["size"] > MAX_COVER_BYTES:
            raise ArchiveError("this picture is too large")
        name = hashlib.sha256(f"{comic['id']}/{file['name']}/{file['size']}/{file['modified']}".encode()).hexdigest()[:32]
        return self._cached(f"{name}-beside", COVER_WIDTHS, COVER_WIDTHS[0], lambda _: path.read_bytes())

    @contextmanager
    def _slot(self, comic):
        """One comic does not get all of them, as its pages can be slow to unpack."""
        with self.turn:
            if not self.turn.wait_for(lambda: self.doing.total() < SLOTS and self.doing[comic] < FOR_ONE, PATIENCE):
                raise Busy(BUSY)
            self.doing[comic] += 1
        try:
            yield
        finally:
            with self.turn:
                self.doing[comic] -= 1
                self.doing += Counter()     # without those at 0
                self.turn.notify_all()

    def _file(self, name, widths, width):
        width = next((w for w in widths if w >= width), widths[-1])
        return self.folder / f"{name}-{width}.jpg", width

    def _kept(self, name, widths, width):
        file, _ = self._file(name, widths, width)
        try:
            data = file.read_bytes()
            os.utime(file)
            return data
        except OSError:
            return None

    def _cached(self, name, widths, width, read, path=""):
        if data := self._kept(name, widths, width):
            return data
        file, width = self._file(name, widths, width)
        most = self.largest()
        failed = name, most     # with another limit it may be read
        self.failed.check(failed)
        if ONLY_KEPT.get():
            raise NotKept
        with self._slot(name.partition("-")[0]), self._noted(failed, path):
            page = small(read, most)
            data = page and self._jpeg(page, most, width)
        if data is None:        # waits without a slot, so that other pages go on
            with LARGE_ONES.turn():
                if data := self._kept(name, widths, width):
                    return data
                with self._noted(failed, path):
                    data = self._jpeg(read(most), most, width)
        self._save(file, data)
        return data

    @contextmanager
    def _noted(self, key, path):
        """What cannot be read is not tried again at once."""
        self.failed.check(key)
        began = time.monotonic()
        try:
            yield
        except ArchiveError as e:
            self.failed.add(key, e, path, began)
            raise

    @staticmethod
    def _jpeg(page, most, width):
        im = Image.fromarray(decode(page, most))
        if im.width > width:
            im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=88)
        return out.getvalue()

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
