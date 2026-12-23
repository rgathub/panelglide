"""The files beside a comic: what is listed, and what the admin can delete."""
import io
import os
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_app import library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)
from test_uploads import sums

from panelglide.libraries import Folders
from panelglide.scan import scan
from panelglide.web import create_app


@pytest.fixture
def at(store, library):
    """A comic in a folder of its own, with other files."""
    folder = library / "Someone" / "Title (7)"
    folder.mkdir(parents=True)
    make_comic(folder / "Title - Someone.cbz", pages=3)
    for name in ("cover.jpg", "Notes é.txt", "Title - Someone.epub", "Title - Someone.PDF", ".hidden"):
        (folder / name).write_bytes(name.encode())
    (folder / "metadata.opf").write_text("<package xmlns='http://www.idpf.org/2007/opf' xmlns:dc='http://purl.org/dc/elements/1.1/'>"
                                         "<metadata><dc:title>From the file</dc:title></metadata></package>", "utf-8")
    (folder / "extras").mkdir()
    scan(store, library.parent)
    return folder


@pytest.fixture
def client(store, library, at):
    with TestClient(create_app(store, Folders(library.parent), "secret"), headers={"origin": "http://testserver"}) as c:
        sign_in(c)
        yield c


def key_of(store, path):
    with store.db() as db:
        return db.execute("SELECT id FROM comics WHERE path=?", (path,)).fetchone()[0]


@pytest.fixture
def key(store, at):
    return key_of(store, "Someone/Title (7)/Title - Someone.cbz")


def listed(c, key):
    return {f["name"]: f for f in c.get(f"/api/comics/{key}/files").json()["files"]}


def drop(c, key, file, **more):
    return c.delete(f"/api/comics/{key}/files/{file['name']}", params={"size": file["size"], "modified": file["modified"], **more})


def test_what_is_listed(client, key):
    answer = client.get(f"/api/comics/{key}/files").json()
    assert answer["folder"] == "Someone/Title (7)" and not answer["shared"] and answer["problem"] is None
    assert [(f["name"], f["kind"]) for f in answer["files"]] == [
        ("Title - Someone.cbz", "comic"), ("Title - Someone.epub", "book"), ("Title - Someone.PDF", "book"),
        ("cover.jpg", "other"), ("metadata.opf", "other"), ("Notes é.txt", "other")]
    assert answer["files"][3]["size"] == len("cover.jpg")


def test_the_admin_deletes_supporting_files_only(client, key, at, library):
    before, files = sums(library), listed(client, key)
    for name in ("Title - Someone.cbz", "Title - Someone.epub", "Title - Someone.PDF"):
        assert drop(client, key, files[name]).status_code == 409
    for name in (".hidden", "extras", "nothing.txt", "..", "%2e%2e%2f%2e%2e%2fsecret", "..%5Csecret"):
        assert drop(client, key, {"name": name, "size": 7, "modified": 0}).status_code in (404, 405)
    assert sums(library) == before
    assert drop(client, key, files["Notes é.txt"]).status_code == 204
    assert set(before) - set(sums(library)) == {p for p in before if str(p).endswith(".txt")}
    assert "Notes é.txt" not in listed(client, key) and drop(client, key, files["Notes é.txt"]).status_code == 404


def test_a_file_that_changed_since_is_kept(client, key, at):
    file = listed(client, key)["cover.jpg"]
    (at / "cover.jpg").write_bytes(b"another picture")
    assert drop(client, key, file).status_code == 409 and (at / "cover.jpg").exists()


def test_a_comic_keeps_its_details_without_their_file(client, store, key, at, library):
    assert client.get(f"/api/comics/{key}").json()["title"] == "From the file"
    assert client.put(f"/api/comics/{key}/details", json={"publisher": "Mine"}).status_code == 204
    assert drop(client, key, listed(client, key)["metadata.opf"]).status_code == 204
    scan(store, library.parent)
    now = client.get(f"/api/comics/{key}/details").json()
    values = now["values"]
    assert values["title"] == "From the file" and values["publisher"] == "Mine" and set(now["found"]) == {"title", "publisher"}
    before = client.get(f"/api/comics/{key}").json()["cover_version"]
    assert drop(client, key, listed(client, key)["cover.jpg"]).status_code == 204
    after = client.get(f"/api/comics/{key}").json()
    assert after["cover_version"] != before and not any(scan(store, library.parent).values())
    assert client.get(f"/api/comics/{key}/details").json()["values"] == values
    assert client.put(f"/api/comics/{key}/details", json={"back": ["title"]}).status_code == 204       # what is found now
    assert client.get(f"/api/comics/{key}").json()["title"] == now["found"]["title"] != "From the file"


