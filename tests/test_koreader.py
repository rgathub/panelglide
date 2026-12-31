"""KOReader keeps its place here, with its own sync."""
import hashlib
import time

import pytest
from epubs import epub, jpeg
from fastapi.testclient import TestClient
from helpers import give, rows, sign_in

from panelglide import koreader
from panelglide.busy import READING
from panelglide.scan import scan

ONE = "<h1>One</h1><p>First of all.</p><div><p>Second.</p><p>Third <i>words</i>.</p></div>"
TWO = "<p>Fourth.</p><section><p>Fifth.</p><ul><li>Sixth</li><li>Seventh</li></ul></section>"


def samples(path):
    """As KOReader's util.partialMD5 has it."""
    found = hashlib.md5()
    with open(path, "rb") as f:
        for at in (0, *(1024 << 2 * i for i in range(11))):
            f.seek(at)
            if not (sample := f.read(1024)):
                break
            found.update(sample)
    return found.hexdigest()


class Device:
    def __init__(self, app, key, name="Kobo"):
        self.http, self.name = TestClient(app), name
        self.http.headers.update({"x-auth-user": "x", "x-auth-key": hashlib.md5(key.encode()).hexdigest(), "accept": "application/vnd.koreader.v1+json"})

    def push(self, document, progress, percentage, **more):
        body = {"document": document, "progress": str(progress), "percentage": percentage, "device": self.name, "device_id": f"id of {self.name}", **more}
        answer = self.http.put("/koreader/syncs/progress", json=body)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def pull(self, document):
        answer = self.http.get(f"/koreader/syncs/progress/{document}")
        assert answer.status_code == 200, answer.text
        return answer.json()


@pytest.fixture
def signed(client):
    sign_in(client)
    return client


@pytest.fixture
def kobo(signed, store):
    return Device(signed.app, store.add_key("admin", "Kobo", None)["key"])


@pytest.fixture
def book(signed, store, library):
    """Its id, and what KOReader calls its file."""
    path = epub(library / "book.epub", {"a.xhtml": ONE, "b.xhtml": TWO}, metadata="<dc:title>Book</dc:title>") or library / "book.epub"
    scan(store, library.parent)
    koreader.learn(store, signed.folders)
    return rows(store)["Book"]["id"], samples(path)


@pytest.fixture(autouse=True)
def folders(client, library):
    from panelglide.libraries import Folders
    client.folders = Folders(library.parent)


def place(signed, comic):
    return signed.get(f"/api/comics/{comic}").json()["place"]


def test_what_koreader_calls_a_file(tmp_path):
    for size in (0, 10, 1024, 1500, 70_000, 5_000_000):
        path = tmp_path / str(size)
        path.write_bytes(bytes(i * 7 % 251 for i in range(size)))
        assert koreader.name_of(path) == samples(path)


def test_from_koreader_to_the_paragraph(kobo, signed, book):
    comic, document = book
    for progress, page, panel in (("/body/DocFragment[1]/body/h1/text().0", 0, 0), ("/body/DocFragment[1]/body/p/text().4", 0, 1),
                                  ("/body/DocFragment[1]/body/div/p[2]/i/text().3", 0, 4), ("/body/DocFragment[2]/body/section/ul/li[2]/text().1", 1, 3),
                                  ("/body/DocFragment[2]/body/section/table/tr/td", 1, 1), ("/body/DocFragment[2].0", 1, 0)):
        kobo.push(document, progress, 0.4)
        found = place(signed, comic)
        assert (found["page"], found["panel"]) == (page, panel), progress
        assert 0 <= found["share"] < 1 and (found["share"] > .45) == (page == 1)


def test_an_odd_position_is_found_by_how_far_it_is(kobo, signed, book):
    comic, document = book
    for progress in ("", "17", "/body/DocFragment[99]/body/p", "/body/DocFragment[x]/body", "\x00", "/" * 1999):
        kobo.push(document, progress, 0.9)
        assert place(signed, comic)["page"] == 1, progress
        kobo.push(document, progress, 0.01)
        assert place(signed, comic)["page"] == 0, progress


def test_from_panelglide_to_koreader(kobo, signed, book):
    comic, document = book
    assert kobo.pull(document) == {}
    signed.put(f"/api/comics/{comic}/place", json={"page": 1, "panel": 3, "share": .8})
    found = kobo.pull(document)
    assert found["progress"] == "/body/DocFragment[2]/body/section[1]/ul[1]/li[2].0" and found["percentage"] == .8
    assert found["device"] == "PanelGlide" and found["document"] == document and found["timestamp"] == pytest.approx(time.time(), abs=9)
    kobo.push(document, found["progress"], .8)
    assert (place(signed, comic)["page"], place(signed, comic)["panel"]) == (1, 3)


