"""Read-only access to comic pages in ZIP and RAR archives."""
import bz2
import copy
import errno
import io
import lzma
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_PAGE_BYTES = 200 * 1024 * 1024
MAX_DICTIONARY = 128 * 1024 ** 2       # what unpacking LZMA may take. 7-Zip uses 64 MB at its strongest
LARGE = 100_000_000     # pixels of a page, unless the admin allows more. Above it memory matters: Pillow alone takes 4 bytes for each
Image.MAX_IMAGE_PIXELS = None       # Pillow's own limit is 179 million. Whatever opens a picture here has to look at its size itself
PIECE = 1024 ** 2       # of what 7-Zip gives
MAX_LIST = 16 * 1024 ** 2       # of what 7-Zip says about the files in an archive, some hundred bytes for each
MAX_DIRECTORY = 4 * 1024 ** 2      # of the list of files in a ZIP, about a hundred bytes for each. In memory it is many times that
MOST_PAGES = 10_000             # of a comic
MEMORY = 1024 ** 2              # for 7-Zip, in KB. A RAR says itself how much it needs, up to many GB
# For reading several pages at once: bytes of a page, KB for 7-Zip, and seconds. Few pages need more, and of those one is read at a time
LIGHT_FILE, LIGHT_MEMORY, LIGHT_SECONDS = 50 * 1024 ** 2, MEMORY // 4, 30
Image.init()
# What a page can be, whatever its name. Not all that Pillow opens: for EPS it would start another program with what the file says
FORMATS = [f for f in ("JPEG", "PNG", "GIF", "WEBP", "AVIF", "BMP", "TIFF", "JPEG2000") if f in Image.OPEN]


def why(error, path):
    """What to tell a reader about a comic that cannot be read: without the folders of the server."""
    return (getattr(error, "strerror", None) or str(error)).replace(str(path), Path(path).name)


class ArchiveError(Exception):
    pass


def _is_zip(path):
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"PK"):
        return True
    if head.startswith(b"Rar!"):
        return False
    raise ArchiveError(f"not a ZIP or RAR archive: {path}")


def there(path):
    """Whether this file can be opened. 7-Zip says the same of one that is damaged and one on a share that is away."""
    try:
        with open(path, "rb") as f:
            return bool(f.read(1))
    except OSError:
        return False


def _seven_zip():
    for name in ("7z", "7zz"):
        if found := shutil.which(name):
            return found
    windows = Path(r"C:\Program Files\7-Zip\7z.exe")
    if windows.exists():
        return str(windows)
    raise ArchiveError("7-Zip is needed to read RAR files")


class TooLarge(ArchiveError):
    """The file of a page is larger than asked for."""


def _run_7z(*args, most=MAX_PAGE_BYTES, seconds=120, memory=MEMORY):
    """Runs 7-Zip with a limit on its time and memory, reading no more than `most` of its output."""
    limited = ["sh", "-c", 'ulimit -v "$0" 2>/dev/null; exec "$@"', str(memory)] if os.name == "posix" else []
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
            [*limited, _seven_zip(), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors) as process:
        timer = threading.Timer(seconds, process.kill)
        timer.start()
        try:
            pieces, size = [], 0        # asking for all at once would take the memory for `most` before anything is read
            while piece := process.stdout.read(PIECE):
                pieces.append(piece)
                if (size := size + len(piece)) > most:
                    process.kill()
                    raise ArchiveError("too many files in it") if most == MAX_LIST else TooLarge("page too large")
            code = process.wait()
        finally:
            timer.cancel()
        errors.seek(0)
        message = errors.read(2000).decode("utf-8", "replace").strip()
    if code != 0:
        raise ArchiveError(message or f"7-Zip failed (code {code})")
    return b"".join(pieces)


def natural_key(name):
    # A number is compared by its length first, as int() refuses very long ones
    return [(0, len(p.lstrip("0")), p.lstrip("0")) if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"([0-9]+)", name) if p]