def test_details_stay_as_they_are_if_the_file_cannot_be_deleted(client, store, key, monkeypatch):
    file, before = listed(client, key)["metadata.opf"], store.details(key)
    with monkeypatch.context() as m:
        m.setattr("pathlib.Path.unlink", lambda *_, **__: (_ for _ in ()).throw(PermissionError()))
        assert drop(client, key, file).status_code == 409
    assert store.details(key) == before


@pytest.mark.parametrize("name", ["T.original_epub", "T.ORIGINAL_MOBI", "T.zip", "T.rar", "T.7z", "T.cbc", "T.htmlz", "T.azw8", "T.xyz", "T",
                                  "Title - Someone.txt", "metadata.db"])
def test_what_could_be_a_book_is_never_deleted(client, key, at, name):
    (at / name).write_bytes(b"a book")
    assert listed(client, key)[name]["kind"] != "other"
    assert drop(client, key, listed(client, key)[name]).status_code == 409 and (at / name).exists()


@pytest.mark.parametrize("name", ["back.JPEG", "scan.png", "ComicInfo.xml", "read me.txt", "a.nfo", "Thumbs.db", "series.json"])
def test_supporting_files(client, key, at, name):
    (at / name).write_bytes(b"x")
    assert drop(client, key, listed(client, key)[name]).status_code == 204 and not (at / name).exists()