def test_what_koreader_counts_too(kobo, signed, store, library):
    """It has a fragment for everything in the reading order, even what it cannot show."""
    path = library / "odd.epub"
    epub(path, {"a.xhtml": "<p>One</p>", "b.xhtml": "<p>Two</p>"}, {"p.jpg": b"x"}, metadata="<dc:title>Odd</dc:title>", spine=["a.xhtml", "p.jpg", "b.xhtml"])
    scan(store, library.parent)
    koreader.learn(store, signed.folders)
    comic, document = rows(store)["Odd"]["id"], samples(path)
    for fragment, page in ((1, 0), (3, 1), (2, 1)):
        kobo.push(document, f"/body/DocFragment[{fragment}]/body/p/text().1", .5)
        assert place(signed, comic)["page"] == page, fragment
    signed.put(f"/api/comics/{comic}/place", json={"page": 1})
    assert kobo.pull(document)["progress"] == "/body/DocFragment[3]/body/p[1].0"


def test_two_koreaders_agree_exactly(kobo, signed, store, book):
    comic, document = book
    other = Device(signed.app, store.add_key("admin", "Phone", None)["key"], "Phone")
    kobo.push(document, "/body/DocFragment[1]/body/p/text().9", 0.123)
    found = other.pull(document)
    assert (found["progress"], found["percentage"], found["device"], found["device_id"]) == ("/body/DocFragment[1]/body/p/text().9", 0.123, "Kobo", "id of Kobo")
    signed.put(f"/api/comics/{comic}/place", json={"page": 1, "panel": 0, "share": .6})
    assert other.pull(document)["device"] == "PanelGlide"
    signed.put(f"/api/comics/{comic}/finished", json={"finished": False})      # marked as unread
    assert other.pull(document) == {}


def test_a_comic_goes_by_its_pages(kobo, signed, store, library):
    koreader.learn(store, signed.folders)
    comic = rows(store)["Good, Vol. 1"]
    document = samples(library / comic["path"])
    kobo.push(document, 1, .5)
    assert place(signed, comic["id"]) == {"page": 0, "panel": 0}
    signed.put(f"/api/comics/{comic['id']}/place", json={"page": 1})
    found = kobo.pull(document)
    assert (found["progress"], found["percentage"]) == ("2", 1)


@pytest.fixture
def drawn(signed, store, library):
    """A comic that is an EPUB. Its first document has two pages, its third fragment is none, and its last one is a picture alone."""
    path = library / "drawn.epub"
    documents = {"a.xhtml": '<div><img src="p0.jpg"/></div><div><p><img src="p1.jpg"/></p></div>', "text.xhtml": "<p>By no one</p>",
                 **{f"d{n}.xhtml": f'<svg><image xlink:href="p{n}.jpg"/></svg>' for n in range(2, 9)}}
    epub(path, documents, {f"p{n}.jpg": jpeg("noise") for n in range(10)}, metadata="<dc:title>Drawn</dc:title>",
         spine=["a.xhtml", "d2.xhtml", "text.xhtml", *(f"d{n}.xhtml" for n in range(3, 9)), "p9.jpg"])
    scan(store, library.parent)
    koreader.learn(store, signed.folders)
    comic = rows(store)["Drawn"]
    assert comic["kind"] == "comic"
    return comic["id"], samples(path)


def test_a_comic_that_is_an_epub_has_positions(kobo, signed, drawn):
    """KOReader opens it as a book, which has no numbers for its pages."""
    comic, document = drawn
    for progress, page in (("/body/DocFragment[1]/body/div[1]/img.0", 0), ("/body/DocFragment[1]/body/div[2]/p/img.0", 1), ("/body/DocFragment[1].0", 0),
                           ("/body/DocFragment[2]/body/svg/image.0", 2), ("/body/DocFragment[3]/body/p/text().2", 3), ("/body/DocFragment[4]/body.0", 3),
                           ("/body/DocFragment[10].0", 9)):
        kobo.push(document, progress, .4)
        assert place(signed, comic) == {"page": page, "panel": 0}, progress
    for page, progress in ((0, "/body/DocFragment[1]/body.0"), (1, "/body/DocFragment[1]/body/div[2]/p[1]/img[1].0"), (2, "/body/DocFragment[2]/body.0"),
                           (3, "/body/DocFragment[4]/body.0"), (9, "/body/DocFragment[10]/body.0")):
        signed.put(f"/api/comics/{comic}/place", json={"page": page})
        found = kobo.pull(document)
        assert (found["progress"], found["percentage"]) == (progress, (page + 1) / 10)
        kobo.push(document, progress, .4)
        assert place(signed, comic)["page"] == page
    signed.put(f"/api/comics/{comic}/finished", json={"finished": True})
    assert kobo.pull(document)["progress"] == "/body/DocFragment[10]/body.0"


