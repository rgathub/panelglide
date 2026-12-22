"""Fuzz target: read the details in a damaged ComicInfo.xml or metadata.opf.

A broken file has no details. Any exception is a bug, as it would stop a scan.
"""
import sys
import tempfile
from pathlib import Path

import atheris

with atheris.instrument_imports(include=["panelglide"]):
    from panelglide.scan import comicinfo, metadata


def TestOneInput(data: bytes) -> None:
    info = comicinfo(data)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "comic.cbz")
        path.with_name("metadata.opf").write_bytes(data)
        metadata(path, "Author/Title (1)/Series v03.cbz", info)


if __name__ == "__main__":
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