def test_names_that_lead_elsewhere(client, key, at, library, tmp_path):
    """Files that are really there, with the size and time that are asked for."""
    for f in (at.parent / "up.txt", at / "extras" / "in.txt", library / "top.txt", tmp_path / "out.txt"):
        f.write_bytes(b"mine")
        about = {"size": 4, "modified": f.stat().st_mtime_ns // 1_000_000}
        relative = os.path.relpath(f, at)
        for name in (relative, relative.replace(os.sep, "/"), relative.replace(os.sep, "\\"), str(f)):
            r = client.delete(f"/api/comics/{key}/files/{quote(name, safe='')}", params=about)
            assert r.status_code in (404, 405) and f.exists(), name


def test_a_folder_that_became_a_link(client, key, at, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"mine")
    at.rename(at.with_name("away"))
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(outside), str(at))
    else:
        at.symlink_to(outside, target_is_directory=True)
    try:
        assert client.get(f"/api/comics/{key}/files").status_code == 409
        file = {"name": "secret.txt", "size": 4, "modified": (outside / "secret.txt").stat().st_mtime_ns // 1_000_000}
        assert drop(client, key, file).status_code == 409 and (outside / "secret.txt").exists()
    finally:
        at.rmdir() if os.name == "nt" else at.unlink()


def test_a_file_that_goes_while_the_folder_is_read(client, key, monkeypatch):
    lstat = Path.lstat
    def gone(self):
        if self.name == "cover.jpg":
            raise FileNotFoundError(self)
        return lstat(self)
    monkeypatch.setattr("pathlib.Path.lstat", gone)
    assert "metadata.opf" in listed(client, key) and "cover.jpg" not in listed(client, key)


def test_a_linked_comic_counts_as_another(client, key, at, tmp_path):
    make_comic(tmp_path / "far.cbz", pages=6)
    try:
        os.symlink(tmp_path / "far.cbz", at / "Other.cbz")
    except OSError:
        pytest.skip("no right to make links here")
    (at / "Other.nfo").write_bytes(b"x")
    assert set(listed(client, key)) == {"Title - Someone.cbz", "Title - Someone.epub", "Title - Someone.PDF"}


def test_comics_that_share_a_folder(client, store, library, at):
    make_comic(at / "Other.cbz", pages=4)
    make_comic(library / "Loose.cbz", pages=5)
    for f in (at / "Other.nfo", library / "Loose.jpg", library / "metadata.db"):
        f.write_bytes(b"x")
    scan(store, library.parent)
    names = lambda path: (client.get(f"/api/comics/{key_of(store, path)}/files").json()["shared"], set(listed(client, key_of(store, path))))
    assert names("Someone/Title (7)/Other.cbz") == (True, {"Other.cbz", "Other.nfo"})
    assert names("Someone/Title (7)/Title - Someone.cbz") == (True, {"Title - Someone.cbz", "Title - Someone.epub", "Title - Someone.PDF"})
    assert names("Loose.cbz") == (True, {"Loose.cbz", "Loose.jpg"})
    other = key_of(store, "Someone/Title (7)/Other.cbz")        # nor by asking for what is not listed
    assert drop(client, other, {"name": "cover.jpg", "size": 9, "modified": 0}).status_code == 404 and (at / "cover.jpg").exists()


def test_who_may(client, store, library, key, at):
    file = listed(client, key)["cover.jpg"]
    for name, edit in ("Ann", True), ("Bob", False):
        store.save_user(name=name, password="a longer one", edit=edit, tag_access="all")
        with TestClient(client.app, headers={"origin": "http://testserver"}) as c:
            assert c.get(f"/api/comics/{key}/files").status_code == 401
            assert c.post("/api/login", json={"name": name, "password": "a longer one"}).status_code < 300
            assert c.get(f"/api/comics/{key}/files").status_code == (200 if edit else 403)
            assert drop(c, key, file).status_code == 403
    tag = store.save_tag("Kids")
    store.save_user(name="Kid", password="a longer one", edit=True, tags=[tag], tag_access="only")
    with TestClient(client.app, headers={"origin": "http://testserver"}) as c:
        c.post("/api/login", json={"name": "Kid", "password": "a longer one"})
        assert c.get(f"/api/comics/{key}/files").status_code == 404
        make_comic(at / "Other.cbz", pages=4)
        scan(store, library.parent)
        store.tag(tag, [key], True)
        assert client.get(f"/api/comics/{key}/files").json()["shared"]
        assert not c.get(f"/api/comics/{key}/files").json()["shared"]       # it would tell of the other one


def test_links_are_not_files_of_the_comic(client, key, at, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("mine")
    try:
        os.symlink(outside, at / "link.txt")
    except OSError:
        pytest.skip("no right to make links here")
    assert "link.txt" not in listed(client, key)
    assert drop(client, key, {"name": "link.txt", "size": 4, "modified": 0}).status_code == 404 and outside.exists()


def test_a_folder_that_cannot_be_written_to_or_is_gone(client, key, at, monkeypatch):
    file = listed(client, key)["cover.jpg"]
    with monkeypatch.context() as m:
        m.setattr("panelglide.files.os.access", lambda *_: False)
        assert "only read" in client.get(f"/api/comics/{key}/files").json()["problem"]
    with monkeypatch.context() as m:
        m.setattr("pathlib.Path.unlink", lambda *_, **__: (_ for _ in ()).throw(PermissionError()))
        assert drop(client, key, file).status_code == 409 and (at / "cover.jpg").exists()
    at.rename(at.with_name("away"))
    assert client.get(f"/api/comics/{key}/files").status_code == 409


def test_small_pictures_of_the_files(client, key, at, library):
    def look(name):
        return client.get(f"/api/comics/{key}/files/{quote(name)}/picture")

    Image.new("RGB", (900, 1200), "red").save(at / "cover.jpg")
    Image.new("RGB", (40, 60), "blue").save(at / "Back é.png")
    before = sums(library)
    assert {n for n, f in listed(client, key).items() if f["picture"]} == {"cover.jpg", "Back é.png"}
    small = look("cover.jpg")
    assert small.status_code == 200 and small.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(small.content)).size == (200, 267)
    assert Image.open(io.BytesIO(look("Back é.png").content)).size == (40, 60)
    Image.new("RGB", (300, 300), "green").save(at / "cover.jpg")
    assert Image.open(io.BytesIO(look("cover.jpg").content)).size == (200, 200)       # not the old one
    for name in ("Title - Someone.cbz", "metadata.opf", ".hidden", "nothing.jpg", "../cover.jpg"):
        assert look(name).status_code == 404
    (at / "cover.jpg").write_bytes(b"not a picture")
    assert look("cover.jpg").status_code == 422
    assert sums(library).keys() == before.keys()
