"""Details to take along: a copy of a title with them inside, and all of a library as metadata.opf files. The library stays as it is."""
import hashlib
import io
import tracemalloc
import zipfile

import epubs
import pytest
from fastapi.testclient import TestClient
from helpers import make_comic, person, sign_in, with_info

from panelglide.carry import with_info as info_with, with_package
from panelglide.scan import _package, comicinfo
from panelglide.web import Scanner, create_app
from panelglide.xmls import parsed

MINE = {"title": "Tom & Ann <3", "authors": ["Ann Lee", "Bo, Jr."], "roles": [["Ann Lee", "Writer"], ["Bo, Jr.", "Inker"]], "series": "Saga", "series_index": 2.5,
        "publisher": "Tor", "year": 1999, "description": "One.\n\nTwo & <three>.", "language": "en", "isbn": "9780306406157", "genres": ["Horror", "Noir"], "labels": ["Noir", "Night"],
        "characters": ["Alana"], "teams": [], "arcs": ["The War"], "stars": 4}
CALIBRE = """<?xml version='1.0' encoding='utf-8'?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uuid_id" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
    <dc:identifier opf:scheme="calibre" id="calibre_id">12</dc:identifier>
    <dc:identifier opf:scheme="AMAZON">B00X</dc:identifier>
    <dc:title>Old</dc:title>
    <dc:creator opf:file-as="Lee, Ann" opf:role="aut">Ann Lee</dc:creator>
    <dc:date>1999-05-04T00:00:00+00:00</dc:date>
    <dc:language>eng</dc:language>
    <meta name="calibre:series" content="Older"/><meta name="calibre:series_index" content="1"/>
    <meta name="calibre:user_metadata:#mine" content="{&quot;name&quot;: &quot;Mine&quot;, &quot;datatype&quot;: &quot;text&quot;, &quot;#value#&quot;: &quot;kept&quot;}"/>
  </metadata>
</package>"""


def same(found, wanted, skip=()):
    names = {"creators": "authors"}
    return {names.get(k, k): v for k, v in found.items() if names.get(k, k) in wanted and names.get(k, k) not in skip} == {k: v for k, v in wanted.items() if k not in skip and v}


def test_a_new_package_says_all():
    found = _package(parsed(with_package(None, MINE)))
    assert found["labels"] == ["Noir", "Night", "Horror"]      # it has no place of its own for genres
    assert same(found, MINE, ("roles", "characters", "teams", "arcs", "authors", "stars", "genres", "labels")) and found["creators"] == MINE["authors"] and found["stars"] == 4


def test_only_what_differs_changes_in_one_that_is_there():
    data = with_package(CALIBRE.encode(), {**MINE, "authors": ["Ann Lee"]})
    found = _package(parsed(data))
    assert (found["title"], found["series"], found["series_index"], found["published"]) == ("Tom & Ann <3", "Saga", 2.5, "1999-05-04")
    assert b"B00X" in data and b"calibre_id" in data and found["own"] == {"Mine": "kept"} and b'opf:file-as="Lee, Ann"' in data
    assert with_package(CALIBRE.encode(), {k: v for k, v in MINE.items() if k == "language"}) == CALIBRE.encode()       # nothing differs
    gone = _package(parsed(with_package(CALIBRE.encode(), {**MINE, "series": "", "series_index": None, "year": None})))
    assert "series" not in gone and "year" not in gone


def test_a_comicinfo_says_all():
    found = comicinfo(info_with(None, MINE))
    assert "Two &amp; &lt;three&gt;." in info_with(None, MINE).decode()       # plain text, as other apps show it
    assert same(found, MINE, ("authors", "roles", "stars", "description")) and found["creators"] == ["Ann Lee", "Bo Jr."] and ["Bo Jr.", "Inker"] in found["roles"]
    old = b"<ComicInfo><Title>Old</Title><ScanInformation>me</ScanInformation><Manga>YesAndRightToLeft</Manga></ComicInfo>"
    now = info_with(old, MINE)
    assert b"<ScanInformation>me" in now and comicinfo(now)["title"] == MINE["title"] and comicinfo(now)["direction"] == "rtl"
    assert comicinfo(info_with(None, {**MINE, "roles": []}))["creators"] == ["Ann Lee", "Bo Jr."]       # nobody's role is known
    assert comicinfo(info_with(b"broken", MINE))["title"] == MINE["title"]


