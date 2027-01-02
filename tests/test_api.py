"""The API for scripts and other apps. What is in it stays as it is written in API.md."""
import json
import re
import time
from datetime import date
from pathlib import Path

import pytest
from epubs import epub
from fastapi.testclient import TestClient
from helpers import give, rows, sign_in

from panelglide import __version__
from panelglide.scan import scan

FIELDS = {"id", "kind", "magazine", "title", "series", "number", "authors", "genres", "tags", "publisher", "year", "library", "pages", "direction", "size", "added_at", "progress", "version", "cover_version", "stars", "hidden", "panels"}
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
    assert api.get("me").json() == {"name": "admin", "download": True, "share": True, "admin": False, "server": __version__}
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
    assert found["genres"] == [] and found["tags"] == ["Manga"]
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


def when(ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))


def test_what_was_read_without_a_connection_does_not_replace_what_is_newer(api, store):
    comic = f"comics/{rows(store)['Good, Vol. 1']['id']}/progress"
    assert api.put(comic, json={"page": 1, "at": when(3600)}).json()["updated_at"] <= when(3590)
    api.put(comic, json={"page": 1, "panel": 2})
    assert api.put(comic, json={"page": 0, "at": when(600)}).json()["panel"] == 2         # the answer is what counts
    assert not api.put(comic, json={"finished": True, "at": when(600)}).json()["finished"]
    assert api.put(comic, json={"page": 0, "at": when(-9999)}).json()["updated_at"] <= when(-5)       # a clock that is ahead
    api.delete(comic)
    refused(api.put(comic, json={"page": 1, "at": when(600)}), 404)        # it was marked as unread since
    refused(api.put(comic, json={"page": 1, "at": "2026-12-01T10:00:00"}), 422)        # which time zone?


def test_a_device_whose_clock_is_wrong(api, store):
    comic = f"comics/{rows(store)['Good, Vol. 1']['id']}/progress"
    api.put(comic, json={"page": 1})
    assert api.put(comic, json={"page": 1, "panel": 3, "at": when(7200), "sent_at": when(7200)}).json()["panel"] == 3      # two hours slow, and it is read right now
    assert api.put(comic, json={"page": 0, "at": when(-86400 + 600), "sent_at": when(-86400)}).json()["page"] == 1      # a day fast, and it was ten minutes ago


def test_a_finish_that_is_sent_again_counts_once(api, store):
    comic = rows(store)["Good, Vol. 1"]["id"]
    for ago in (900, 900, 900, 300):
        api.put(f"comics/{comic}/progress", json={"finished": True, "at": when(ago)})
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM finishes WHERE comic_id=?", (comic,)).fetchone()[0] == 2


def test_there_are_not_endless_ones(api, signed, store, library, monkeypatch):
    epub(library / "book.epub", {"a.xhtml": "<p>One</p>"}, metadata="<dc:title>Book</dc:title>")
    epub(library / "more.epub", {"a.xhtml": "<p>Two</p>"}, metadata="<dc:title>More</dc:title>")
    scan(store, library.parent)
    book, more = (rows(store)[t]["id"] for t in ("Book", "More"))
    monkeypatch.setattr("panelglide.store.MOST_HIGHLIGHTS_IN_ALL", 1)
    monkeypatch.setattr("panelglide.store.MOST_BOOKMARKS_IN_ALL", 1)
    light = {"page": 0, "panel": 0, "start": 0, "end": 3, "text": "One"}
    assert api.put(f"comics/{book}/highlights/{'a' * 32}", json=light).status_code == 200
    refused(api.put(f"comics/{more}/highlights/{'b' * 32}", json=light), 409)
    refused(api.put(f"comics/{more}/highlights/{'a' * 32}", json=light), 409)       # the id is taken by one of another book
    assert api.put(f"comics/{book}/bookmarks/0/0", json={}).status_code == 200
    refused(api.put(f"comics/{more}/bookmarks/0/0", json={}), 409)


def test_bookmarks(api, signed, store):
    comic, other = (rows(store)[t]["id"] for t in ("Good, Vol. 1", "Other Vol. 3"))
    made = api.put(f"comics/{comic}/bookmarks/1/0", json={"note": " Nice "}).json()
    assert TIME.fullmatch(made.pop("created_at")) and made == {"comic": comic, "page": 1, "panel": 0, "note": "Nice"}
    assert api.put(f"comics/{comic}/bookmarks/1/0", json={"note": "Better"}).json()["note"] == "Better"
    api.put(f"comics/{other}/bookmarks/0/0", json={})
    found = api.get("bookmarks").json()
    assert (found["total"], found["limit"], found["offset"]) == (2, 50, 0) and {m["comic"] for m in found["items"]} == {comic, other}
    assert [m["comic"] for m in api.get("bookmarks", params={"comic": comic}).json()["items"]] == [comic]
    part = api.get("bookmarks", params={"limit": 1, "comic": comic, "offset": 1})
    assert part.json()["items"] == [] and f"comic={comic}" in part.headers["link"]
    assert [m["note"] for m in signed.get("/api/bookmarks").json() if m["comic"]["id"] == comic] == ["Better"]
    refused(api.put(f"comics/{comic}/bookmarks/2/0", json={}), 422)
    refused(api.put(f"comics/{comic}/bookmarks/0/0", json={"note": "x" * 501}), 422)
    for _ in range(2):
        assert api.delete(f"comics/{comic}/bookmarks/1/0").status_code == 204
    assert api.get("bookmarks").json()["total"] == 1


