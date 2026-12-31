"""Files and texts made to keep the server busy or to use up its memory. Each has a limit, and what is sound is read as before."""
import io
import time
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

import pytest
from epubs import book, comic as epub_comic, epub, jpeg
from helpers import make_comic
from PIL import Image
from pydantic import ValidationError

from panelglide import chapters, epub as module, koreader
from panelglide.archive import ArchiveError, decode, list_pages, read_page
from panelglide.bodies import Details
from panelglide.carry import MOST_ELEMENTS, library as carried, with_info, with_package
from panelglide.checkup import bare
from panelglide.epub import opened
from panelglide.lists import _key
from panelglide.pages import PageCache
from panelglide.people import _words, named_in, short
from panelglide.scan import MAX_HTML, MOST_LETTERS, MOST_NAMES, _package, comicinfo, fingerprint, plain
from panelglide.shelves import composed
from panelglide.uploads import _clean
from panelglide.xmls import DEEPEST, parsed

DETAILS = {"title": "", "authors": [], "roles": [], "series": "", "series_index": None, "publisher": "", "year": None, "description": "", "language": "", "isbn": "", "genres": [], "labels": [],
           "characters": [], "teams": [], "arcs": [], "stars": None}
SOON = 3        # seconds, for what took minutes. It takes far less, but the computer may be busy


@pytest.fixture
def soon():
    began = time.perf_counter()
    yield
    assert time.perf_counter() - began < SOON


@pytest.mark.parametrize("text", ["[[" * 40_000, "[[a|" * 30_000, "(" * 80_000, "[[" + "(" * 80_000 + "]]", "''" * 40_000, "''a " * 30_000])
def test_articles_that_are_no_text(soon, text):
    named_in(text, ["The Long Halloween"])
    short(text)


def test_sound_articles_are_read_as_before():
    assert named_in("He wrote ''[[Good (comics)|Good]]'' in 1990.", ["Good"]) == "Good"
    assert named_in("See [[Night Watch (novel)]].", ["Night Watch"]) == "Night Watch"
    assert short("Ann ( ; ) Lee wrote.") == "Ann Lee wrote."


@pytest.mark.parametrize("text", ["<" * 150_000, "<![CDATA[" * 20_000, "<!-" * 50_000, "<a " * 60_000])
def test_descriptions_that_are_no_html(soon, text):
    plain(text)


def test_a_sound_description_is_read_as_before():
    assert plain("<p>One &amp; two</p><!-- no --><p>1 < 2</p>") == plain("<p>One &amp; two</p><p>1 &lt; 2</p>")
    assert len(plain("a" * (MAX_HTML * 2))) <= MAX_HTML


def test_many_names(soon):
    names = [f"Name {n}" for n in range(100_000)]
    assert len(composed(names)) == len(names)
    found = comicinfo(f"<ComicInfo><Writer>{', '.join(names)}</Writer></ComicInfo>".encode())
    assert len(found["creators"]) <= MOST_NAMES


def test_the_first_of_the_same_names_counts():
    assert composed(["e\u0301", "B", "\u00e9"]) == ["\u00e9", "B"]
    assert composed([["e\u0301", "Writer"], ["B", "Inker"], ["\u00e9", "Writer"]]) == [["\u00e9", "Writer"], ["B", "Inker"]]


def test_elements_in_each_other():
    deep = lambda n: b"<a>" * n + b"</a>" * n
    assert parsed(deep(DEEPEST)) is not None
    with pytest.raises(ValueError):
        parsed(deep(DEEPEST + 1))
    with pytest.raises(ValueError):
        parsed(deep(100_000))


def package(inside):
    return f"<package xmlns='http://www.idpf.org/2007/opf' xmlns:dc='http://purl.org/dc/elements/1.1/'><metadata>{inside}</metadata></package>".encode()


def test_details_that_are_about_each_other(soon):
    ring = package("<dc:title id='a'>Old</dc:title><meta id='b' refines='#a'>x</meta><meta id='a' refines='#b'>y</meta>")
    made = with_package(ring, {"title": "New"})
    assert b"New" in made and b"refines" not in made
    many = package("".join(f"<dc:creator id='c{n}'>N{n}</dc:creator><meta refines='#c{n}'>aut</meta>" for n in range(5000)))
    assert b"refines" not in with_package(many, {"authors": ["Ann"]})


def test_too_many_details():
    with pytest.raises(ValueError):
        with_package(package("<meta/>" * (MOST_ELEMENTS + 1)), {"title": "New"})
    with pytest.raises(ValueError):
        with_info(b"<ComicInfo>" + b"<Writer/>" * (MOST_ELEMENTS + 1) + b"</ComicInfo>", {"title": "New"})


