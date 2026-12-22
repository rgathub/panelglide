"""Fuzz target: read a damaged CBZ, as a scan and the reader do.

Anything wrong with a file is an ArchiveError. Any other exception is a bug.
CBR files are left out, because 7-Zip reads them.
"""
import sys
import tempfile
from pathlib import Path

import atheris

with atheris.instrument_imports(include=["panelglide", "zipfile"]):
    from panelglide.archive import ArchiveError, decode, list_pages, read_comicinfo, read_page


def TestOneInput(data: bytes) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "comic.cbz")
        path.write_bytes(b"PK" + data[2:])
        try:
            read_comicinfo(path)
        except ArchiveError:
            pass
        try:
            names = list_pages(path)
        except ArchiveError:
            return
        for name in names[:3]:
            try:
                decode(read_page(path, name))
            except ArchiveError:
                pass


if __name__ == "__main__":
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
