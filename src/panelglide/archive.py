"""Read-only access to comic pages in ZIP and RAR archives."""
import errno
import io
import lzma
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
MAX_PIXELS = 100_000_000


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


def _seven_zip():
    for name in ("7z", "7zz"):
        if found := shutil.which(name):
            return found
    windows = Path(r"C:\Program Files\7-Zip\7z.exe")
    if windows.exists():
        return str(windows)
    raise ArchiveError("7-Zip is needed to read RAR files")


def _run_7z(*args):
    """Runs 7-Zip with a time limit, reading no more than one page's worth of output."""
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
            [_seven_zip(), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors) as process:
        timer = threading.Timer(120, process.kill)
        timer.start()
        try:
            out = process.stdout.read(MAX_PAGE_BYTES + 1)
            if len(out) > MAX_PAGE_BYTES:
                process.kill()
                raise ArchiveError("page too large")
            code = process.wait()
        finally:
            timer.cancel()
        errors.seek(0)
        message = errors.read(2000).decode("utf-8", "replace").strip()
    if code != 0:
        raise ArchiveError(message or f"7-Zip failed (code {code})")
    return out


def natural_key(name):
    # A number is compared by its length first, as int() refuses very long ones
    return [(0, len(p.lstrip("0")), p.lstrip("0")) if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"([0-9]+)", name) if p]


def _is_page(name):
    parts = re.split(r"[\\/]", name)
    hidden = any(p == "__MACOSX" or p.startswith("._") for p in parts)
    return not hidden and Path(parts[-1]).suffix.lower() in IMAGE_EXTENSIONS


@contextmanager
def _zip(path):
    try:
        with zipfile.ZipFile(path) as z:
            yield z
    except (zipfile.BadZipFile, KeyError, RuntimeError, ValueError, struct.error, zlib.error, lzma.LZMAError, EOFError) as e:
        raise ArchiveError(str(e)) from e
    except OSError as e:
        if e.errno not in (errno.EINVAL, None):     # what a damaged file leads to: a place before its beginning, or bad bzip2 data
            raise
        raise ArchiveError(str(e)) from e


def list_pages(path):
    if _is_zip(path):
        with _zip(path) as z:
            names = [i.filename for i in z.infolist() if not i.is_dir()]
    else:
        out = _run_7z("l", "-slt", "-ba", "-sccUTF-8", "--", str(path)).decode("utf-8", "replace")
        names = [line[7:] for line in out.splitlines() if line.startswith("Path = ")]
    return sorted(filter(_is_page, names), key=natural_key)


def read_page(path, name):
    if _is_zip(path):
        with _zip(path) as z:
            if z.getinfo(name).file_size > MAX_PAGE_BYTES:
                raise ArchiveError(f"page too large: {name}")
            return z.read(name)
    # -spd: names are literal, so brackets are not treated as wildcards
    return _run_7z("e", "-so", "-spd", "-sccUTF-8", "--", str(path), name)


def decode(data):
    """Decode the first frame to RGB, with transparency shown on white."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > MAX_PIXELS:
                raise ArchiveError("page has too many pixels")
            if im.mode in ("RGB", "L", "1") and "transparency" not in im.info:
                return np.asarray(im.convert("RGB"))
            rgba = im.convert("RGBA")
    except ArchiveError:
        raise
    except Exception as e:
        raise ArchiveError(f"cannot decode page: {e}") from e
    white = Image.new("RGBA", rgba.size, "white")
    return np.asarray(Image.alpha_composite(white, rgba).convert("RGB"))


MAX_INFO_BYTES = 1024 * 1024


def read_comicinfo(path):
    """The bytes of the ComicInfo.xml at the root of the archive, or None. Too large ones are left unread."""
    if _is_zip(path):
        with _zip(path) as z:
            found = next((i for i in z.infolist() if i.filename.lower() == "comicinfo.xml"), None)
            if not found or found.file_size > MAX_INFO_BYTES:
                return None
            with z.open(found) as f:
                data = f.read(MAX_INFO_BYTES + 1)
            return data if len(data) <= MAX_INFO_BYTES else None
    out = _run_7z("l", "-slt", "-ba", "-sccUTF-8", "--", str(path)).decode("utf-8", "replace")
    for block in out.replace("\r", "").split("\n\n"):
        fields = dict(line.split(" = ", 1) for line in block.splitlines() if " = " in line)
        name, size = fields.get("Path", ""), fields.get("Size", "")
        if name.lower() == "comicinfo.xml":
            if not size.isdigit() or int(size) > MAX_INFO_BYTES:
                return None
            data = _run_7z("e", "-so", "-spd", "-sccUTF-8", "--", str(path), name)
            return data if len(data) <= MAX_INFO_BYTES else None
    return None
