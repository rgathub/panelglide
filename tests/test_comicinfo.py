"""Details from the ComicInfo.xml inside a comic, over those of Calibre and of the name."""
import io
import os
import sqlite3
import zipfile

import pytest
from PIL import Image
from test_app import library, make_comic, rows, store  # noqa: F401 (fixtures)
from test_archive import stored_rar
from test_edit import details, put
from test_upgrade import TWENTYONE
from test_uploads import client, folders, send  # noqa: F401 (fixtures)

from panelglide import archive, scan as scanning
from panelglide.archive import read_comicinfo
from panelglide.scan import comicinfo, metadata, scan
from panelglide.uploads import Problem, _details

INFO = """<?xml version="1.0" encoding="utf-8"?>
<ComicInfo xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
<Title>The Long Night</Title><Series>Night Watch</Series><Number>4.5</Number><Volume>2</Volume>
<Summary>&lt;p&gt;It is &lt;b&gt;dark&lt;/b&gt;.&lt;/p&gt;</Summary><Year>2011</Year><Month>3</Month>
<Writer>Ann One, Bo Two</Writer><Penciller>Cy Three</Penciller><Inker>Cy Three</Inker><CoverArtist>Di Four</CoverArtist>
<Publisher>Big House</Publisher><Imprint>Small Door</Imprint><Genre>Horror, Noir</Genre><Tags>Night, Noir</Tags>
<Manga>YesAndRightToLeft</Manga>
<Pages><Page Image="0" Type="InnerCover"/><Page Image="1" Type="FrontCover"/></Pages></ComicInfo>"""


def with_info(path, xml, name="ComicInfo.xml", pages=2):
    make_comic(path, pages)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr(name, xml)


def test_reads_every_field():
    found = comicinfo(INFO.encode())
    assert found == {"title": "The Long Night", "series": "Night Watch", "series_index": 4.5, "description": "It is dark.",
                     "year": 2011, "published": "2011-03", "creators": ["Ann One", "Bo Two", "Cy Three", "Di Four"], "publisher": "Big House",
                     "tags": ["Horror", "Noir", "Night"], "direction": "rtl", "cover_page": 1,
                     "roles": [["Ann One", "Writer"], ["Bo Two", "Writer"], ["Cy Three", "Penciller"], ["Cy Three", "Inker"],
                               ["Di Four", "CoverArtist"]]}


@pytest.mark.parametrize("xml", [
    "<ComicInfo><Title>x</Title>", "not xml at all", "<?xml version='1.0'?><!DOCTYPE x [<!ENTITY a 'b'>]><ComicInfo><Title>&a;</Title></ComicInfo>",
    "<Other><Title>x</Title></Other>", ""])
def test_broken_or_unsafe_xml_is_none(xml):
    assert comicinfo(xml.encode()) == {}


def test_odd_values_are_left_out():
    found = comicinfo(b"<ComicInfo><Number>1a</Number><Year>99</Year><Manga>No</Manga><Title> </Title>"
                      b"<Pages><Page Image='x' Type='FrontCover'/></Pages></ComicInfo>")
    assert found == {}
    assert comicinfo(b"<ComicInfo><Imprint>Door</Imprint><Number>inf</Number></ComicInfo>") == {"publisher": "Door"}


@pytest.mark.parametrize("text, age", [
    ("Everyone", 0), ("G", 0), ("Early Childhood", 0), ("Kids to Adults", 0), ("Everyone 10+", 10), ("PG", 10), ("Teen", 13), ("M", 17),
    ("MA15+", 17), ("Mature 17+", 17), ("mature 17+", 17), ("R18+", 18), ("X18+", 18), ("Adults Only 18+", 18),
    ("Unknown", None), ("Rating Pending", None), ("", None), ("Great", None)])
def test_age_ratings(text, age):
    assert comicinfo(f"<ComicInfo><AgeRating>{text}</AgeRating></ComicInfo>".encode()) == ({} if age is None else {"age": age})


def test_found_case_insensitively_at_the_root_only(tmp_path):
    with_info(tmp_path / "a.cbz", INFO, "comicinfo.XML")
    assert b"The Long Night" in read_comicinfo(tmp_path / "a.cbz")
    with_info(tmp_path / "b.cbz", INFO, "deep/ComicInfo.xml")
    assert read_comicinfo(tmp_path / "b.cbz") is None
    make_comic(tmp_path / "c.cbz")
    assert read_comicinfo(tmp_path / "c.cbz") is None


def test_a_large_one_is_not_read(tmp_path):
    with_info(tmp_path / "a.cbz", "<ComicInfo><Title>" + "x" * 1_100_000 + "</Title></ComicInfo>")
    assert read_comicinfo(tmp_path / "a.cbz") is None


