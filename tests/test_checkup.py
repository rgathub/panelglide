"""What in the libraries needs a look: titles that are there twice, files that are gone or broken, and details that are missing."""
import shutil

import pytest
from helpers import Detector, Looker, make_comic, person, rows, titles

from panelglide import worker
from panelglide.checkup import bare
from panelglide.scan import scan
from panelglide.scanner import Scanner

OPF = """<package xmlns='http://www.idpf.org/2007/opf' xmlns:dc='http://purl.org/dc/elements/1.1/'><metadata>
<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator>{more}</metadata></package>"""
made = iter(range(10, 250))


@pytest.fixture
def client(checkup_client):
    return checkup_client


def add(library, folder, title, author="Ann Ott", number=None, file=None):
    """A title of its own folder, with a file that is like no other."""
    place = library / f"at {folder}"
    make_comic(place / "it.cbz", colour=next(made))
    if file:
        shutil.copyfile(file, place / "it.cbz")
    more = "" if number is None else f"<meta name='calibre:series' content='S'/><meta name='calibre:series_index' content='{number}'/>"
    (place / "metadata.opf").write_text(OPF.format(title=title, author=author, more=more), "utf-8")
    return place / "it.cbz"


def look(client, **query):
    r = client.get("/api/checkup", params=query)
    assert r.status_code == 200, r.text
    return r.json()


def twice(client, **query):
    return [sorted(c["path"].split("/")[0].removeprefix("at ") for c in group) for group in look(client, **query)["twice"]]


@pytest.fixture
def rescan(store, library):
    return lambda: scan(store, library.parent)


@pytest.mark.parametrize("a, b, same", [
    ("Pokémon: The Movie", "POKEMON – the movie!", True), ("Vol. 1", "Vol. 2", False), ("がく", "かく", False), ("???", "!!!", False), ("Straße", "STRASSE", True),
    ("Ａｋｉｒａ", "Akira", True), ("कि", "का", False), ("C++", "C", False)])
def test_the_same_name(a, b, same):
    assert (bare(a) == bare(b)) == same


def test_two_three_and_more(client, library, rescan):
    add(library, "a", "The Émigré"), add(library, "b", "the emigre."), add(library, "c", "Other"), add(library, "d", "The Émigré", author="Bo Ek")
    rescan()
    assert twice(client) == [["a", "b"]]
    add(library, "e", "The Emigré"), add(library, "f", "The Émigré!")
    rescan()
    assert twice(client) == [["a", "b", "e", "f"]]
    copy = look(client)["twice"][0][0]
    assert {"id", "title", "authors", "library", "path", "size", "page_count", "publisher", "published", "isbn", "language", "place", "finished", "cover_version"} <= set(copy)


def test_volumes_are_not_copies(client, library, rescan):
    add(library, "a", "Saga", number=1), add(library, "b", "Saga", number=2), add(library, "c", "Saga")
    rescan()
    assert twice(client) == []
    add(library, "d", "Saga", number=2)
    rescan()
    assert twice(client) == [["b", "d"]]


def test_one_that_has_no_number(client, library, rescan):
    add(library, "a", "Saga", number=1), add(library, "b", "Saga")
    rescan()
    assert twice(client) == [["a", "b"]]


def test_the_very_same_file(client, library, rescan):
    file = add(library, "a", "One name")
    add(library, "b", "Another name", author="Bo Ek", file=file)
    add(library, "c", "Another name", author="Bo Ek")
    rescan()
    assert twice(client) == [["a", "b", "c"]]


def test_a_comic_and_a_book_are_two_things(client, store, library, rescan):
    add(library, "a", "Dune"), add(library, "b", "Dune")
    rescan()
    with store.db() as db:
        db.execute("UPDATE comics SET kind='book' WHERE path LIKE 'at a/%'")
    assert twice(client) == []


def test_copies_in_several_libraries(client, store, library, rescan):
    add(library, "a", "Dune"), add(library.parent / "more", "b", "Dune")
    more = client.post("/api/libraries", json={"name": "More", "folder": "more"}).json()["id"]
    rescan()
    scan(store, library.parent, more)
    assert twice(client) == [["a", "b"]] and twice(client, library="main") == [] and twice(client, library=more) == []
    client.delete(f"/api/libraries/{more}")
    assert twice(client) == []
    assert client.get("/api/checkup", params={"library": "none"}).status_code == 404


