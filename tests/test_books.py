"""Books and EPUB comics as the web app meets them."""
import io

import pytest
from epubs import book, comic, epub, jpeg
from fastapi.testclient import TestClient
from PIL import Image
from test_app import make_comic, mount, sign_in
from test_epub import protection

from panelglide.store import Store
from panelglide.web import Scanner, create_app


@pytest.fixture
def store(tmp_path):
    return mount(Store(tmp_path / "data"))


@pytest.fixture
def client(store, tmp_path):
    root = tmp_path / "comics"
    root.mkdir()
    make_comic(root / "one.cbz")
    comic(root / "comic.epub", metadata="<dc:title>Epub comic</dc:title>")
    book(root / "novel.epub", metadata="<dc:title>Novel</dc:title>")
    book(root / "locked.epub", 5, extra=protection("http://www.w3.org/2001/04/xmlenc#aes128-cbc"))
    scanner = Scanner(store, tmp_path)
    scanner.start = scanner.run
    scanner.run()
    c = TestClient(create_app(store, tmp_path, "secret", scanner=scanner))
    sign_in(c)
    return c


def titles(client):
    return {c["title"]: c for c in client.get("/api/comics").json()}


def test_an_epub_comic_reads_like_any_other(client):
    key = titles(client)["Epub comic"]["id"]
    opened = client.get(f"/api/comics/{key}").json()
    assert opened["kind"] == "comic" and len(opened["pages"]) == 10
    assert client.get(f"/api/comics/{key}/pages/0").headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/comics/{key}/cover").status_code == 200


def test_books_are_there_without_asking(client):
    novel = titles(client)["Novel"]
    assert (novel["kind"], novel["page_count"], novel["state"]) == ("book", 3, "done")
    about = client.get("/api/libraries").json()["libraries"][0]
    assert (about["comics"], about["books"], about["left_out"]) == (2, 1, 1)
    opened = client.get(f"/api/comics/{novel['id']}").json()
    assert len(opened["pages"]) == 3 and client.get(f"/api/comics/{novel['id']}/pages/0").status_code == 404
    assert sum(client.get("/api/status").json()["libraries"][0]["counts"].values()) == 2      # no panels are found in a book


def test_the_list_of_what_was_left_out(client):
    found = client.get("/api/libraries/main/left-out").json()
    assert found["counts"] == {"locked": 1} and [f["path"] for f in found["files"]] == ["locked.epub"]
    assert client.get("/api/libraries/main/left-out", params={"q": "NOV"}).json()["files"] == []


def test_a_comic_becomes_a_book_and_back(client):
    key = titles(client)["Epub comic"]["id"]
    assert client.get(f"/api/comics/{key}/details").json()["epub"]
    assert client.put(f"/api/comics/{key}/kind", json={"kind": "book"}).status_code == 204
    assert (titles(client)["Epub comic"]["kind"], titles(client)["Epub comic"]["page_count"]) == ("book", 10)
    assert client.put(f"/api/comics/{key}/kind", json={"kind": "comic"}).status_code == 204
    assert (titles(client)["Epub comic"]["kind"], titles(client)["Epub comic"]["state"]) == ("comic", "queued")
    assert client.put(f"/api/comics/{titles(client)['one']['id']}/kind", json={"kind": "book"}).status_code == 409


def test_a_book_has_the_cover_it_names(client, store, tmp_path):
    files = {"a.jpg": jpeg("red"), "b.jpg": jpeg("blue")}
    epub(tmp_path / "comics" / "with.epub", {"c.xhtml": '<img src="a.jpg"/><p>' + "words " * 500 + "</p>"}, files, metadata='<dc:title>With</dc:title><meta name="cover" content="i2"/>')
    epub(tmp_path / "comics" / "first.epub", {"c.xhtml": '<img src="a.jpg"/><p>' + "words " * 500 + "</p>"}, files, metadata="<dc:title>First</dc:title>")
    client.post("/api/scan")

    def color(title):
        r = client.get(f"/api/comics/{titles(client)[title]['id']}/cover")
        return Image.open(io.BytesIO(r.content)).getpixel((50, 50)) if r.status_code == 200 else r.status_code
    assert color("With")[2] > 200 and color("First")[0] > 200 and color("Novel") == 422


def send(client, path, name=None):
    data = path.read_bytes()
    r = client.post("/api/uploads", json={"library": "main", "name": name or path.name, "size": len(data)})
    if r.status_code != 200:
        return r
    key = r.json()["id"]
    client.put(f"/api/uploads/{key}", params={"at": 0}, content=data)
    return client.post(f"/api/uploads/{key}/finish")