@pytest.mark.parametrize("bad", [package("<a>" * 5000 + "</a>" * 5000), package("<meta/>" * (MOST_ELEMENTS + 1)), b"<package"])
def test_one_bad_file_does_not_stop_the_export(tmp_path, bad):
    for name in ("One", "Two"):
        make_comic(tmp_path / name / "x.cbz")
    (tmp_path / "One" / "metadata.opf").write_bytes(bad)
    out = b"".join(carried([(f"{name}/x.cbz", tmp_path / name / "x.cbz", {**DETAILS, "title": name}, None) for name in ("One", "Two")]))
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        assert [b"One" in z.read("One/metadata.opf"), b"Two" in z.read("Two/metadata.opf")] == [True, True]


# --- EPUB files ---

def test_a_page_named_many_times_is_read_once(tmp_path, monkeypatch):
    pages = {f"d{n}.xhtml": f'<img src="p{n}.jpg" alt=""/>' for n in range(3)}
    path = epub(tmp_path / "x.epub", pages, {f"p{n}.jpg": jpeg() for n in range(3)}, spine=[*pages] * 1000)
    read, real = [], module.Epub.seen
    monkeypatch.setattr(module.Epub, "seen", lambda self, name: read.append(name) or real(self, name))
    assert [name.rsplit("/", 1)[-1] for name in list_pages(path)] == ["p0.jpg", "p1.jpg", "p2.jpg"] and len(read) == 3
    read.clear()
    koreader.to_page(path, "/body/DocFragment[2]/body/div", .5)
    assert len(read) <= 6


def test_too_many_parts(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MOST_DOCUMENTS", 5)
    with opened(book(tmp_path / "five.epub", 5)) as found:
        assert len(found.chapters) == 5
    with pytest.raises(ArchiveError), opened(book(tmp_path / "six.epub", 6)):
        pass


def test_more_text_than_a_comic_can_have(tmp_path, monkeypatch):
    path = epub_comic(tmp_path / "x.epub")
    with opened(path) as found:
        assert found.is_comic() and len(found.pictures()) == 10
    monkeypatch.setattr(module, "MAX_TEXT", 100)
    with opened(path) as found:
        assert not found.is_comic()
        with pytest.raises(ArchiveError):
            found.pictures()


def test_pictures_that_one_document_shows_are_limited(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MOST_SHOWN", 7)
    path = epub(tmp_path / "x.epub", {"d.xhtml": '<img src="p.jpg"/>' * 50}, {"p.jpg": jpeg()})
    with opened(path) as found:
        assert len(found.seen("OEBPS/d.xhtml").pictures) == 7


def test_style_sheets_have_one_limit_together(tmp_path, monkeypatch):
    links = "".join(f'<link rel="stylesheet" type="text/css" href="s{n}.css"/>' for n in range(6))
    page = f'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head>{links}</head><body><p class="a">Text</p></body></html>'
    path = epub(tmp_path / "x.epub", {"c.xhtml": page}, {f"s{n}.css": b".a { font-style: italic }" + b" " * 1000 for n in range(6)})
    read, real = [], module.Epub.read
    monkeypatch.setattr(module.Epub, "read", lambda self, name, most: read.append(name) or real(self, name, most))
    monkeypatch.setattr(chapters, "MAX_CSS", 3500)
    chapters.chapter(path, 0, lambda name: name)
    assert len([name for name in read if name.endswith(".css")]) == 3
    monkeypatch.setattr(chapters, "MOST_SHEETS", 2)
    read.clear()
    chapters.chapter(path, 0, lambda name: name)
    assert len([name for name in read if name.endswith(".css")]) == 2


# --- pages ---

def picture(kind):
    out = io.BytesIO()
    Image.new("RGB", (40, 60), "red").save(out, kind)
    return out.getvalue()


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "GIF", "WEBP", "BMP", "TIFF"])
def test_pictures_that_are_pages(kind):
    assert decode(picture(kind)).shape[:2] == (60, 40)


@pytest.mark.parametrize("data", [picture("EPS"), picture("PPM"), picture("PDF")])
def test_what_is_no_page_whatever_its_name(data):
    with pytest.raises(ArchiveError):
        decode(data)


def test_a_way_of_packing_that_is_not_read(tmp_path):
    path = tmp_path / "x.cbz"
    make_comic(path, pages=1)
    data = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as z:
        info, = z.infolist()
    data[info.header_offset + 8:info.header_offset + 10] = data[data.rindex(b"PK\1\2") + 10:data.rindex(b"PK\1\2") + 12] = (93).to_bytes(2, "little")
    path.write_bytes(data)
    with pytest.raises(ArchiveError):
        read_page(path, info.filename)