@pytest.fixture
def client(store, library):
    with_info(library / "N" / "one.cbz", "<ComicInfo><Title>One</Title></ComicInfo>")
    make_comic(library / "Two" / "Bücher.cbz", pages=3)
    epubs.book(library / "B" / "book.epub")
    (library / "Two" / "metadata.opf").write_text(CALIBRE, "utf-8")
    scanner = Scanner(store, library.parent)
    scanner.run()
    with TestClient(create_app(store, library.parent, "secret", scanner=scanner)) as c:
        sign_in(c)
        c.files = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in library.rglob("*") if p.is_file()}
        yield c
        assert c.files == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in library.rglob("*") if p.is_file()}      # never changed


def one(c, title):
    return next(x for x in c.get("/api/comics").json() if x["title"] == title)["id"]


def edit(c, name, **values):
    key = one(c, name)
    assert c.put("/api/details/rows", json={"rows": [{"id": key, **values}]}).status_code == 204
    return key


def got(c, key):
    r = c.get(f"/api/comics/{key}/file?details=true")
    assert r.status_code == 200, r.text
    assert "content-length" not in r.headers or int(r.headers["content-length"]) == len(r.content)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None and len(set(z.namelist())) == len(z.namelist())
    return r, z


def test_a_cbz_with_its_details(client, library):
    r, z = got(client, edit(client, "One", title="New name", publisher="Tor"))
    assert comicinfo(z.read("ComicInfo.xml"))["title"] == "New name" and "one.cbz" in r.headers["content-disposition"]
    before = zipfile.ZipFile(library / "N" / "one.cbz")
    assert z.namelist()[:2] == before.namelist()[:2] and z.read("0.png") == before.read("0.png")


def test_an_epub_with_its_details(client):
    r, z = got(client, edit(client, "A title", title="New name", series="S", series_index=3))
    found = _package(parsed(z.read("OEBPS/content.opf")))
    assert (found["title"], found["series"], found["series_index"]) == ("New name", "S", 3) and z.namelist()[0] == "mimetype"
    assert z.infolist()[0].compress_type == zipfile.ZIP_STORED and b"<manifest>" in z.read("OEBPS/content.opf")


def test_what_cannot_be_written_comes_with_a_file_beside_it(client, library, monkeypatch):
    from panelglide import carry
    monkeypatch.setattr(carry, "_inside", lambda *a: None)       # as for a CBR
    r, z = got(client, edit(client, "One", publisher="Tor"))
    assert z.namelist() == ["one.cbz", "metadata.opf"] and z.read("one.cbz") == (library / "N" / "one.cbz").read_bytes() and "one.zip" in r.headers["content-disposition"]


def test_names_that_are_not_ascii_stay(client, tmp_path):
    from panelglide.carry import added
    path = tmp_path / "old.cbz"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Bxcher.png", b"1" * 50)
        z.writestr("ComicInfo.xml", b"<ComicInfo/>")
    path.write_bytes(path.read_bytes().replace(b"Bxcher", b"B\x81cher"))       # as old programs wrote it
    head, tail = added(path, {"ComicInfo.xml": b"<ComicInfo><Title>T</Title></ComicInfo>"})
    now = zipfile.ZipFile(io.BytesIO(path.read_bytes()[:head] + tail))
    assert now.namelist() == ["Bücher.png", "ComicInfo.xml"] and now.read("Bücher.png") == b"1" * 50 and b"<Title>T" in now.read("ComicInfo.xml")
    (tmp_path / "bad.cbz").write_bytes(b"no zip at all")
    assert added(tmp_path / "bad.cbz", {"a": b""}) is None


def test_a_library_as_files(client):
    edit(client, "Old", title="Better")
    key = one(client, "Better")
    assert client.put(f"/api/comics/{key}/cover", content=epubs.jpeg()).status_code == 204
    r = client.post("/api/details/export", json={"comics": [x["id"] for x in client.get("/api/comics").json()]})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert r.status_code == 200 and z.testzip() is None and {"N/metadata.opf", "Two/metadata.opf", "Two/cover.jpg", "B/metadata.opf"} <= set(z.namelist())
    assert _package(parsed(z.read("Two/metadata.opf")))["title"] == "Better" and b"B00X" in z.read("Two/metadata.opf")