def test_keep_all(client, library, rescan):
    add(library, "a", "Dune"), add(library, "b", "Dune"), add(library, "c", "Dune"), add(library, "x", "Else"), add(library, "y", "Else")
    rescan()
    group = next(g for g in look(client)["twice"] if g[0]["title"] == "Dune")
    assert client.put("/api/checkup/kept", json={"comics": [c["id"] for c in group]}).status_code == 204
    assert twice(client) == [["x", "y"]]
    # One goes, and comes back: still meant to be so
    key = client.post("/api/trash", json={"comics": [group[0]["id"]]}).json()["moved"][0]["key"]
    assert twice(client) == [["x", "y"]]
    client.post("/api/trash/back", json={"keys": [key]})
    assert twice(client) == [["x", "y"]]
    # Another copy is news
    add(library, "d", "Dune")
    rescan()
    assert ["a", "b", "c", "d"] in twice(client)


def test_settling_a_group_in_steps(client, library, rescan):
    add(library, "a", "Dune"), add(library, "b", "Dune"), add(library, "c", "Dune")
    rescan()
    ids = [c["id"] for c in look(client)["twice"][0]]
    client.post("/api/trash", json={"comics": ids[:1]})
    assert len(look(client)["twice"][0]) == 2
    client.post("/api/trash", json={"comics": ids[1:2]})
    assert look(client)["twice"] == []


def test_files_that_are_gone(client, store, library, rescan):
    file = add(library, "a", "Dune")
    add(library, "b", "Dune")
    rescan()
    file.unlink()
    rescan()
    found = look(client)
    assert [(g["title"], g["path"]) for g in found["gone"]] == [("Dune", "at a/it.cbz")] and found["twice"] == []
    assert client.post("/api/comics/clear", json={"comics": [found["gone"][0]["id"]]}).json() == {"cleared": 1}
    assert look(client)["gone"] == []


def test_what_cannot_be_read(client, store, library, rescan):
    (library / "broken.epub").write_bytes(b"not a book")
    make_comic(library / "bad/bad.cbz", bad=1)
    rescan()
    with store.db() as db:
        db.execute("UPDATE comics SET state='failed', error='Page 2 is broken' WHERE path='bad/bad.cbz'")
    found = look(client)
    assert [(f["library"], f["path"], f["size"]) for f in found["broken"]] == [("main", "broken.epub", 10)]
    assert [(f["path"], f["error"]) for f in found["failed"]] == [("bad/bad.cbz", "Page 2 is broken")]
    client.post("/api/trash", json={"left_out": [{"library": "main", "path": "broken.epub"}]})
    assert look(client)["broken"] == [] and not (library / "broken.epub").exists()


def test_missing_details(client, library, rescan):
    rescan()
    before = look(client)["lacks"]["main"]
    add(library, "a", "Dune")
    (library / "at a/cover.jpg").write_bytes(b"x")
    add(library, "b", "Else")
    rescan()
    now = look(client)["lacks"]["main"]
    assert {k: now[k] - before.get(k, 0) for k in ("publisher", "cover", "year")} == {"publisher": 2, "cover": 1, "year": 2} and now.get("author", 0) == before.get("author", 0)
    # The library can show the same ones
    assert sum("cover" in c["lacks"] for c in client.get("/api/comics").json()) == now["cover"]


def test_only_the_admin(client, rescan):
    rescan()
    ann = person(client)
    assert ann.get("/api/checkup").status_code == 403 and titles(ann)


def test_copies_of_two_volumes_say_which(client, library, rescan):
    for number in (1, 2):
        for folder in ("a", "b"):
            add(library, f"at {folder}{number}", "Saga", number=number)
    rescan()
    assert sorted([c["series_index"] for c in group] for group in look(client)["twice"]) == [[1, 1], [2, 2]]


def pages(client):
    return {one["title"]: one["pages"] for one in look(client)["pages"]}


def find(store, library):
    while comic := store.claim():
        worker.process(store, library.parent, comic, Detector())


def test_pages_that_cannot_be_read(client, store, library, rescan):
    make_comic(library / "bad/Bad.cbz", pages=4, bad=2, colour=next(made))
    rescan()
    assert look(client)["pages"] == []       # nobody looked yet
    store.set_finding(True)
    find(store, library)
    assert pages(client) == {"Bad": [[3, "2.png"]]}
    assert client.get("/api/checkup", params={"library": "main"}).json()["pages"][0]["path"] == "bad/Bad.cbz"
    # A better copy takes its place
    make_comic(library / "bad/Bad.cbz", pages=5, colour=next(made))
    rescan()
    assert pages(client) == {}
    find(store, library)
    assert pages(client) == {}