@pytest.mark.skipif(not os.path.exists(r"C:\Program Files\7-Zip\7z.exe") and not __import__("shutil").which("7z"), reason="no 7-Zip")
def test_read_from_rar(tmp_path):
    stored_rar(tmp_path / "a.cbr", {"1.jpg": b"one", "COMICINFO.xml": INFO.encode()})
    assert read_comicinfo(tmp_path / "a.cbr") == INFO.encode()
    stored_rar(tmp_path / "b.cbr", {"1.jpg": b"one"})
    assert read_comicinfo(tmp_path / "b.cbr") is None


def test_comicinfo_comes_before_calibre_and_the_name(store, library):
    good = library / "A" / "Good (1)" / "good.cbz"
    with_info(good, "<ComicInfo><Title>From inside</Title><Writer>Ed Five</Writer><Genre>Crime</Genre></ComicInfo>")
    scan(store, library.parent)
    row = rows(store)["From inside"]
    # the series and its number are not in the ComicInfo.xml, so they come from metadata.opf, which also makes it a manga
    assert (row["authors"], row["series"], row["series_index"], row["direction"]) == ("Ed Five", "Good", 1, "rtl")
    with_info(library / "B" / "Other Vol. 3 (2)" / "other - B.cbz", "<ComicInfo><Publisher>Pub</Publisher></ComicInfo>")
    scan(store, library.parent)
    other = rows(store)["Other Vol. 3"]     # from the name, as there is no metadata.opf
    assert (other["series"], other["series_index"], other["publisher"], other["authors"]) == ("Other", 3, "Pub", "B")


def test_a_new_comic_gets_all_of_it(store, library):
    with_info(library / "C" / "x.cbz", INFO)
    scan(store, library.parent)
    row = rows(store)["The Long Night"]
    assert (row["series"], row["series_index"], row["year"], row["publisher"], row["direction"], row["cover_page"]) == \
           ("Night Watch", 4.5, 2011, "Big House", "rtl", 1)
    assert row["description"] == "It is dark." and row["authors"] == "Ann One, Bo Two, Cy Three, Di Four"


def test_archives_are_opened_only_when_new_or_changed(store, library, monkeypatch):
    with_info(library / "C" / "x.cbz", INFO)
    opened = []
    monkeypatch.setattr(scanning, "read_comicinfo", lambda path: opened.append(path.name) or archive.read_comicinfo(path))
    scan(store, library.parent)
    assert sorted(opened) == ["good.cbz", "other - B.cbz", "x.cbz"]
    opened.clear()
    scan(store, library.parent)
    assert opened == [] and rows(store)["The Long Night"]["series"] == "Night Watch"
    with_info(library / "C" / "x.cbz", INFO.replace("The Long Night", "Another Night"), pages=3)
    scan(store, library.parent)
    assert opened == ["x.cbz"] and "Another Night" in rows(store)


def test_corrections_stay_over_comicinfo(client, store, folders):
    path = folders.mount / "uploads" / "x.cbz"
    with_info(path, INFO)
    scan(store, folders, "uploads")
    key = rows(store)["The Long Night"]["id"]
    put(client, key, title="Mine", series="My own")
    with_info(path, INFO.replace("Big House", "Other House"), pages=3)
    scan(store, folders, "uploads")
    now = details(client, key)
    assert (now["values"]["title"], now["values"]["series"], now["values"]["publisher"]) == ("Mine", "My own", "Other House")
    assert now["found"] == {"title": "The Long Night", "series": "Night Watch"}


def sent(colour):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        page = io.BytesIO()
        Image.new("RGB", (90, 120), (colour, 2, 3)).save(page, "PNG")
        z.writestr("0.png", page.getvalue())
        z.writestr("ComicInfo.xml", "<ComicInfo><Title>Sent</Title><Writer>Fay</Writer></ComicInfo>")
    return out.getvalue()


def test_an_upload_gets_its_comicinfo(client, store, folders):
    first = send(client, "Saga v03.cbz", sent(1)).json()
    second = send(client, "Saga v03.cbz", sent(2)).json()     # another file, so it gets another name
    assert first["name"] != second["name"]
    for one in (first, second):     # both from the name it was sent with, where it is not in the ComicInfo.xml
        found = store.comic(one["id"])
        assert (found["title"], found["authors"], found["series"], found["series_index"]) == ("Sent", "Fay", "Saga", 3)
    assert not any(scan(store, folders, "uploads").values())
    with store.db() as db:
        assert db.execute("SELECT field FROM corrected").fetchall() == []