def test_highlights(api, signed, store, library):
    epub(library / "book.epub", {"a.xhtml": "<p>One</p>", "b.xhtml": "<p>Two</p>"}, metadata="<dc:title>Book</dc:title>")
    scan(store, library.parent)
    book, comic, key = rows(store)["Book"]["id"], rows(store)["Good, Vol. 1"]["id"], "a" * 32
    light = {"page": 1, "panel": 0, "start": 0, "end": 3, "text": "Two", "color": "blue", "note": ""}
    for _ in range(2):      # it can be sent again
        made = api.put(f"comics/{book}/highlights/{key}", json=light).json()
    assert TIME.fullmatch(made.pop("created_at")) and made == {"id": key, "comic": book, **light}
    assert api.put(f"comics/{book}/highlights/{key}", json={**light, "color": "pink", "note": "So"}).json()["color"] == "pink"
    assert [(h["id"], h["note"]) for h in api.get("highlights", params={"comic": book}).json()["items"]] == [(key, "So")]
    assert signed.get("/api/highlights").json()[0]["chapter"] == 1
    for path, body in ((f"{comic}/highlights/{key}", light), (f"{book}/highlights/short", light), (f"{book}/highlights/{'b' * 32}", {**light, "end": 0}), (f"{book}/highlights/{'b' * 32}", {**light, "page": 2})):
        refused(api.put(f"comics/{path}", json=body), 422)
    assert api.delete(f"comics/{book}/highlights/{key}").status_code == 204 and api.get("highlights").json()["total"] == 0


def test_stars_and_what_home_leaves_out(api, store):
    comic = f"comics/{rows(store)['Good, Vol. 1']['id']}"
    assert api.get(comic).json()["stars"] is None
    assert api.put(f"{comic}/stars", json={"stars": 4}).status_code == 204 and api.get(comic).json()["stars"] == 4
    refused(api.put(f"{comic}/stars", json={"stars": 6}), 422)
    assert api.delete(f"{comic}/stars").status_code == 204 and api.get(comic).json()["stars"] is None
    api.put(f"{comic}/progress", json={"page": 1})
    assert api.put(f"{comic}/hidden").status_code == 204 and api.get(comic).json()["hidden"] is True
    assert api.delete(f"{comic}/hidden").status_code == 204 and api.get(comic).json()["hidden"] is False


def test_versions(api, store, library):
    comic = rows(store)["Good, Vol. 1"]
    before = api.get(f"comics/{comic['id']}").json()
    with store.db() as db:
        db.execute("UPDATE comics SET own_cover='x' WHERE id=?", (comic["id"],))
    after = api.get(f"comics/{comic['id']}").json()
    assert before["version"] == after["version"] and before["cover_version"] != after["cover_version"]


def test_what_is_missing_for_now_keeps_its_place_in_a_collection(api, store):
    good, other = (rows(store)[t]["id"] for t in ("Good, Vol. 1", "Other Vol. 3"))
    key = api.post("collections", json={"name": "Best"}).json()["id"]
    for comic in (good, other):
        api.put(f"collections/{key}/comics/{comic}")
    for missing in (1, 0):
        with store.db() as db:
            db.execute("UPDATE comics SET missing=? WHERE id=?", (missing, good))
        if missing:
            assert api.patch(f"collections/{key}", json={"order": [other]}).json()["comics"] == [other]
    assert api.get(f"collections/{key}").json()["comics"] == [good, other]


