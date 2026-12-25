"""What in the libraries needs a look: titles that are there twice, files that are gone or broken, and details that are missing."""
import shutil

import pytest
from fastapi.testclient import TestClient
from test_access import titles
from test_app import library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)
from test_uploads import person

from panelglide.checkup import bare
from panelglide.libraries import Folders
from panelglide.scan import scan
from panelglide.web import Scanner, create_app

OPF = """<package xmlns='http://www.idpf.org/2007/opf' xmlns:dc='http://purl.org/dc/elements/1.1/'><metadata>
<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator>{more}</metadata></package>"""
made = iter(range(10, 250))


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
def client(store, library):
    folders = Folders(library.parent)
    with TestClient(create_app(store, folders, "secret", scanner=Scanner(store, folders)), headers={"origin": "http://testserver"}) as c:
        sign_in(c)
        yield c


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
