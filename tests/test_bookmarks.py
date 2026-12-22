"""Bookmarks, each user's own."""
from fastapi.testclient import TestClient
from test_access import give, kid  # noqa: F401
from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

from panelglide.scan import scan


def mark(c, comic, page, panel=0, note=""):
    return c.put(f"/api/comics/{comic}/bookmarks/{page}/{panel}", json={"note": note}).status_code


def of(c, comic):
    return [(m["page"], m["panel"], m["note"]) for m in c.get(f"/api/comics/{comic}").json()["bookmarks"]]


def test_bookmarks_of_a_comic(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    assert of(client, comic) == []
    assert mark(client, comic, 1, 2, "  Look  ") == mark(client, comic, 0) == mark(client, comic, 1) == 204
    assert of(client, comic) == [(0, 0, ""), (1, 0, ""), (1, 2, "Look")]
    before = client.get(f"/api/comics/{comic}").json()["bookmarks"][2]["created"]
    mark(client, comic, 1, 2, "Changed")
    after = client.get(f"/api/comics/{comic}").json()["bookmarks"][2]
    assert after["note"] == "Changed" and after["created"] == before
    assert client.delete(f"/api/comics/{comic}/bookmarks/1/2").status_code == 204
    assert client.delete(f"/api/comics/{comic}/bookmarks/1/2").status_code == 204
    assert of(client, comic) == [(0, 0, ""), (1, 0, "")]
    assert mark(client, comic, -1) == mark(client, comic, 0, 0, "x" * 501) == 422


def test_all_bookmarks_newest_first_with_what_to_show(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    other = next(r["id"] for r in rows(store).values() if r["id"] != comic)
    mark(client, comic, 0, 0, "One")
    mark(client, other, 1, 0, "Two")
    found = client.get("/api/bookmarks", params={"library": "main"}).json()
    assert [(m["note"], m["comic"]["id"]) for m in found] == [("Two", other), ("One", comic)]
    assert found[1]["comic"]["title"] and found[1]["comic"]["cover_version"] and "stop" in found[1]
    assert client.get("/api/bookmarks", params={"library": "none"}).json() == []


def test_nobody_sees_those_of_others_or_of_hidden_comics(client, store, library, kid):
    comic = work(store, library)["id"]
    mark(client, comic, 0, 0, "Mine")
    give(client, kid, comic)
    assert of(kid, comic) == [] and kid.get("/api/bookmarks").json() == []
    assert mark(kid, comic, 1, 0, "Theirs") == 204
    assert len(kid.get("/api/bookmarks").json()) == 1 and of(client, comic) == [(0, 0, "Mine")]
    give(client, kid, comic, tagged=False)
    assert kid.get("/api/bookmarks").json() == [] and mark(kid, comic, 1) == 404
    client.delete(f"/api/users/{kid.id}")
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM bookmarks").fetchone()[0] == 1


def test_they_follow_a_moved_file(client, store, library):
    sign_in(client)
    scan(store, library.parent)
    comic = rows(store)["Other Vol. 3"]["id"]
    mark(client, comic, 1, 0, "Kept")
    (library / "Z").mkdir()
    (library / "B" / "Other Vol. 3 (2)" / "other - B.cbz").rename(library / "Z" / "Other Vol. 3.cbz")
    scan(store, library.parent)
    assert [m["note"] for m in client.get("/api/bookmarks").json()] == ["Kept"]