def test_text_between_the_pages_of_a_comic(tmp_path):
    body = "<p>a</p>" + "".join(f'<div><p>Picture</p><img src="p{n}.jpg"/></div><p>b</p><p>c</p>' for n in range(3))
    path = epub(tmp_path / "x.epub", {"a.xhtml": body, "b.xhtml": '<img src="p3.jpg"/>'}, {f"p{n}.jpg": jpeg() for n in range(4)})
    for way, page in (("p[1]/text().0", 0), ("div[1]", 0), ("p[2]", 0), ("p[3]", 0), ("div[2]", 1), ("div[2]/p/text().3", 0), ("div[2]/img", 1), ("p[5]/text()[1].0", 1),
                      ("div[3]/img", 2), ("p[7]", 2)):
        assert koreader.to_page(path, f"/body/DocFragment[1]/body/{way}", 0) == page, way


def test_an_odd_position_in_a_comic_that_is_an_epub(kobo, signed, drawn):
    comic, document = drawn
    for progress in ("", "17", "/body/DocFragment[99]/body/p", "\x00"):
        kobo.push(document, progress, .55)
        assert place(signed, comic)["page"] == 5, progress


def test_what_is_no_text_after_the_last_part(kobo, signed, store, library):
    path = library / "odd.epub"
    epub(path, {"a.xhtml": "<p>One</p>", "b.xhtml": "<p>Two</p>"}, {"p.jpg": b"x"}, metadata="<dc:title>Odd</dc:title>", spine=["a.xhtml", "b.xhtml", "p.jpg"])
    scan(store, library.parent)
    koreader.learn(store, signed.folders)
    comic, document = rows(store)["Odd"]["id"], samples(path)
    signed.put(f"/api/comics/{comic}/place", json={"page": 1})
    assert kobo.pull(document)["progress"] == "/body/DocFragment[2]/body/p[1].0"
    signed.put(f"/api/comics/{comic}/finished", json={"finished": True})
    assert kobo.pull(document)["progress"] == "/body/DocFragment[2]/body/p[1].0"


def test_a_document_as_deep_as_none_is(tmp_path):
    path = epub(tmp_path / "deep.epub", {"a.xhtml": "<p>One</p>" + "<x>" * 20_000 + "</y>" * 20_000 + "<p>a</p>" * 2000}, metadata="") or tmp_path / "deep.epub"
    began = time.process_time()
    assert koreader.to_pointer(path, 0, 0) == "/body/DocFragment[1]/body/p[1].0"
    assert koreader.to_place(path, "/body/DocFragment[1]/body/p[1]/text().0", .1)[:2] == (0, 0)
    assert time.process_time() - began < 3


def test_a_place_from_before_the_file_was_known(kobo, signed, store, library):
    path = library / "new.epub"
    epub(path, {"a.xhtml": ONE, "b.xhtml": TWO}, metadata="<dc:title>New</dc:title>")
    scan(store, library.parent)
    comic, document = rows(store)["New"]["id"], samples(path)
    kobo.push(document, "/body/DocFragment[2]/body/p/text().0", .5)
    koreader.learn(store, signed.folders)
    other = Device(signed.app, store.add_key("admin", "Phone", None)["key"], "Phone")
    assert other.pull(document)["progress"] == "/body/DocFragment[2]/body/p/text().0"
    signed.put(f"/api/comics/{comic}/finished", json={"finished": False})      # marked as unread
    assert other.pull(document) == {}


def test_a_comic_whose_file_is_away(kobo, signed, store, library):
    koreader.learn(store, signed.folders)
    comic = rows(store)["Good, Vol. 1"]
    document = samples(library / comic["path"])
    (library / comic["path"]).rename(library / "away")
    kobo.push(document, 2, .5)
    with store.db() as db:
        assert db.execute("SELECT page FROM progress").fetchone()[0] == 1


def finishes(store):
    with store.db() as db:
        return db.execute("SELECT count(*) FROM finishes").fetchone()[0]


def test_the_end_finishes_it_once(kobo, signed, store, book):
    comic, document = book
    for _ in range(2):
        kobo.push(document, "/body/DocFragment[2]/body/section/ul/li[2]/text().1", 1)
        assert signed.get(f"/api/comics/{comic}").json()["finished"] and finishes(store) == 1
    kobo.push(document, "/body/DocFragment[2]/body/p/text().0", .5)      # reads on, or again
    assert not signed.get(f"/api/comics/{comic}").json()["finished"]
    signed.put("/api/me/preferences", json={"near_end": False})
    kobo.push(document, "/body/DocFragment[2]/body/section/ul/li[2]/text().1", 1)
    assert not signed.get(f"/api/comics/{comic}").json()["finished"] and finishes(store) == 1


