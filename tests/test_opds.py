"""The catalog for other apps, and what each kind of user finds in it."""
import io
import time
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

import pytest
from epubs import epub
from fastapi.testclient import TestClient
from helpers import give, make_comic, rows, sign_in
from PIL import Image

from panelglide.scan import scan

A, O, P, D = "{http://www.w3.org/2005/Atom}", "{http://a9.com/-/spec/opensearch/1.1/}", "{http://vaemendis.net/opds-pse/ns}", "{http://purl.org/dc/terms/}"
GET, STREAM = "http://opds-spec.org/acquisition/open-access", "http://vaemendis.net/opds-pse/stream"


class Reader:
    """An app that reads the catalog, and follows its links."""

    def __init__(self, app, key):
        self.http = TestClient(app, headers={})
        self.http.auth = ("anyone", key)

    def feed(self, address="/opds"):
        answer = self.http.get(address)
        assert answer.status_code == 200, (address, answer.text)
        assert answer.headers["content-type"].startswith("application/atom+xml;profile=opds-catalog;kind=") and answer.headers["cache-control"] == "private, no-cache"
        root = ET.fromstring(answer.content)
        assert root.tag == A + "feed" and all(root.find(A + n) is not None for n in ("id", "title", "updated", "author"))
        for e in root.iter(A + "entry"):
            assert all(e.find(A + n) is not None and e.find(A + n).text for n in ("id", "title", "updated"))
        return root

    def names(self, address="/opds"):
        return [e.findtext(A + "title") for e in self.feed(address).iter(A + "entry")]

    def follow(self, address, *names):
        """Presses these entries, one after the other. The address it ends at."""
        for name in names:
            entry = next(e for e in self.feed(address).iter(A + "entry") if e.findtext(A + "title") == name)
            address = urljoin(address, entry.find(A + "link").get("href"))
        return address

    def all(self, address):
        """Every title in all parts of a list."""
        found = []
        while address:
            root = self.feed(address)
            found += [e.findtext(A + "title") for e in root.iter(A + "entry")]
            address = links(root).get("next")
        return found


def links(element):
    return {li.get("rel"): li.get("href") for li in element.findall(A + "link")}


@pytest.fixture
def signed(client):
    sign_in(client)
    return client


@pytest.fixture
def reader(signed, store):
    return Reader(signed.app, store.add_key("admin", "App", None)["key"])


@pytest.fixture
def kids(signed, kid, store):
    return Reader(signed.app, store.add_key(kid.id, "App", None)["key"])


def test_from_the_start_to_a_comic(reader, store):
    assert reader.names() == ["Recently added", "Comics"]
    start = links(reader.feed())
    assert start["start"] == start["self"] == "/opds"
    assert reader.names("/opds/recent") == ["Good, Vol. 1", "Other Vol. 3"] or reader.names("/opds/recent") == ["Other Vol. 3", "Good, Vol. 1"]
    inside = reader.follow("/opds", "Comics")
    assert reader.names(inside) == ["Series", "Titles", "Authors", "Recently added"]
    assert reader.names(reader.follow(inside, "Series")) == ["Good", "Other"]
    assert reader.names(reader.follow(inside, "Series", "Good")) == ["Good, Vol. 1"]
    assert reader.names(reader.follow(inside, "Titles")) == ["Good, Vol. 1", "Other Vol. 3"]
    assert reader.names(reader.follow(inside, "Authors", "B")) == ["Other Vol. 3"]


def test_an_entry(reader, store, signed):
    comic = rows(store)["Good, Vol. 1"]["id"]
    signed.put(f"/api/comics/{comic}/details", json={"publisher": "Some & Co", "year": 1999, "description": "First.\n\nSecond <b>.", "genres": ["War", "manga"]})
    [entry] = reader.feed("/opds/search?q=good").iter(A + "entry")
    assert (entry.findtext(A + "id"), entry.find(A + "author").findtext(A + "name")) == (f"urn:panelglide:comic:{comic}", "An Author")
    assert entry.findtext(D + "publisher") == "Some & Co" and entry.findtext(D + "issued") == "1999"
    assert [c.get("label") for c in entry.findall(A + "category")] == ["War", "manga"]      # each once, though Calibre has Manga too
    assert entry.find(A + "content").get("type") == "text" and "Good, number 1" in entry.findtext(A + "content") and "Second <b>." in entry.findtext(A + "content")
    found = links(entry)
    for size in ("http://opds-spec.org/image", "http://opds-spec.org/image/thumbnail"):
        cover = reader.http.get(found[size])
        assert cover.status_code == 200 and cover.headers["content-type"] == "image/jpeg"