def _is_page(name):
    parts = re.split(r"[\\/]", name)
    hidden = any(p == "__MACOSX" or p.startswith("._") for p in parts)
    return not hidden and Path(parts[-1]).suffix.lower() in IMAGE_EXTENSIONS


class _Opening(io.BufferedReader):
    """A ZIP that does not give zipfile a list of files that is too long. What the file says about it can be wrong, so what is read counts."""
    most = None

    def read(self, size=-1):
        if self.most is not None and size > self.most:
            raise ArchiveError("too many files in it")
        return super().read(size)


@contextmanager
def _zip(path, most=None):
    """An open ZIP, whose list of files has at most `most` bytes."""
    try:
        with _Opening(io.FileIO(path)) as f:
            f.most = most or MAX_DIRECTORY
            with zipfile.ZipFile(f) as z:
                f.most = None
                yield z
    except (zipfile.BadZipFile, KeyError, RuntimeError, ValueError, struct.error, zlib.error, lzma.LZMAError, EOFError) as e:
        raise ArchiveError(str(e)) from e
    except OSError as e:
        if e.errno not in (errno.EINVAL, None):     # what a damaged file leads to: a place before its beginning, or bad bzip2 data
            raise
        raise ArchiveError(str(e)) from e


def _member(z, info, most):
    """At most `most` bytes of a file in a ZIP, without taking much more memory than that, whatever the file says."""
    if info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        with z.open(info) as f:
            return f.read(most)
    if info.compress_type not in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
        raise ArchiveError(f"packed in a way that is not read: {info.filename}")
    # zipfile unpacks these without a limit, so here they are only read as they are, and unpacked with one
    raw = copy.copy(info)
    raw.compress_type, raw.file_size, raw.CRC = zipfile.ZIP_STORED, info.compress_size, None
    with z.open(raw) as f:
        data = f.read(max(most, MAX_PAGE_BYTES))
    if info.compress_type == zipfile.ZIP_BZIP2:
        unpack = bz2.BZ2Decompressor()
    else:
        # The version, the size of the properties, then the properties: three small numbers in one byte, and the dictionary's size
        _, size, packed, dictionary = struct.unpack("<HHBI", data[:9])
        if dictionary > MAX_DICTIONARY:
            raise ArchiveError(f"needs too much memory: {info.filename}")
        unpack = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[
            {"id": lzma.FILTER_LZMA1, "dict_size": dictionary, "lc": packed % 9, "lp": packed // 9 % 5, "pb": packed // 45}])
        data = data[4 + size:]
    wanted = min(most, info.file_size)
    out = unpack.decompress(data, wanted)
    if len(out) < wanted or (wanted == info.file_size and zlib.crc32(out) != info.CRC):
        raise ArchiveError(f"damaged: {info.filename}")
    return out


def _listed(path):
    return _run_7z("l", "-slt", "-ba", "-sccUTF-8", "--", str(path), most=MAX_LIST).decode("utf-8", "replace")


def list_pages(path):
    pages = _pages(path)
    if len(pages) > MOST_PAGES:
        raise ArchiveError(f"more than {MOST_PAGES:,} pages")
    return pages


def _pages(path):
    if _is_zip(path):
        from .epub import Epub, is_epub  # which needs this module
        with _zip(path) as z:
            if is_epub(z):
                return Epub(z).pictures()
            names = [i.filename for i in z.infolist() if not i.is_dir()]
    else:
        names = [line[7:] for line in _listed(path).splitlines() if line.startswith("Path = ")]
    return sorted(filter(_is_page, names), key=natural_key)


def checksums(path):
    """The pages in order, each with the checksum and size that the archive has of it, as "crc32-size". None where it has no checksum.

    Nothing is unpacked for this. The same pictures say the same whatever the file and they are called, and however they are packed."""
    pages, known = list_pages(path), {}
    if _is_zip(path):
        with _zip(path) as z:
            known = {i.filename: f"{i.CRC:08x}-{i.file_size}" for i in z.infolist()}
    else:
        name = size = None
        for line in _listed(path).splitlines():
            key, _, value = line.partition(" = ")
            if key == "Path":
                name, size = value, None
            elif key == "Size":
                size = value
            elif key == "CRC" and re.fullmatch("[0-9A-Fa-f]{8}", value) and size and size.isascii() and size.isdigit():
                known[name] = f"{value.lower()}-{int(size)}"
    return [(page, known.get(page)) for page in pages]


def read_page(path, name, pixels=LARGE, light=False):
    """The file of a page. With more pixels allowed, it can be larger too.

    `light` is for several at once: one that needs more memory or time than most gives an error then, and can be read without it."""
    most = LIGHT_FILE if light else max(MAX_PAGE_BYTES, 2 * pixels)
    if _is_zip(path):
        with _zip(path) as z:
            info = z.getinfo(name)
            if info.file_size > most:
                raise TooLarge(f"page too large: {name}")
            if light and info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):      # all that is packed is read at once
                raise ArchiveError(f"packed in a way that can take much memory: {name}")
            return _member(z, info, most)
    # -spd: names are literal, so brackets are not treated as wildcards
    return _run_7z("e", "-so", "-spd", "-sccUTF-8", "--", str(path), name, most=most, **({"seconds": LIGHT_SECONDS, "memory": LIGHT_MEMORY} if light else {}))


STRIP = 256     # rows


def decode(data, most=LARGE):
    """Decode the first frame to RGB, with transparency shown on white. `most` is how many pixels it may have."""
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as im:
            if im.width * im.height > most:
                raise ArchiveError("page has too many pixels")
            if im.mode in ("RGB", "L", "1") and "transparency" not in im.info and im.width * im.height <= LARGE:
                return np.asarray(im.convert("RGB"))
            return _on_white(im)
    except ArchiveError:
        raise
    except Exception as e:
        raise ArchiveError(f"cannot decode page: {e}") from e


def _on_white(im):
    """A strip at a time: all of it at once would take several copies of a picture that can have some hundred MB."""
    im.load()
    out = np.empty((im.height, im.width, 3), np.uint8)
    for top in range(0, im.height, STRIP):
        strip = im.crop((0, top, im.width, min(top + STRIP, im.height))).convert("RGBA")
        out[top:top + STRIP] = np.asarray(Image.alpha_composite(Image.new("RGBA", strip.size, "white"), strip).convert("RGB"))
    return out


def shape(data, formats=FORMATS):
    """Width and height of a page, without decoding all of it."""
    try:
        with Image.open(io.BytesIO(data), formats=formats) as im:
            return im.size
    except Exception as e:
        raise ArchiveError(f"cannot decode page: {e}") from e


MAX_INFO_BYTES = 1024 * 1024
INFO_SECONDS = 60       # for taking out this one small file


def read_comicinfo(path):
    """The bytes of the ComicInfo.xml at the root of the archive, or None. Too large ones are left unread."""
    if _is_zip(path):
        with _zip(path) as z:
            found = next((i for i in z.infolist() if i.filename.lower() == "comicinfo.xml"), None)
            if not found or found.file_size > MAX_INFO_BYTES:
                return None
            data = _member(z, found, MAX_INFO_BYTES + 1)
            return data if len(data) <= MAX_INFO_BYTES else None
    for block in _listed(path).replace("\r", "").split("\n\n"):
        fields = dict(line.split(" = ", 1) for line in block.splitlines() if " = " in line)
        name, size = fields.get("Path", ""), fields.get("Size", "")
        if name.lower() == "comicinfo.xml":
            if not size.isdigit() or int(size) > MAX_INFO_BYTES:
                return None
            data = _run_7z("e", "-so", "-spd", "-sccUTF-8", "--", str(path), name, seconds=INFO_SECONDS)
            return data if len(data) <= MAX_INFO_BYTES else None
    return None
