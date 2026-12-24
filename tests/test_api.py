"""The API for scripts and other apps. What is in it stays as it is written in API.md."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_access import give, kid  # noqa: F401 (fixture)
from test_app import client, library, rows, sign_in, store  # noqa: F401 (fixtures)
from test_epub import epub

from panelglide.scan import scan

FIELDS = {"id", "kind", "title", "series", "number", "authors", "genres", "publisher", "year", "library", "pages", "added", "direction", "size", "place", "finished"}


def app(signed, store, user="admin"):
    c = TestClient(signed.app, base_url="http://testserver/api/v1/")
    c.headers["Authorization"] = f"Bearer {store.add_key(user, 'Script', None)['key']}"
    return c


@pytest.fixture
def signed(client):
    sign_in(client)
    return client


@pytest.fixture
def api(signed, store):
    return app(signed, store)


def test_who_and_where(api):
    assert api.get("me").json() == {"name": "admin", "download": True}
    assert api.get("libraries").json() == [{"id": "main", "name": "Comics", "comics": 2, "books": 0}]


def test_the_list(api, store, library):
    epub(library / "A book.epub", {"a.xhtml": "<p>Words</p>"}, metadata="<dc:title>A book</dc:title>")
    scan(store, library.parent)

    def titles(**query):
        found = api.get("comics", params=query).json()
        assert found["total"] >= len(found["comics"])
        return [c["title"] for c in found["comics"]]
    everything = ["A book", "Good, Vol. 1", "Other Vol. 3"]
    assert titles() == titles(library="main") == everything
    assert titles(kind="book") == ["A book"] and titles(q="good") == ["Good, Vol. 1"] and titles(q="o", kind="comic") == everything[1:]
    assert titles(limit=1, offset=1) == ["Good, Vol. 1"] and titles(offset=9) == [] and sorted(titles(sort="added")) == everything
    assert api.get("comics", params={"limit": 1}).json()["total"] == 3
    for wrong in ({"limit": 0}, {"limit": 201}, {"offset": -1}, {"sort": "x"}, {"kind": "x"}):
        assert api.get("comics", params=wrong).status_code == 422
    assert api.get("comics", params={"library": "none"}).status_code == 404


def test_one(api, store, library):
    comic = rows(store)["Good, Vol. 1"]
    found = api.get(f"comics/{comic['id']}").json()
    assert found.keys() == FIELDS | {"description"} and api.get("comics").json()["comics"][0].keys() == FIELDS
    assert (found["title"], found["series"], found["number"], found["authors"], found["pages"], found["direction"]) == ("Good, Vol. 1", "Good", 1, ["An Author"], 2, "rtl")
    assert found["place"] is None and found["finished"] is None
    assert api.get(f"comics/{comic['id']}/cover").headers["content-type"] == api.get(f"comics/{comic['id']}/pages/0").headers["content-type"] == "image/jpeg"
    assert api.get(f"comics/{comic['id']}/file").content == (library / comic["path"]).read_bytes()


def test_the_place(api, signed, store):
    comic = f"comics/{rows(store)['Good, Vol. 1']['id']}"
    assert api.put(f"{comic}/place", json={"page": 1}).status_code == 204
    place = api.get(comic).json()["place"]
    assert (place["page"], place["panel"]) == (1, 0) and place["updated"] > 1e9
    assert signed.get(f"/api/{comic}").json()["place"] == {"page": 1, "panel": 0}
    assert api.put(f"{comic}/finished", json={"finished": True}).status_code == 204
    assert api.get(comic).json()["finished"] > 1e9
    api.put(f"{comic}/finished", json={"finished": False})
    assert api.get(comic).json()["place"] is None
    assert api.put(f"{comic}/place", json={"page": -1}).status_code == 422


def test_the_place_in_a_book(api, store, library):
    epub(library / "book.epub", {"a.xhtml": "<p>One</p>", "b.xhtml": "<p>Two</p><p>Three</p>"}, metadata="<dc:title>Book</dc:title>")
    scan(store, library.parent)
    comic = f"comics/{rows(store)['Book']['id']}"
    api.put(f"{comic}/place", json={"page": 1, "panel": 1})
    place = api.get(comic).json()["place"]
    assert (place["page"], place["panel"]) == (1, 1) and .5 < place["share"] < 1


def test_what_a_child_gets(signed, kid, store):
    ids = {name: r["id"] for name, r in rows(store).items()}
    api = app(signed, store, kid.id)
    assert api.get("comics").json() == {"total": 0, "comics": []} and api.get("libraries").json() == []
    give(signed, kid, ids["Other Vol. 3"])
    assert [c["title"] for c in api.get("comics").json()["comics"]] == ["Other Vol. 3"]
    assert api.get("libraries").json() == [{"id": "main", "name": "Comics", "comics": 1, "books": 0}]
    for method, path, body in (("GET", "", None), ("GET", "/cover", None), ("GET", "/pages/0", None), ("PUT", "/place", {"page": 0}), ("PUT", "/finished", {"finished": True})):
        hidden, unknown = (api.request(method, f"comics/{key}{path}", json=body) for key in (ids["Good, Vol. 1"], "none"))
        assert (hidden.status_code, hidden.text) == (unknown.status_code, unknown.text) and hidden.status_code == 404
    assert api.get(f"comics/{ids['Other Vol. 3']}/file").status_code == 403


def test_books_are_there_without_the_right_to_download(signed, kid, store, library):
    """Unlike in the catalog: a script can still show and mark them."""
    epub(library / "book.epub", {"a.xhtml": "<p>One</p>"}, metadata="<dc:title>Book</dc:title>")
    scan(store, library.parent)
    give(signed, kid, rows(store)["Book"]["id"])
    assert app(signed, store, kid.id).get("comics").json()["comics"][0]["kind"] == "book"


def test_everything_is_written_down(client):
    written = Path(__file__).parents[1].joinpath("API.md").read_text("utf-8")
    there = {f"{m} {r.path}" for r in client.app.routes for m in r.methods - {"HEAD"} if r.path.startswith("/api/v1")}
    assert set(re.findall(r"^### `([A-Z]+ /api/v1\S*)`", written, re.M)) == there
    for field in FIELDS | {"description"}:
        assert f"`{field}`" in written, field