def test_downloading(reader, store, library):
    comic = rows(store)["Good, Vol. 1"]
    [entry] = reader.feed("/opds/search?q=good").iter(A + "entry")
    link = next(li for li in entry.findall(A + "link") if li.get("rel") == GET)
    assert link.get("type") == "application/vnd.comicbook+zip" and link.get("href").endswith("/good.cbz") and int(link.get("length")) == comic["size"]
    answer = reader.http.get(link.get("href"))
    assert answer.content == (library / comic["path"]).read_bytes() and answer.headers["content-type"] == link.get("type")
    asked = reader.http.head(link.get("href"))
    assert asked.status_code == 200 and not asked.content and 'filename="good.cbz"' in asked.headers["content-disposition"]


def test_streaming_pages(reader, store, signed):
    comic = rows(store)["Good, Vol. 1"]["id"]       # nobody looked for its panels, so nobody counted its pages
    signed.put(f"/api/comics/{comic}/place", json={"page": 1})
    [entry] = reader.feed("/opds/search?q=good").iter(A + "entry")
    link = next(li for li in entry.findall(A + "link") if li.get("rel") == STREAM)
    assert (link.get("type"), link.get(P + "count"), link.get(P + "lastRead")) == ("image/jpeg", "2", "2") and link.get(P + "lastReadDate")
    address = link.get("href").replace("{pageNumber}", "1").replace("{maxWidth}", "500")
    image = reader.http.get(address)
    assert image.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(image.content)).width == 800
    assert reader.http.get(address.replace("pages/1", "pages/2")).status_code == 404
    with store.db() as db:
        assert db.execute("SELECT page FROM progress").fetchone()[0] == 1      # apps fetch ahead, which is no reading
        assert not db.execute("SELECT 1 FROM reading").fetchone()


def test_a_broken_comic_is_listed_without_pages(reader, store, library):
    (library / "broken.cbz").write_bytes(b"nothing")
    scan(store, library.parent)
    [entry] = reader.feed("/opds/search?q=broken").iter(A + "entry")
    assert STREAM not in links(entry) and GET in links(entry)


def test_downloading_a_file_with_an_odd_name(reader, store, library):
    make_comic(library / "Ünï #1 100%.cbz")
    scan(store, library.parent)
    [entry] = reader.feed("/opds/search?q=100").iter(A + "entry")
    assert reader.http.get(links(entry)[GET]).status_code == 200


def test_books(reader, store, library):
    epub(library / "A book.epub", {"a.xhtml": "<p>Words</p>"}, metadata="<dc:title>A book</dc:title>")
    scan(store, library.parent)
    [entry] = reader.feed("/opds/search?q=book").iter(A + "entry")
    link = next(li for li in entry.findall(A + "link") if li.get("rel") == GET)
    assert link.get("type") == "application/epub+zip" and STREAM not in links(entry)


def test_someone_who_may_not_download(signed, kid, kids, store, library):
    epub(library / "A book.epub", {"a.xhtml": "<p>Words</p>"}, metadata="<dc:title>A book</dc:title>")
    scan(store, library.parent)
    give(signed, kid, *(r["id"] for r in rows(store).values()))
    assert kids.names("/opds/recent") and "A book" not in kids.names("/opds/recent") and not kids.names("/opds/search?q=book")
    [entry] = kids.feed("/opds/search?q=good").iter(A + "entry")
    assert STREAM in links(entry) and GET not in links(entry)
    assert kids.http.get(f"/opds/comics/{rows(store)['Good, Vol. 1']['id']}/file/x").status_code == 403
    signed.put(f"/api/users/{kid.id}", json={"download": True})
    assert "A book" in kids.names("/opds/recent")


def test_nothing_tells_of_a_hidden_comic(signed, kid, kids, store):
    ids = {name: r["id"] for name, r in rows(store).items()}
    give(signed, kid, ids["Other Vol. 3"])
    seen, todo = {}, ["/opds"]
    while todo:
        address = todo.pop()
        seen[address] = kids.http.get(address).text
        root = ET.fromstring(seen[address])
        todo += [href for li in root.iter(A + "link") if (href := li.get("href")) not in seen and "atom+xml" in li.get("type", "") and "{" not in href]
    assert len(seen) > 6 and any("Other Vol. 3" in text for text in seen.values())
    for text in [*seen.values(), kids.http.get("/opds/search?q=good").text]:
        assert ids["Good, Vol. 1"] not in text and "An Author" not in text and "Good" not in text
    for path in ("cover", "pages/0", "file/good.cbz"):
        hidden, unknown = (kids.http.get(f"/opds/comics/{key}/{path}") for key in (ids["Good, Vol. 1"], "none"))
        assert (hidden.status_code, hidden.text) == (unknown.status_code, unknown.text) and hidden.status_code in (403, 404)
    assert kids.http.get("/opds/series/volumes", params={"library": "main", "key": "good"}).status_code == 404