def test_pages_are_not_shared_by_files_that_only_look_the_same(tmp_path):
    def made(name, colour):     # the same size and the same ends
        with zipfile.ZipFile(tmp_path / name, "w") as z:
            z.writestr(zipfile.ZipInfo("0.bin"), bytes(70_000))
            z.writestr(zipfile.ZipInfo("p.png"), bmp(colour))
            z.writestr(zipfile.ZipInfo("z.bin"), bytes(70_000))
        return tmp_path / name
    def bmp(colour):
        out = io.BytesIO()
        Image.new("RGB", (100, 100), colour).save(out, "BMP")
        return out.getvalue()
    cache = PageCache(tmp_path / "cache", 10 ** 8)
    red, blue = made("red.cbz", "red"), made("blue.cbz", "blue")
    data = red.read_bytes()
    tail = data[-65_536:]
    blue.write_bytes(blue.read_bytes()[:-65_536] + tail)        # the list at the end has the sum of the picture
    mark = fingerprint(red, len(data))
    assert mark == fingerprint(blue, blue.stat().st_size)
    seen = []
    for path, key in ((red, "a"), (blue, "b")):
        row = {"id": key, "fingerprint": mark, "size": len(data), "mtime": path.stat().st_mtime_ns}
        try:
            with Image.open(io.BytesIO(cache.get(path, row, 0, 100))) as im:
                seen.append(im.convert("RGB").getpixel((5, 5)))
        except ArchiveError:
            seen.append(None)
    assert seen[0][0] > 200 and seen[1] != seen[0]


# Marks in an order that has to be put right, letter by letter in some versions of Python
MARKS = ["\u0301" * 200_000 + "\u0316" * 200_000, "\u0f73" * 200_000 + "\u0316" * 200_000, ("\u0316" * 30 + "\uff9e") * 13_000]


@pytest.mark.parametrize("marks", MARKS)
def test_letters_with_very_many_marks(soon, marks):
    assert len(composed("a" + marks)) < 100
    assert len(bare("a" + marks)) < 100
    _words("a" + marks)


def test_letters_with_some_marks_stay():
    assert composed("e\u0301" * 5000) == "\u00e9" * 5000
    text = ("a" + "\u0316\u0301" * 10 + " ") * 200
    assert composed(text) == unicodedata.normalize("NFC", text)


@pytest.mark.parametrize("letter", [" ", ".", " .", "\u3000", "("])
def test_names_with_a_long_gap(soon, letter):
    name = "A" + letter * 200_000 + "B"
    _key(name)
    _clean(name)


def test_what_is_around_a_name_goes():
    assert _clean(" . The End. . ") == "The End"
    assert _key("The  Good   (1999) ") == _key("good")


def test_long_names_in_files_are_cut():
    long = "a " * 100_000
    found = comicinfo(f"<ComicInfo><Title>{long}</Title><Series>{long}</Series><Imprint>{long}</Imprint><Writer>{long}, Ann</Writer>"
                      f"<StoryArc>{long}</StoryArc><StoryArcNumber>1</StoryArcNumber></ComicInfo>".encode())
    assert all(len(found[name]) <= MOST_LETTERS for name in ("title", "series", "publisher"))
    assert found["creators"][1] == "Ann" and len(found["creators"][0]) <= MOST_LETTERS
    assert [name for name, _ in found["roles"]] == found["creators"] and list(found["arc_numbers"]) == found["arcs"]
    package = _package(ET.fromstring(
        f'<package xmlns="http://www.idpf.org/2007/opf" xmlns:o="http://www.idpf.org/2007/opf" xmlns:d="http://purl.org/dc/elements/1.1/"><metadata><d:title>{long}</d:title>'
        f'<d:creator o:file-as="Sort">{long}</d:creator><d:publisher>{long}</d:publisher><d:description>{long}</d:description><meta name="calibre:series" content="{long}"/></metadata></package>'))
    assert all(len(package[name]) <= MOST_LETTERS for name in ("title", "series", "publisher"))
    assert len(package["creators"][0]) <= MOST_LETTERS and list(package["sorted"]) == package["creators"]
    assert len(package["description"]) > 10_000


@pytest.mark.parametrize("name", ["title", "description"])
def test_long_texts_in_requests_are_refused_at_once(soon, name):
    body = {"title": "A", name: "a" + MARKS[0] * 10}
    with pytest.raises(ValidationError, match="can have at most"):
        Details(**body)


@pytest.mark.parametrize("default", ["''", '"a"', "#IMPLIED"])
def test_attributes_that_a_doctype_adds(soon, default):
    many = lambda n: ("<!DOCTYPE a [<!ATTLIST e " + " ".join(f"x{i} CDATA {default}" for i in range(n)) + ">]><a>" + "<e/>" * 100_000 + "</a>").encode()
    with pytest.raises(ValueError):
        parsed(many(20_000), doctype=True)
    if default == "#IMPLIED":
        assert parsed(many(20), doctype=True).tag == "a"
    else:
        with pytest.raises(ValueError):
            parsed(many(1), doctype=True)


def test_a_long_doctype_is_refused():
    assert parsed(b"<!DOCTYPE a [<!ELEMENT a ANY>]><a/>", doctype=True).tag == "a"
    with pytest.raises(ValueError):
        parsed(b"<!DOCTYPE a [<!ELEMENT a " + b"(" * 20_000 + b"b" + b")" * 20_000 + b">]><a/>", doctype=True)