def test_collections(api, signed, kid, store):
    good, other = (rows(store)[t]["id"] for t in ("Good, Vol. 1", "Other Vol. 3"))
    made = api.post("collections", json={"name": " Best "})
    key = made.json()["id"]
    assert made.status_code == 201 and made.json() == {"id": key, "name": "Best", "comics": [], "shared": False, "owner": None, "library": None}
    refused(api.post("collections", json={"name": "best"}), 409)
    refused(api.post("collections", json={"name": " "}), 422)
    for comic in (good, other):
        assert api.put(f"collections/{key}/comics/{comic}").status_code == 204
    assert api.get(f"collections/{key}").json()["comics"] == [good, other]
    changed = api.patch(f"collections/{key}", json={"name": "Better", "order": [other, "none"], "shared": True}).json()
    assert (changed["name"], changed["comics"], changed["shared"]) == ("Better", [other, good], True)
    part = api.get("collections", params={"limit": 1, "offset": 1})
    assert part.json() == {"items": [], "total": 1, "limit": 1, "offset": 1} and 'rel="prev"' in part.headers["link"]

    theirs = app(signed, store, kid.id)
    assert theirs.get("collections").json()["items"] == []       # nothing in it that they see
    refused(theirs.get(f"collections/{key}"), 404)
    give(signed, kid, good)
    assert theirs.get("collections").json()["items"] == [{"id": key, "name": "Better", "comics": [good], "shared": True, "owner": "admin", "library": "main"}]
    for method, path, body in (("PATCH", "", {"name": "Mine"}), ("DELETE", "", None), ("PUT", f"/comics/{good}", None), ("DELETE", f"/comics/{good}", None)):
        refused(theirs.request(method, f"collections/{key}{path}", json=body), 404)
    own = theirs.post("collections", json={"name": "Better"}).json()["id"]
    refused(theirs.patch(f"collections/{own}", json={"shared": True, "name": "Other"}), 403)
    assert theirs.get(f"collections/{own}").json()["name"] == "Better"       # nothing of it was done

    assert api.delete(f"collections/{key}/comics/{good}").status_code == 204 and api.get(f"collections/{key}").json()["comics"] == [other]
    assert api.delete(f"collections/{key}").status_code == 204
    refused(api.get(f"collections/{key}"), 404)


def test_what_was_read(api, signed, store):
    comic, today = rows(store)["Good, Vol. 1"]["id"], date.today().isoformat()
    body = {"id": "c" * 32, "day": today, "seconds": 90, "pages": 3}
    for _ in range(2):      # counted once
        assert api.post(f"comics/{comic}/reading", json=body).status_code == 204
    api.put(f"comics/{comic}/progress", json={"finished": True})
    assert api.get("statistics").json() == {"finished": 1, "finished_this_year": 1, "run": 1, "longest_run": 1, "days": [{"day": today, "seconds": 90, "pages": 3}]}
    year = api.get(f"statistics/{today[:4]}").json()
    assert (year["seconds"], year["pages"], year["days"], year["finished"], sum(year["months"])) == (90, 3, 1, 1, 90) and int(today[:4]) in year["years"]
    found = api.get("history").json()
    assert found == {"items": [{"day": today, "titles": [{"comic": comic, "title": "Good, Vol. 1", "seconds": 90, "pages": 3, "finished": True, "deleted": False}]}], "next": None}
    assert api.get("history", params={"before": today}).json()["items"] == []
    refused(api.get("history", params={"before": "yesterday"}), 422)
    refused(api.get("statistics/12"), 422)
    refused(api.post(f"comics/{comic}/reading", json={"seconds": 601, "pages": 1}), 422)


def test_what_is_refused_is_said_the_same_way(api, signed, store):
    signed.headers.pop("Authorization", None)
    answer = signed.get("/api/v1/me")       # the cookie alone
    refused(answer, 401)
    assert answer.headers["www-authenticate"].startswith("Bearer")
    refused(api.get("nothing"), 404)
    answer = api.post("me")
    refused(answer, 405)
    assert api.head("me").status_code == 200
    assert answer.headers["allow"] == "GET, HEAD"
    assert signed.get("/api/comics/none").headers["content-type"] == "application/json"      # the web app's own stay


def test_what_a_child_gets(signed, kid, store):
    ids = {name: r["id"] for name, r in rows(store).items()}
    api = app(signed, store, kid.id)
    assert api.get("comics").json()["total"] == api.get("libraries").json()["total"] == 0
    refused(api.get("libraries/main"), 404)
    give(signed, kid, ids["Other Vol. 3"])
    assert [c["title"] for c in api.get("comics").json()["items"]] == ["Other Vol. 3"]
    assert api.get("libraries").json()["items"] == [{"id": "main", "name": "Comics", "comics": 1, "books": 0}]
    for method, path, body in (("GET", "", None), ("GET", "/cover", None), ("GET", "/pages/0", None), ("GET", "/progress", None), ("PUT", "/progress", {"page": 0}), ("DELETE", "/progress", None),
                               ("PUT", "/bookmarks/0/0", {}), ("DELETE", "/bookmarks/0/0", None), ("PUT", "/stars", {"stars": 1}), ("PUT", "/hidden", None), ("POST", "/reading", {"seconds": 1, "pages": 1})):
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
    for field in FIELDS | {"description", "page", "panel", "share", "finished", "finished_at", "updated_at", "server", "at", "sent_at", "note", "created_at", "color", "start", "end", "text", "shared", "owner", "order", "seconds", "run", "longest_run", "next", "before"}:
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
        for op in ops.values():
            assert op["summary"] and "401" in op["responses"], path
            assert all("application/problem+json" in r["content"] for status, r in op["responses"].items() if status >= "4"), path
            assert ("{comic_id}" not in path) or "404" in op["responses"]