def test_the_comic_says_what_each_creator_did(client, store, folders):
    with_info(folders.mount / "uploads" / "x.cbz", INFO)
    scan(store, folders, "uploads")
    key = rows(store)["The Long Night"]["id"]
    assert client.get(f"/api/comics/{key}").json()["roles"] == {
        "Ann One": ["Writer"], "Bo Two": ["Writer"], "Cy Three": ["Penciller", "Inker"], "Di Four": ["CoverArtist"]}
    put(client, key, authors=["Ann One", "Someone New"])      # a corrected list keeps the roles of those still in it
    scan(store, folders, "uploads")
    assert client.get(f"/api/comics/{key}").json()["roles"] == {"Ann One": ["Writer"]}


def test_a_comic_without_comicinfo_has_no_roles(client, store, folders):
    make_comic(folders.mount / "uploads" / "Plain.cbz", 2)
    scan(store, folders, "uploads")
    assert client.get(f"/api/comics/{rows(store)['Plain']['id']}").json()["roles"] == {}


def test_comicinfo_read_before_roles_is_read_again(tmp_path):
    from panelglide.store import Store
    Store(tmp_path)
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        db.execute("INSERT INTO comic_info VALUES ('mark', '{}')")
        db.execute("DROP TABLE comic_roles")
        for step in TWENTYONE:
            db.execute(step)
        for table, column in (("libraries", "finding"), ("comics", "age"), ("comics", "age_set"), ("users", "age_limit"), ("users", "unrated"),
                              ("users", "download"), ("users", "near_end"), ("sessions", "id"), ("sessions", "device"), ("sessions", "used")):
            db.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        db.execute("PRAGMA user_version=10")
    Store(tmp_path)
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        assert db.execute("SELECT count(*) FROM comic_info").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM comic_roles").fetchone()[0] == 0


def test_roles_are_corrected_and_survive_scans(client, store, folders):
    with_info(folders.mount / "uploads" / "x.cbz", INFO)
    scan(store, folders, "uploads")
    key = rows(store)["The Long Night"]["id"]
    put(client, key, roles=[["Ann One", "Penciller"]])
    scan(store, folders, "uploads")
    now = details(client, key)
    assert now["values"]["roles"] == [["Ann One", "Penciller"]]
    assert ["Ann One", "Writer"] in now["found"]["roles"]
    assert client.get(f"/api/comics/{key}").json()["roles"] == {"Ann One": ["Penciller"]}
    put(client, key, back=["roles"])
    assert ["Cy Three", "Inker"] in details(client, key)["values"]["roles"]


def test_a_role_that_is_not_known_is_refused(client, store, folders):
    with_info(folders.mount / "uploads" / "x.cbz", INFO)
    scan(store, folders, "uploads")
    put(client, rows(store)["The Long Night"]["id"], status=422, roles=[["Ann One", "Chef"]])


def test_roles_of_an_author_who_is_gone_are_not_shown(client, store, folders):
    with_info(folders.mount / "uploads" / "x.cbz", INFO)
    scan(store, folders, "uploads")
    key = rows(store)["The Long Night"]["id"]
    put(client, key, authors=["Ann One", "Bo Two"], roles=[["Ann One", "Writer"], ["Bo Two", "Inker"]])
    put(client, key, authors=["Ann One"])
    assert details(client, key)["values"]["roles"] == [["Ann One", "Writer"]]


def test_a_role_finds_its_author_whatever_the_case(client, store, folders):
    key = next(iter(rows(store).values()))["id"]
    put(client, key, authors=["John Smith"], roles=[["john smith", "Writer"], ["JOHN SMITH", "Writer"], ["John smith", "Inker"]])
    assert details(client, key)["values"]["roles"] == [["John Smith", "Writer"], ["John Smith", "Inker"]]
    assert client.get(f"/api/comics/{key}").json()["roles"] == {"John Smith": ["Writer", "Inker"]}


@pytest.mark.parametrize("encoding", ["foo", "utf-7", "idna", "rot13"])
def test_an_encoding_that_cannot_be_read_does_not_stop_a_scan(tmp_path, encoding):
    broken = f'<?xml version="1.0" encoding="{encoding}"?><ComicInfo><Title>T</Title></ComicInfo>'
    assert comicinfo(broken.encode()).get("title") in (None, "T")
    (tmp_path / "metadata.opf").write_text(broken)
    assert metadata(tmp_path / "Plain.cbz", "Plain.cbz")["title"] == "Plain"
    with pytest.raises(Problem):
        _details(broken.encode())


@pytest.mark.parametrize("image", ["²", "9" * 30, "9" * 5000])
def test_a_cover_page_that_cannot_be_a_page_does_not_stop_a_scan(store, folders, image):  # noqa: F811
    with_info(folders.mount / "uploads" / "odd.cbz", INFO.replace('Image="1"', f'Image="{image}"'))
    scan(store, folders, "uploads")
    assert rows(store)["The Long Night"]["cover_page"] is None
