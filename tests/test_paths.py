"""Addresses, names and files made to reach outside the comics folder, or to use up the memory."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_app import library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)
from test_uploads import client, comic, folders  # noqa: F401 (fixtures)

from panelglide.libraries import NOWHERE, Folders
from panelglide.scan import comicinfo, told
from panelglide.uploads import PIECES, Problem, Uploads, _clean, _details, clean_name
from panelglide.web import create_app

OUT = ["../secret", "..", ".", "../../etc/passwd", "/etc/passwd", "..\\secret", "C:\\secret", "C:secret", "\\\\host\\share", "a/../../secret",
       "%2e%2e%2fsecret", "..%2fsecret", "....//secret", "a\0b", ". .", "..\u202e", "\uff0e\uff0e/secret", "~", "-rf", "a\nb"]


def everything(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


@pytest.mark.parametrize("bad", OUT)
def test_a_cleaned_name_is_one_step_down(bad, tmp_path):
    for name in (_clean(bad), clean_name(bad + ".cbz")):
        assert not set(name) & set('/\\:\0') and name not in (".", "..")
        if name:
            assert (tmp_path / name).resolve().parent == tmp_path.resolve()


@pytest.mark.parametrize("bad", OUT)
def test_an_upload_stays_in_its_library(client, tmp_path, bad):
    before = everything(tmp_path)
    for data, details in (comic(5), None), (comic(6), {"title": bad, "authors": [bad], "series": bad, "guessed": []}):
        r = client.post("/api/uploads", json={"library": "uploads", "name": bad + ".cbz", "size": len(data), **({"details": details} if details else {})})
        if r.status_code >= 400:
            assert r.status_code == 422 and not details     # a bad file name, never the details
            continue
        key = r.json()["id"]
        assert client.put(f"/api/uploads/{key}?at=0", content=data).json() == {"received": len(data)}
        done = client.post(f"/api/uploads/{key}/finish").json()
        assert done["known"] is False and bool(done["place"]) == bool(details)
    new = {p for p in everything(tmp_path) - before if not p.startswith("data")}
    assert new and all(p.startswith("uploads/") for p in new), new


@pytest.mark.parametrize("bad", ["..%2f..%2fsecret", "%2e%2e", "0" * 31, "0" * 33, "0" * 32 + "%0a", "0" * 31 + "/", "..%5csecret", "A" * 32])
def test_an_upload_is_only_found_by_its_key(client, tmp_path, bad):
    pieces = tmp_path / "uploads" / PIECES
    pieces.mkdir()
    for at in (tmp_path / "secret", tmp_path / "uploads" / "secret"):
        Path(f"{at}.json").write_text(json.dumps({"user": "admin", "name": "x.cbz", "size": 3, "details": None}))
        Path(f"{at}.part").write_bytes(b"abc")
    before = everything(tmp_path / "uploads")
    for r in (client.put(f"/api/uploads/{bad}?at=0", content=b"x"), client.post(f"/api/uploads/{bad}/finish"), client.delete(f"/api/uploads/{bad}"),
              client.put(f"/api/uploads/{bad}/files/cover.jpg", content=b"x"), client.put(f"/api/uploads/{'0' * 32}/files/{bad}", content=b"x")):
        assert r.status_code in (404, 405, 422)
    assert everything(tmp_path / "uploads") == before and (tmp_path / "secret.part").read_bytes() == b"abc"
    assert Uploads._about(pieces, "../secret") is None and Uploads._about(pieces, "../../secret") is None


@pytest.mark.parametrize("bad", OUT)
def test_a_library_is_one_folder_of_the_mount(client, tmp_path, bad):
    before = everything(tmp_path.parent)
    for new in (True, False):
        r = client.post("/api/libraries", json={"name": f"New {new}", "folder": bad, "new": new})
        assert r.status_code < 500
        if r.status_code < 400:
            assert (tmp_path / bad).resolve().parent == tmp_path.resolve()
    root = Folders(tmp_path).root(bad) if "\0" not in bad else NOWHERE
    assert root == NOWHERE or root.resolve().parent == tmp_path.resolve()
    assert all(Path(p).parts[0] == tmp_path.name for p in everything(tmp_path.parent) - before)


@pytest.mark.parametrize("bad", ["..%2findex.html", "..%2f..%2fweb.py", "%2e%2e%2fsw.js", "..%5cindex.html", ".hidden", "x%00.js", "C:%5cx.js"])
def test_only_built_files_are_served(client, bad):
    assert client.get(f"/assets/{bad}").status_code == 404


def test_a_file_with_another_name_is_not_served(store, folders, tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    for name in ("a.js", ".hidden", "a b.js"):
        (static / "assets" / name).write_text("x")
    c = TestClient(create_app(store, folders, "secret", static=static))
    assert [c.get(f"/assets/{name}").status_code for name in ("a.js", ".hidden", "a%20b.js")] == [200, 404, 404]


@pytest.mark.parametrize("bad", ["..%2f..%2fsecret", "%2e%2e", "x%00"])
def test_a_comic_is_only_found_by_its_id(client, bad):
    for path in ("", "/cover", "/pages/0", "/details"):
        assert client.get(f"/api/comics/{bad}{path}").status_code == 404


DEFINED = {"entity": '[<!ENTITY a "x">]', "attribute": '[<!ATTLIST Title x CDATA "y">]', "parameter": '[<!ENTITY % a "x">]', "nothing": "[]", "outside": 'SYSTEM "x.dtd"'}
OPF = '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>A</dc:title></metadata></package>'
INFO = "<ComicInfo><Title>A</Title></ComicInfo>"
ENCODINGS = ["utf-8", "utf-16", "utf-16-le", "utf-16-be", "iso-8859-1"]


def written(root, encoding, definitions=""):
    said = "utf-16" if encoding.startswith("utf-16") else encoding
    mark = {"utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}.get(encoding, b"")
    doctype = f"<!DOCTYPE x {definitions}>" if definitions else ""
    return mark + f'<?xml version="1.0" encoding="{said}"?>{doctype}{root}'.encode(encoding)


@pytest.mark.parametrize("definitions", DEFINED.values(), ids=DEFINED)
@pytest.mark.parametrize("encoding", ENCODINGS)
def test_definitions_are_refused_in_every_encoding(store, tmp_path, encoding, definitions):
    """Entities and default attributes can both unfold a small file to one that fills the memory."""
    assert comicinfo(written(INFO, encoding, definitions)) == {}
    opf = tmp_path / "metadata.opf"
    opf.write_bytes(written(OPF, encoding, definitions))
    make_comic(tmp_path / "a.cbz")
    assert "title" not in told(store, tmp_path / "a.cbz", "mark", opf)
    with pytest.raises(Problem):
        _details(opf.read_bytes())


@pytest.mark.parametrize("encoding", ENCODINGS)
def test_xml_without_definitions_is_read_in_every_encoding(store, tmp_path, encoding):
    assert comicinfo(written(INFO, encoding)) == {"title": "A"}
    opf = tmp_path / "metadata.opf"
    opf.write_bytes(written(OPF, encoding))
    make_comic(tmp_path / "a.cbz")
    assert told(store, tmp_path / "a.cbz", "mark", opf)["title"] == "A"


@pytest.mark.parametrize("encoding", ENCODINGS)
@pytest.mark.parametrize("name", ["xmlns", "xmlns:p"])
def test_a_long_namespace_is_refused(store, tmp_path, name, encoding):
    """It is repeated in the name of every element, so it unfolds a small file as well."""
    long = f'{name}="{"u" * 101}"'
    assert comicinfo(written(f"<ComicInfo><Title>A</Title><Pages {long}/></ComicInfo>", encoding)) == {}
    opf = tmp_path / "metadata.opf"
    opf.write_bytes(written(OPF.replace("<dc:title>", f"<meta {long}/><dc:title>"), encoding))
    make_comic(tmp_path / "a.cbz")
    assert "title" not in told(store, tmp_path / "a.cbz", "mark", opf)
    with pytest.raises(Problem):
        _details(opf.read_bytes())
