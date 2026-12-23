"""Fuzz target: tell a damaged EPUB from a comic, and read it as a book.

Anything wrong with a file is an ArchiveError. A chapter or picture that is not in it is an
IndexError with what was asked for. Any other exception is a bug, as it would stop a scan.
"""
import sys
import tempfile
from pathlib import Path

import atheris

with atheris.instrument_imports(include=["panelglide", "zipfile"]):
    from panelglide import chapters, contents, epub
    from panelglide.archive import ArchiveError


def TestOneInput(data: bytes) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "book.epub")
        path.write_bytes(b"PK" + data[2:])
        for read in (epub.look, epub.cover, chapters.contents, contents.found_in, lambda p: chapters.chapter(p, 0, "/"), lambda p: chapters.picture(p, "p.jpg")):
            try:
                read(path)
            except ArchiveError:
                pass
            except IndexError as e:
                if e.args not in ((0,), ("p.jpg",)):
                    raise


if __name__ == "__main__":
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