def test_those_of_magazines_and_magazines_without_columns(client, store, library, rescan):
    make_comic(library / "m/Monthly.cbz", pages=3, bad=1, colour=next(made))
    make_comic(library / "m/Weekly.cbz", pages=3, colour=next(made))
    rescan()
    store.say_magazine([rows(store)[name]["id"] for name in ("Monthly", "Weekly")], True)
    store.ask_columns(rows(store)["Monthly"]["id"])
    worker.read_magazine(store, library.parent, store.claim_magazine(), Looker(), None)
    assert pages(client) == {"Monthly": [[2, "1.png"]]} and look(client)["columns"] == []
    store.ask_columns(rows(store)["Weekly"]["id"])
    store.fail_columns(store.claim_magazine(), "its pages take too long to be read")
    assert [(one["title"], one["error"]) for one in look(client)["columns"]] == [("Weekly", "its pages take too long to be read")]
    store.say_magazine([rows(store)["Weekly"]["id"]], False)
    assert look(client)["columns"] == []


def test_titles_done_before_the_app_kept_their_pages(client, store, library, rescan):
    make_comic(library / "bad/Bad.cbz", pages=4, bad=2, colour=next(made))
    make_comic(library / "m/Monthly.cbz", pages=3, bad=1, colour=next(made))
    rescan()
    store.say_magazine([rows(store)["Monthly"]["id"]], True)
    store.ask_columns(rows(store)["Monthly"]["id"])
    worker.read_magazine(store, library.parent, store.claim_magazine(), Looker(), None)
    store.set_finding(True)
    find(store, library)
    found = pages(client)
    with store.db() as db:
        db.execute("DELETE FROM damaged")
    assert pages(client) == {}
    store.know_damaged()
    assert pages(client) == found == {"Bad": [[3, "2.png"]], "Monthly": [[2, "1.png"]]}
    with store.db() as db:
        before = db.execute("SELECT count(*) FROM damaged").fetchone()[0]
        db.execute("UPDATE damaged SET pages='[]'")
    store.know_damaged()       # what is known is not read again
    assert pages(client) == {} and before > 2


def test_a_scan_looks_for_them(client, store, library):
    make_comic(library / "bad/Bad.cbz", pages=4, bad=2, colour=next(made))
    scanner = Scanner(store, library.parent)
    scanner.run()
    store.set_finding(True)
    find(store, library)
    with store.db() as db:
        db.execute("DELETE FROM damaged")
    scanner.run()
    assert pages(client) == {"Bad": [[3, "2.png"]]}


def forget_damaged(store):
    with store.db() as db:
        db.execute("DELETE FROM damaged")


@pytest.fixture
def bad(store, library, rescan):
    make_comic(library / "bad/Bad.cbz", pages=4, bad=2, colour=next(made))
    rescan()
    store.set_finding(True)
    find(store, library)
    forget_damaged(store)
    return rows(store)["Bad"]["id"]


def test_panels_from_before_files_had_a_fingerprint_count_whatever_their_date(client, store, bad):
    saved = store.read_panels(bad)
    del saved["comic"]["fingerprint"]
    saved["comic"]["mtime"] -= 100
    store.write_json(store.panels / f"{bad}.json", saved)
    store.know_damaged()
    assert pages(client) == {"Bad": [[3, "2.png"]]}


def test_panels_of_another_file_say_nothing(client, store, bad):
    saved = store.read_panels(bad)
    store.write_json(store.panels / f"{bad}.json", {**saved, "comic": {**saved["comic"], "fingerprint": "other"}})
    store.know_damaged()
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM damaged d JOIN comics c ON c.fingerprint=d.fingerprint WHERE c.id=?", (bad,)).fetchone()


def test_what_could_not_be_read_this_time_is_read_the_next(client, store, bad, monkeypatch):
    def refused(*_):
        raise PermissionError
    with monkeypatch.context() as m:
        m.setattr(store, "read_panels", refused)
        store.know_damaged()
    assert pages(client) == {}
    store.know_damaged()
    assert pages(client) == {"Bad": [[3, "2.png"]]}


def test_a_magazine_that_keeps_its_columns_is_not_without(client, store, library, rescan):
    make_comic(library / "m/Monthly.cbz", pages=3, colour=next(made))
    rescan()
    key = rows(store)["Monthly"]["id"]
    store.say_magazine([key], True)
    store.ask_columns(key)
    worker.read_magazine(store, library.parent, store.claim_magazine(), Looker(), None)
    store.ask_columns(key)
    store.fail_columns(store.claim_magazine(), "no luck")
    assert look(client)["columns"] == []


def test_it_looks_only_once_at_the_same_time(store, library):
    scanner, calls = Scanner(store, library.parent), []

    def slow():
        calls.append(1)
        scanner._know_damaged()
    store.know_damaged = slow
    scanner._know_damaged()
    assert calls == [1]