def test_a_finished_one_is_at_its_end(kobo, signed, book):
    comic, document = book
    signed.put(f"/api/comics/{comic}/finished", json={"finished": True})
    found = kobo.pull(document)
    # Without a position, KOReader would go to the beginning
    assert (found["percentage"], found["progress"]) == (1, "/body/DocFragment[2]/body/section[1]/ul[1]/li[2].0")


def test_no_time_is_counted(kobo, store, book):
    kobo.push(book[1], "", .5)
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM reading").fetchone()


def test_by_the_name_of_the_file(kobo, signed, book):
    document = hashlib.md5(b"book.epub").hexdigest()
    kobo.push(document, "/body/DocFragment[2]/body/p/text().0", .5)
    assert place(signed, book[0])["page"] == 1


def test_a_file_that_is_not_in_the_library(kobo):
    assert kobo.pull("0" * 32) == {}
    kobo.push("0" * 32, "/body/DocFragment[3]", .25)
    assert kobo.pull("0" * 32)["percentage"] == .25


def test_nothing_tells_of_a_hidden_book(signed, kid, store, book):
    comic, document = book
    theirs = Device(signed.app, store.add_key(kid.id, "Kobo", None)["key"])
    assert theirs.pull(document) == theirs.pull("0" * 32) == {}
    known, unknown = theirs.push(document, "/body/DocFragment[2]", .5), theirs.push("0" * 32, "/body/DocFragment[2]", .5)
    assert known.keys() == unknown.keys()
    assert theirs.pull(document)["percentage"] == theirs.pull("0" * 32)["percentage"]
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM progress").fetchone()
    give(signed, kid, comic)
    theirs.push(document, "/body/DocFragment[2]", .5)
    assert place(kid, comic)["page"] == 1 and place(signed, comic) is None


def test_files_are_learned_when_they_are_downloaded_or_asked_for(signed, store, library):
    key = store.add_key("admin", "Kobo", None)["key"]
    comics = rows(store)
    good, other = (samples(library / comics[t]["path"]) for t in ("Good, Vol. 1", "Other Vol. 3"))

    def known():
        with store.db() as db:
            return {r[0] for r in db.execute("SELECT sum FROM files WHERE sum IS NOT NULL")}
    app = TestClient(signed.app)
    app.get(f"/opds/comics/{comics['Good, Vol. 1']['id']}/file/x", auth=("x", key))
    assert known() == {good}
    kobo = Device(signed.app, key)
    assert kobo.pull(other) == {}
    until = time.time() + 5
    while other not in known() and time.time() < until:
        time.sleep(.02)
    assert known() == {good, other}


def test_what_is_refused(kobo, signed):
    fine = {"document": "0" * 32, "progress": "1", "percentage": .5, "device": "x", "device_id": "x"}
    for wrong in ({"document": ""}, {"document": "x" * 101}, {"progress": "x" * 5000}, {"percentage": "much"}, {"device": "x" * 500}):
        assert kobo.http.put("/koreader/syncs/progress", json={**fine, **wrong}).status_code == 422
    assert kobo.http.put("/koreader/syncs/progress", json={**fine, "percentage": 1.0000001, "metadata": {"title": "x"}}).status_code == 200
    app = TestClient(signed.app)
    for answer in (app.get("/koreader/users/auth"), app.post("/koreader/users/create", json={"username": "x", "password": "y"})):
        assert answer.status_code in (401, 402) and "Settings, Account" in answer.json()["message"]       # which KOReader shows


def test_there_is_a_limit_to_what_is_kept(kobo, store, monkeypatch):
    monkeypatch.setattr(koreader, "MOST", 3)
    for n in range(5):
        kobo.push(str(n), "1", .5)
    assert [bool(kobo.pull(str(n))) for n in range(5)] == [False, False, True, True, True]


def test_when_too_many_books_are_read_the_place_is_kept_for_the_next_time(kobo, signed, store, book, monkeypatch):
    comic, document = book
    monkeypatch.setattr(READING, "wait", .05)
    for _ in range(4):
        READING.free.acquire()
    try:
        kobo.push(document, "/body/DocFragment[2]/body/p.0", .5)
        assert kobo.pull(document)["percentage"] == .5 and place(signed, comic) is None
        store.save_place("admin", comic, 1, 1)
        assert kobo.http.get(f"/koreader/syncs/progress/{document}").status_code == 429
    finally:
        for _ in range(4):
            READING.free.release()
    assert kobo.pull(document)["percentage"] > 0
    kobo.push(document, "/body/DocFragment[2]/body/p.0", .5)
    assert place(signed, comic)["page"] == 1