def test_two_titles_in_one_folder(client, library):
    make_comic(library / "N" / "other.cbz", pages=5)
    client.files[library / "N" / "other.cbz"] = hashlib.sha256((library / "N" / "other.cbz").read_bytes()).hexdigest()
    from panelglide.scan import scan
    scan(client.app.state.trash.store, library.parent)
    z = zipfile.ZipFile(io.BytesIO(client.post("/api/details/export", json={"comics": [x["id"] for x in client.get("/api/comics").json()]}).content))
    assert {"N/one.opf", "N/other.opf"} <= set(z.namelist()) and "N/metadata.opf" not in z.namelist()


def test_who_may(client):
    key = one(client, "Old")
    ann = person(client, download=False)
    assert ann.get(f"/api/comics/{key}/file?details=true").status_code == 403
    assert ann.post("/api/details/export", json={"comics": [key]}).status_code == 403
    client.put(f"/api/users/{ann.id}", json={"download": True})
    r = ann.get(f"/api/comics/{key}/file?details=true")
    assert r.status_code == 200 and b"kept" not in r.content       # the admin's own columns are the admin's


def test_a_damaged_file_is_refused(client, library):
    key = one(client, "One")
    path = library / "N" / "one.cbz"
    before = path.read_bytes()
    path.write_bytes(b"PK\x03\x04" + b"x" * 100)
    r = client.get(f"/api/comics/{key}/file?details=true")
    path.write_bytes(before)
    path.write_bytes(before)
    assert client.get(f"/api/comics/{key}/file?details=true&look=true").status_code == 204
    assert r.status_code == 422 and "Cannot read this file" in r.json()["detail"]


def test_a_package_keeps_what_else_it_says():
    odd = b'<package xmlns="http://www.idpf.org/2007/opf"><manifest><item id="a" href="a"/></manifest></package>'
    data = with_package(odd, {**MINE, "own": {"Shelf": ["a", "b"], "Read": True}, "published": "1999-03"})
    found = _package(parsed(data))
    assert b"<manifest>" in data and found["title"] == MINE["title"] and found["own"] == {"Shelf": ["a", "b"], "Read": True} and found["published"].startswith("1999-03")


def test_two_formats_of_one_title_do_not_share_a_name(tmp_path):
    from panelglide import carry
    now = {**MINE, "title": "Bad \x0b letter"}
    data = b"".join(carry.library([("F/a.cbz", tmp_path / "a.cbz", now, None), ("F/a.epub", tmp_path / "a.epub", now, None)]))
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.namelist() == ["F/a.opf", "F/a.epub.opf"] and _package(parsed(z.read("F/a.opf")))["title"] == "Bad  letter"


def test_a_comicinfo_that_cannot_be_unpacked(tmp_path):
    from panelglide.carry import _inside
    path = tmp_path / "bad.cbz"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("1.png", b"1" * 50)
        z.writestr("ComicInfo.xml", b"<ComicInfo>" + b"abc" * 100 + b"</ComicInfo>")
        at = z.getinfo("ComicInfo.xml").header_offset + 30 + len("ComicInfo.xml")
    data = bytearray(path.read_bytes())
    data[at:at + 8] = b"\xff" * 8
    path.write_bytes(data)
    assert _inside(path, MINE) is None       # so it comes with a file beside it


def test_letters_that_xml_cannot_have():
    from panelglide.xmls import legal
    assert legal("a\x00b\x0b\ud800\udfff\ufffe\uffffc\t\n\r \ud7ff\ue000\ufffd\U0001f600") == "abc\t\n\r \ud7ff\ue000\ufffd\U0001f600"


def test_a_comicinfo_that_lies_about_its_size(tmp_path):
    from panelglide.carry import _inside
    path = tmp_path / "bomb.cbz"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("1.png", b"1" * 50)
        z.writestr("ComicInfo.xml", b"\0" * 100_000_000, compress_type=zipfile.ZIP_BZIP2)
    data = bytearray(path.read_bytes())
    for mark, size in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        at = data.rfind(mark) + size
        data[at:at + 4] = (100).to_bytes(4, "little")
    path.write_bytes(data)
    tracemalloc.start()
    try:
        _inside(path, MINE)
        assert tracemalloc.get_traced_memory()[1] < 30_000_000
    finally:
        tracemalloc.stop()