def test_collections_and_continue_reading(reader, signed, store):
    ids = {name: r["id"] for name, r in rows(store).items()}
    mine = signed.post("/api/collections", json={"name": "Mine"}).json()["id"]
    for name in ("Other Vol. 3", "Good, Vol. 1"):
        signed.put(f"/api/collections/{mine}/comics/{ids[name]}")
    signed.put(f"/api/comics/{ids['Other Vol. 3']}/place", json={"page": 1})
    assert reader.names() == ["Continue reading", "Recently added", "Collections", "Comics"]
    assert reader.names(reader.follow("/opds", "Continue reading")) == ["Other Vol. 3"]
    assert reader.names(reader.follow("/opds", "Collections", "Mine")) == ["Other Vol. 3", "Good, Vol. 1"]
    assert reader.http.get("/opds/collections/none").status_code == 404


def many(store, count):
    """More titles than anyone has files for in a test."""
    with store.db() as db:
        db.executemany("INSERT INTO comics (id, path, size, mtime, fingerprint, title, series, series_index, added) VALUES (?,?,1,1,?,?,?,?,?)",
                       [(f"m{n}", f"{n}.cbz", f"f{n}", f"{'ABÉ7あ'[n % 5]} title {n}", f"{'ABÉ7あ'[n % 5]} set {n // 20 * 5 + n % 5}", n, time.time() - n) for n in range(count)])


def test_long_lists_come_by_letter_and_in_parts(reader, store):
    many(store, 2000)
    top = reader.follow("/opds", "Comics", "Titles")
    letters = reader.names(top)
    assert letters == ["A", "B", "E", "G", "O", "0–9", "Other"]      # é is an e
    found = [reader.all(reader.follow(top, letter)) for letter in letters]
    assert [len(f) for f in found] == [400, 400, 400, 1, 1, 400, 400] and len({t for f in found for t in f}) == 2002
    assert found[0][:2] == ["A title 0", "A title 5"] and found[0][-1] == "A title 1995"
    first = reader.feed(reader.follow(top, "A"))
    assert (first.findtext(O + "totalResults"), first.findtext(O + "itemsPerPage"), first.findtext(O + "startIndex")) == ("400", "50", "1")
    assert reader.names(reader.follow("/opds", "Comics", "Series"))[0] == "A"
    assert len(reader.all("/opds/recent")) == 500       # as far back as anyone looks


def test_a_page_past_the_end_and_what_is_no_page(reader):
    assert reader.names("/opds/recent?page=9") == []
    assert reader.http.get("/opds/recent?page=0").status_code == 422
    assert reader.http.get("/opds/recent?library=none").status_code == 404


def test_searching(reader):
    found = links(reader.feed())
    assert found["search"]
    described = reader.http.get("/opds/search.xml")
    assert described.headers["content-type"].startswith("application/opensearchdescription+xml")
    template = ET.fromstring(described.content).find(O + "Url").get("template")
    for words, titles in (("GOOD", ["Good, Vol. 1"]), ("author good", ["Good, Vol. 1"]), ("other 3", ["Other Vol. 3"]), ("nothing", []), ("", [])):
        assert reader.names(template.replace("{searchTerms}", words)) == titles
    assert reader.names("/opds/search?q=%25") == []


def test_names_that_xml_cannot_hold(reader, signed, store):
    with store.db() as db:
        db.execute("UPDATE comics SET title='A \x0b & <b> ]]>', series='\x01S' WHERE title LIKE 'Good%'")
    assert "A  & <b> ]]>" in reader.names("/opds/recent")
    assert "S" in reader.names(reader.follow("/opds", "Comics", "Series"))


def test_the_search_description_has_plain_names(reader):
    """KOReader looks for them as they are, without a namespace's prefix."""
    text = reader.http.get("/opds/search.xml").text
    assert "<OpenSearchDescription xmlns=" in text and "<Url " in text and "opensearch:" not in text


def test_a_library_has_no_empty_lists(reader, store):
    names = reader.names("/opds/libraries/main")
    assert names == ["Series", "Titles", "Authors", "Recently added"]
    with store.db() as db:
        db.execute("UPDATE comics SET series=''")
        db.execute("DELETE FROM comic_authors")
    names = reader.names("/opds/libraries/main")
    assert names == ["Titles", "Recently added"]


def test_two_collections_of_one_name(reader, signed, store, library):
    make_comic(library.parent / "books" / "Novel.cbz", colour=77)
    books = store.name_library("Books", folder="books")
    scan(store, library.parent, books)
    ids = {name: r["id"] for name, r in rows(store).items()}
    for name, where, title in (("Mine", "main", "Other Vol. 3"), ("mine", books, "Novel"), ("Alone", books, "Novel")):
        key = signed.post("/api/collections", json={"name": name, "library": where}).json()["id"]
        assert signed.put(f"/api/collections/{key}/comics/{ids[title]}").status_code == 204
    assert sorted(reader.names(reader.follow("/opds", "Collections"))) == ["Alone", "Mine (Comics)", "mine (Books)"]
