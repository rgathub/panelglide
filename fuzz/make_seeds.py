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


def epub(compression):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression) as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", b"""<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>
<rootfile full-path="c.opf" media-type="application/oebps-package+xml"/></rootfiles></container>""")
        z.writestr("c.opf", OPF.replace(b"</package>", b"""<manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>
<item id="n" href="n.ncx" media-type="application/x-dtbncx+xml"/><item id="s" href="s.css" media-type="text/css"/>
<item id="p" href="p.jpg" media-type="image/jpeg" properties="cover-image"/></manifest><spine toc="n"><itemref idref="a"/></spine></package>"""))
        z.writestr("a.xhtml", b"""<html xmlns="http://www.w3.org/1999/xhtml"><head><link rel="stylesheet" href="s.css"/></head><body><h1 id="x">T</h1>
<p class="i" onclick="x()">A &amp; <a href="a.xhtml#x">b</a><img src="p.jpg" alt=""/></p><script>x()</script><table><tr><td>1</td></tr></table></body></html>""")
        z.writestr("n.ncx", b"""<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap><navPoint><navLabel><text>T</text></navLabel><content src="a.xhtml#x"/></navPoint></navMap></ncx>""")
        z.writestr("s.css", b".i { font-style: italic }")
        page = io.BytesIO()
        Image.new("RGB", (8, 12)).save(page, "JPEG")
        z.writestr("p.jpg", page.getvalue())
    return out.getvalue()


def main(folder):
    seeds = {"archive_fuzzer": {"stored.cbz": comic(zipfile.ZIP_STORED), "deflated.cbz": comic(zipfile.ZIP_DEFLATED),
                                "bzip2.cbz": comic(zipfile.ZIP_BZIP2), "lzma.cbz": comic(zipfile.ZIP_LZMA)},
             "epub_fuzzer": {"stored.epub": epub(zipfile.ZIP_STORED), "deflated.epub": epub(zipfile.ZIP_DEFLATED)},
             "details_fuzzer": {"ComicInfo.xml": INFO, "metadata.opf": OPF,
                                "encoding.xml": INFO.replace(b'"1.0"', b'"1.0" encoding="x"')}}
    for target, files in seeds.items():
        with zipfile.ZipFile(folder / f"{target}_seed_corpus.zip", "w") as z:
            for name, content in files.items():
                z.writestr(name, content)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
