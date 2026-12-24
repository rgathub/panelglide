"""The API for scripts and other apps. What is in it stays as it is written in API.md."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_access import give, kid  # noqa: F401 (fixture)
from test_app import client, library, rows, sign_in, store  # noqa: F401 (fixtures)
from test_epub import epub

from panelglide.scan import scan

FIELDS = {"id", "kind", "title", "series", "number", "authors", "genres", "publisher", "year", "library", "pages", "direction", "size", "added_at", "progress"}
ROOT = Path(__file__).parents[1]
TIME = re.compile(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ")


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


def refused(answer, status):
    """As RFC 9457 has it."""
    assert answer.status_code == status and answer.headers["content-type"] == "application/problem+json", answer.text
    found = answer.json()
    assert (found["type"], found["status"]) == ("about:blank", status) and found["title"] and found["detail"]
    return found


def test_who_and_where(api):
    assert api.get("me").json() == {"name": "admin", "download": True}
    library = {"id": "main", "name": "Comics", "comics": 2, "books": 0}
    assert api.get("libraries").json() == {"items": [library], "total": 1}
    assert api.get("libraries/main").json() == library
    refused(api.get("libraries/none"), 404)


def test_the_list(api, store, library):
    epub(library / "A book.epub", {"a.xhtml": "<p>Words</p>"}, metadata="<dc:title>A book</dc:title>")
    scan(store, library.parent)

    def titles(**query):
        found = api.get("comics", params=query).json()
        assert found.keys() == {"items", "total", "limit", "offset"} and found["total"] >= len(found["items"])
        return [c["title"] for c in found["items"]]
    everything = ["A book", "Good, Vol. 1", "Other Vol. 3"]
    assert titles() == titles(library="main") == everything
    assert titles(kind="book") == ["A book"] and titles(q="good") == ["Good, Vol. 1"] and titles(q="o", kind="comic") == everything[1:]
    assert titles(limit=1, offset=1) == ["Good, Vol. 1"] and titles(offset=9) == [] and sorted(titles(sort="added")) == everything
    assert api.get("comics", params={"limit": 1}).json()["total"] == 3
    for wrong in ({"limit": 0}, {"limit": 201}, {"offset": -1}, {"sort": "x"}, {"kind": "x"}):
        assert refused(api.get("comics", params=wrong), 422)["field"] == next(iter(wrong))
    refused(api.get("comics", params={"library": "none"}), 404)


def test_links_from_part_to_part(api):
    links = api.get("comics", params={"limit": 1, "q": "vol o"}).links
    assert links.keys() == {"next", "first", "last"} and links["next"]["url"] == links["last"]["url"] == "/api/v1/comics?q=vol+o&limit=1&offset=1"
    links = api.get(links["next"]["url"].removeprefix("/api/v1/")).links
    assert links.keys() == {"prev", "first", "last"} and links["prev"]["url"] == "/api/v1/comics?q=vol+o&limit=1&offset=0"
    assert "link" not in api.get("comics").headers


def test_one(api, store, library):
    comic = rows(store)["Good, Vol. 1"]
    found = api.get(f"comics/{comic['id']}").json()
    assert found.keys() == FIELDS | {"description"} and api.get("comics").json()["items"][0].keys() == FIELDS
    assert (found["title"], found["series"], found["number"], found["authors"], found["pages"], found["direction"]) == ("Good, Vol. 1", "Good", 1, ["An Author"], 2, "rtl")
    assert found["progress"] is None and TIME.fullmatch(found["added_at"])
    with store.db() as db:
        db.execute("UPDATE comics SET series='', publisher='', year=NULL")
    found = api.get(f"comics/{comic['id']}").json()
    assert found["series"] is found["publisher"] is found["year"] is None       # nothing known is always null
    assert api.get(f"comics/{comic['id']}/cover").headers["content-type"] == api.get(f"comics/{comic['id']}/pages/0").headers["content-type"] == "image/jpeg"
    for number in (99, -1):
        refused(api.get(f"comics/{comic['id']}/pages/{number}"), 404)
    assert api.get(f"comics/{comic['id']}/file").content == (library / comic["path"]).read_bytes()


def test_progress(api, signed, store):
    comic = f"comics/{rows(store)['Good, Vol. 1']['id']}"
    refused(api.get(f"{comic}/progress"), 404)
    made = api.put(f"{comic}/progress", json={"page": 1})
    assert made.status_code == 200 and TIME.fullmatch(made.json()["updated_at"])
    assert {k: v for k, v in made.json().items() if k != "updated_at"} == {"page": 1, "panel": 0, "share": None, "finished": False, "finished_at": None}
    assert made.json() == api.get(f"{comic}/progress").json() == api.get(comic).json()["progress"]
    assert signed.get(f"/api/{comic}").json()["place"] == {"page": 1, "panel": 0}
    done = api.put(f"{comic}/progress", json={"finished": True}).json()
    assert done["finished"] and TIME.fullmatch(done["finished_at"]) and done["page"] == 1
    assert not api.put(f"{comic}/progress", json={"page": 1}).json()["finished"]
    for _ in range(2):
        assert api.delete(f"{comic}/progress").status_code == 204
        refused(api.get(f"{comic}/progress"), 404)
    for wrong in ({"page": -1}, {"page": 2}, {}, {"finished": False}, {"page": 0, "share": 2}, []):
        refused(api.put(f"{comic}/progress", json=wrong), 422)


def test_progress_in_a_book(api, store, library):
    epub(library / "book.epub", {"a.xhtml": "<p>One</p>", "b.xhtml": "<p>Two</p><p>Three</p>"}, metadata="<dc:title>Book</dc:title>")
    scan(store, library.parent)
    found = api.put(f"comics/{rows(store)['Book']['id']}/progress", json={"page": 1, "panel": 1}).json()
    assert (found["page"], found["panel"]) == (1, 1) and .5 < found["share"] < 1


def test_what_is_refused_is_said_the_same_way(api, signed, store):
    signed.headers.pop("Authorization", None)
    answer = signed.get("/api/v1/me")       # the cookie alone
    refused(answer, 401)
    assert answer.headers["www-authenticate"].startswith("Bearer")
    refused(api.get("nothing"), 404)
    answer = api.post("me")
    refused(answer, 405)
    assert answer.headers["allow"] == "GET"
    assert signed.get("/api/comics/none").headers["content-type"] == "application/json"      # the web app's own stay


def test_what_a_child_gets(signed, kid, store):
    ids = {name: r["id"] for name, r in rows(store).items()}
    api = app(signed, store, kid.id)
    assert api.get("comics").json()["total"] == api.get("libraries").json()["total"] == 0
    refused(api.get("libraries/main"), 404)
    give(signed, kid, ids["Other Vol. 3"])
    assert [c["title"] for c in api.get("comics").json()["items"]] == ["Other Vol. 3"]
    assert api.get("libraries").json()["items"] == [{"id": "main", "name": "Comics", "comics": 1, "books": 0}]
    for method, path, body in (("GET", "", None), ("GET", "/cover", None), ("GET", "/pages/0", None), ("GET", "/progress", None), ("PUT", "/progress", {"page": 0}), ("DELETE", "/progress", None)):
        hidden, unknown = (api.request(method, f"comics/{key}{path}", json=body) for key in (ids["Good, Vol. 1"], "none"))
        assert (hidden.status_code, hidden.text) == (unknown.status_code, unknown.text) and hidden.status_code == 404
    refused(api.get(f"comics/{ids['Other Vol. 3']}/file"), 403)


def test_books_are_there_without_the_right_to_download(signed, kid, store, library):
    """Unlike in the catalog: a script can still show and mark them."""
    epub(library / "book.epub", {"a.xhtml": "<p>One</p>"}, metadata="<dc:title>Book</dc:title>")
    scan(store, library.parent)
    give(signed, kid, rows(store)["Book"]["id"])
    assert app(signed, store, kid.id).get("comics").json()["items"][0]["kind"] == "book"


def there(client):
    return {f"{m} {r.path}" for r in client.app.routes for m in r.methods - {"HEAD"} if r.path.startswith("/api/v1") and r.path != "/api/v1/openapi.json"}


def test_everything_is_written_down(client):
    written = ROOT.joinpath("API.md").read_text("utf-8")
    assert set(re.findall(r"^### `([A-Z]+ /api/v1\S*)`", written, re.M)) == there(client)
    for field in FIELDS | {"description", "page", "panel", "share", "finished", "finished_at", "updated_at"}:
        assert f"`{field}`" in written, field


def test_the_openapi_file(client):
    """The one in the repository is what the server says: python tools/openapi.py"""
    said = TestClient(client.app).get("/api/v1/openapi.json").json()     # without a key: it tells nothing about this library
    assert said == json.loads(ROOT.joinpath("openapi.json").read_text("utf-8"))
    assert said["openapi"].startswith("3.1") and {f"{m.upper()} {path}" for path, ops in said["paths"].items() for m in ops} == there(client)
    assert said["components"]["securitySchemes"].keys() == {"key", "basic"} and said["security"] == [{"key": []}, {"basic": []}]
    names = [op["operationId"] for ops in said["paths"].values() for op in ops.values()]
    assert len(set(names)) == len(names) and all(re.fullmatch("[a-z][A-Za-z]+", n) for n in names)
    for path, ops in said["paths"].items():
        for method, op in ops.items():
            assert op["summary"] and "401" in op["responses"], path
            assert all("application/problem+json" in r["content"] for status, r in op["responses"].items() if status >= "4"), path
            assert ("{comic_id}" not in path) or "404" in op["responses"]