def test_uploads(client, tmp_path):
    assert send(client, comic(tmp_path / "up.epub", 9, metadata="<dc:title>Sent</dc:title>")).status_code == 200
    assert titles(client)["Sent"]["kind"] == "comic"
    novel = book(tmp_path / "book.epub", 6, metadata="<dc:title>Sent novel</dc:title>")
    assert send(client, novel).status_code == 200 and titles(client)["Sent novel"]["kind"] == "book"
    locked = book(tmp_path / "l.epub", 7, extra=protection("http://www.w3.org/2001/04/xmlenc#aes128-cbc"))
    assert "copy-protected" in send(client, locked).json()["detail"]
    make_comic(tmp_path / "wrong.cbz", colour=44)
    assert send(client, tmp_path / "wrong.cbz", "wrong.epub").status_code == 422
    assert send(client, comic(tmp_path / "e.epub", 11), "e.cbz").status_code == 422


def test_opening_a_volume_knows_the_next_one(client, tmp_path):
    for n in (1, 2, 3):
        make_comic(tmp_path / "comics" / f"Saga v0{n}.cbz", colour=n * 20)
    client.post("/api/scan")
    by = titles(client)
    one = client.get(f"/api/comics/{by['Saga v01']['id']}").json()
    assert one["next"] == by["Saga v02"]["id"] and one["series"] == "Saga" and one["authors"] == by["Saga v01"]["authors"]


def test_a_long_list_is_sent_small(client, store):
    with store.db() as db:
        db.executemany("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, added) VALUES (?, 'main', ?, 1, 1, ?, ?, 1)",
                       [(f"x{n}", f"x{n}.cbz", f"f{n}", f"Título {n}") for n in range(600)])
    small, plain = client.get("/api/comics"), client.get("/api/comics", headers={"Accept-Encoding": "identity"})
    assert small.headers["content-encoding"] == "gzip" and "content-encoding" not in plain.headers and small.json() == plain.json()


def test_reading_a_book(client, tmp_path):
    epub(tmp_path / "comics" / "read.epub", {"a.xhtml": '<h1>One</h1><p>' + "words " * 500 + '<img src="p.jpg"/></p>', "b.xhtml": "<p>Two</p>"},
         {"p.jpg": jpeg()}, metadata="<dc:title>Read me</dc:title>")
    client.post("/api/scan")
    key = titles(client)["Read me"]["id"]
    found = client.get(f"/api/comics/{key}/contents").json()
    assert [e["chapter"] for e in found["contents"]] == [0, 1] and len(found["sizes"]) == 2
    html = client.get(f"/api/comics/{key}/chapters/0").json()["html"]
    assert html.count("<h1") == 1
    source = html.split('src="')[1].split('"')[0].replace("&amp;", "&")
    assert client.get(source).headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/comics/{key}/chapters/2").status_code == 404 == client.get(f"/api/comics/{key}/chapters/-1").status_code
    assert client.get(f"/api/comics/{key}/pictures", params={"name": "OEBPS/a.xhtml"}).status_code == 404
    assert client.get(f"/api/comics/{titles(client)['one']['id']}/contents").status_code == 404
    assert client.put(f"/api/comics/{key}/place", json={"page": 1, "panel": 4}).status_code < 300
    share = titles(client)["Read me"]["place"]["share"]
    assert .5 < share <= 1          # the second of two parts, the first of which is far longer
    assert titles(client)["Read me"]["place"] == {"page": 1, "panel": 4, "share": share}


def test_a_book_named_like_a_comic_shares_its_folder(client, tmp_path):
    folder = tmp_path / "comics" / "Both"
    folder.mkdir()
    make_comic(folder / "T.cbz", colour=91)
    (folder / "cover.jpg").write_bytes(jpeg())
    client.post("/api/scan")
    key = titles(client)["T"]["id"]
    names = lambda: {f["name"] for f in client.get(f"/api/comics/{key}/files").json()["files"]}
    assert "cover.jpg" in names()
    book(folder / "T.epub", 6, metadata="<dc:title>The novel</dc:title>")
    client.post("/api/scan")
    assert "cover.jpg" not in names() and client.get(f"/api/comics/{key}/files").json()["shared"]


def test_missing_books_are_counted_like_comics(client, tmp_path):
    (tmp_path / "comics" / "novel.epub").unlink()
    client.post("/api/scan")
    assert client.get("/api/status").json()["libraries"][0]["missing"] == 1


def test_a_book_that_cannot_be_read_says_so_without_folders(client, store, tmp_path):
    key = titles(client)["Novel"]["id"]
    (tmp_path / "comics" / "novel.epub").write_bytes(b"not an archive")
    for part in ("contents", "chapters/0", "pictures?name=x.png&version=x"):
        answer = client.get(f"/api/comics/{key}/{part}")
        assert answer.status_code == 422, part
        assert answer.json()["detail"].startswith("Cannot read this book: ") and tmp_path.name not in answer.text, part
