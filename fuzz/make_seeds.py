"""Write the first inputs of each fuzz target into a folder: python fuzz/make_seeds.py <folder>

They are made here, so that no comics are kept in the repository.
"""
import io
import sys
import zipfile
from pathlib import Path

from PIL import Image

INFO = b"""<?xml version="1.0"?><ComicInfo><Title>T</Title><Series>S</Series><Number>1.5</Number><Year>2020</Year>
<Summary>&lt;p&gt;A&lt;/p&gt;</Summary><Writer>A, B</Writer><Genre>G</Genre><AgeRating>Teen</AgeRating><Manga>YesAndRightToLeft</Manga>
<Pages><Page Image="1" Type="FrontCover"/></Pages></ComicInfo>"""
OPF = b"""<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata>
<dc:title>T</dc:title><dc:creator>A</dc:creator><dc:subject>Manga</dc:subject><dc:description>&lt;p&gt;A&lt;/p&gt;</dc:description>
<dc:date>2020-01-01</dc:date><meta name="calibre:series" content="S"/><meta name="calibre:series_index" content="1.0"/>
<meta name="calibre:timestamp" content="2020-01-01T00:00:00+00:00"/></metadata></package>"""


def comic(compression):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression) as z:
        for name, kind, mode in (("1.png", "PNG", "RGBA"), ("2.jpg", "JPEG", "RGB"), ("3.gif", "GIF", "P"), ("4.webp", "WEBP", "RGB")):
            page = io.BytesIO()
            Image.new(mode, (8, 12)).save(page, kind)
            z.writestr(name, page.getvalue())
        z.writestr("ComicInfo.xml", INFO)
    return out.getvalue()


def main(folder):
    seeds = {"archive_fuzzer": {"stored.cbz": comic(zipfile.ZIP_STORED), "deflated.cbz": comic(zipfile.ZIP_DEFLATED),
                                "bzip2.cbz": comic(zipfile.ZIP_BZIP2), "lzma.cbz": comic(zipfile.ZIP_LZMA)},
             "details_fuzzer": {"ComicInfo.xml": INFO, "metadata.opf": OPF,
                                "encoding.xml": INFO.replace(b'"1.0"', b'"1.0" encoding="x"')}}
    for target, files in seeds.items():
        with zipfile.ZipFile(folder / f"{target}_seed_corpus.zip", "w") as z:
            for name, content in files.items():
                z.writestr(name, content)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
