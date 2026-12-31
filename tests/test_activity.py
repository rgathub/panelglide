"""The activity log: what admins see of who changed what."""
import json
import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from helpers import NEW, begin, comic, put_details, rows, send, sign_in, titles
from PIL import Image
from test_access import WHO

from panelglide import audit


@pytest.fixture(autouse=True)
def signed_in(client):
    sign_in(client)


def seen(client, **asked):
    return client.get("/api/activity", params=asked).json()["entries"]


def said(client, **asked):
    return [(e["action"], e["who"], e["about"], e["count"]) for e in seen(client, **asked)]


def test_each_address_that_changes_something_is_known(client):
    changing = {name for name in WHO if name.split()[0] not in ("GET", "HEAD", "PROPFIND")}
    assert changing == set(audit.WHAT) | audit.LEFT_OUT and not set(audit.WHAT) & audit.LEFT_OUT
    grouped = [action for group in audit.GROUPS.values() for action in group]
    assert sorted(grouped) == sorted({*audit.WHAT.values(), audit.FAILED})


def test_signing_in_and_wrong_passwords(client, kid):
    client.cookies.clear()
    assert client.post("/api/login", json={"name": "admin", "password": "wrong"}).status_code == 401
    assert client.post("/api/login", json={"name": "my real password", "password": "wrong"}).status_code == 401
    assert client.post("/api/login", json={"name": "admin", "password": "secret"}).status_code == 200
    now, unknown, wrong = seen(client)[:3]
    assert (now["action"], now["who"], now["about"], now["place"]) == ("sign-in", "admin", None, "testclient") and abs(now["at"] - time.time()) < 60
    assert (unknown["action"], unknown["who"], unknown["about"]) == ("sign-in-failed", None, None)        # it can be a password in the wrong field
    assert (wrong["action"], wrong["about"]) == ("sign-in-failed", "admin")
    assert "real password" not in client.get("/api/activity").text


def test_details_and_the_trash(client, store):
    one, two = (row["id"] for row in list(rows(store).values())[:2])
    name = store.comic(one)["title"]
    assert client.put(f"/api/comics/{one}/direction", json={"direction": "rtl"}).status_code < 300
    assert said(client)[0] == ("direction", "admin", name, 1)
    keys = [t["key"] for t in client.post("/api/trash", json={"comics": [one, two]}).json()["moved"]]
    assert said(client)[0][:2] == ("trash", "admin") and said(client)[0][3] == 2
    assert client.post("/api/trash/back", json={"keys": keys[:1]}).status_code < 300
    assert client.post("/api/trash/empty", json={"keys": keys[1:]}).status_code < 300
    assert [entry[0] for entry in said(client)[:2]] == ["trash-empty", "trash-back"]


def test_what_is_refused_or_changes_nothing_is_left_out(client, kid, store):
    before, one = said(client), next(iter(rows(store).values()))["id"]
    assert kid.put(f"/api/comics/{one}/direction", json={"direction": "rtl"}).status_code == 403
    assert client.put("/api/comics/none/direction", json={"direction": "rtl"}).status_code == 404
    assert client.post("/api/trash", json={"comics": ["none"]}).status_code < 500
    assert client.put(f"/api/comics/{one}/place", json={"page": 1, "panel": 0}).status_code < 300        # reading is nobody's business
    assert said(client) == before


def test_an_upload(uploads_client):
    assert send(uploads_client, "One.cbz", comic()).status_code == 200
    assert said(uploads_client)[0][:2] == ("upload", "admin") and "One" in said(uploads_client)[0][2]
    assert begin(uploads_client, "Two.cbz", 5).status_code < 300
    assert len([e for e in said(uploads_client) if e[0] == "upload"]) == 1


def test_with_a_key(client, store):
    key = store.add_key("admin", "Agent", None, admin=True)["key"]
    app, one = TestClient(client.app), next(iter(rows(store).values()))["id"]
    app.headers["Authorization"] = f"Bearer {key}"
    looked = app.post("/api/v1/trash/preview", json={"comics": [one]}).json()
    assert app.post("/api/v1/trash", json={"comics": [one], "confirm": looked["confirm"]}).status_code < 300
    entry = seen(client)[0]
    assert (entry["action"], entry["who"], entry["key"]) == ("trash", "admin", "Agent") and key not in client.get("/api/activity").text


def test_a_user_who_is_gone_keeps_the_name(client):
    made = client.post("/api/users", json={"name": "Zoe", "password": "a good one"})
    assert made.status_code < 300, made.text
    assert client.delete(f"/api/users/{made.json()['id']}").status_code < 300
    assert said(client)[:2] == [("user-delete", "admin", "Zoe", 1), ("user-add", "admin", "Zoe", 1)]
    assert "a good one" not in client.get("/api/activity").text


def test_in_parts_and_by_what_it_is_about(client, store):
    for n in range(150):
        audit.record(store, "details", who="admin", about=f"Title {n}")
    audit.record(store, "library-change", who="admin", about="Manga")
    first = client.get("/api/activity", params={"about": "titles"}).json()
    then = client.get("/api/activity", params={"about": "titles", "before": first["next"]}).json()
    assert [e["about"] for e in first["entries"] + then["entries"]][:150] == [f"Title {n}" for n in reversed(range(150))]
    assert len(first["entries"]) == 100 and then["next"] is None
    assert said(client, about="setup") == [("library-change", "admin", "Manga", 1)]
    assert {e["action"] for e in seen(client, about="people")} == {"sign-in"}
    assert client.get("/api/activity", params={"about": "else"}).status_code == 422


def test_it_does_not_grow_without_end(store, monkeypatch):
    monkeypatch.setattr(audit, "MOST", 5)
    monkeypatch.setattr(audit, "MOST_OWN", 4)
    monkeypatch.setattr(audit, "BY_ONE", 1)
    monkeypatch.setattr(audit, "MOST_FAILED", 3)
    with store.db() as db:
        db.execute("INSERT INTO activity (at, action) VALUES (?, 'trash')", (time.time() - audit.KEPT - 5,))
    assert [e["action"] for e in audit.entries(store)] == ["sign-in"]
    for n in range(9):
        audit.record(store, "trash", about=str(n))
        audit.record(store, audit.FAILED, about=str(n))
        audit.record(store, "sign-in" if n % 2 else "key-delete", about=str(n))
    kept = audit.entries(store)
    assert [e["about"] for e in kept if e["action"] == "trash"] == list("87654")
    assert [e["about"] for e in kept if e["action"] == audit.FAILED] == list("876")
    assert [e["about"] for e in kept if e["action"] in audit.OWN] == list("8765")


def test_what_it_writes_about_is_done_also_when_it_cannot_write(client, store):
    with store.db() as db:
        db.execute("DROP TABLE activity")
    one = next(iter(rows(store).values()))
    assert client.post("/api/trash", json={"comics": [one["id"]]}).status_code < 300
    assert one["title"] not in titles(client)


@pytest.mark.parametrize("body", [[], "x", {"comics": 5}, {"comics": [None]}])
def test_odd_bodies_are_refused_as_before(client, body):
    assert client.post("/api/trash", json=body).status_code == 422


def test_no_password_is_written_down(client, store):
    assert client.put("/api/me/password", json={"old": "secret", "password": "another long one"}).status_code == 204
    with store.db() as db:
        kept = str([tuple(r) for r in db.execute("SELECT * FROM activity")])
    assert "secret" not in kept and "another long one" not in kept


def test_half_a_character(client, store):
    audit.record(store, "details", about="a\ud800")
    assert said(client)[0] == ("details", None, "a?", 1)
    sent = {"content": b'{"name": "\\ud800", "password": "x"}', "headers": {"content-type": "application/json"}}
    client.cookies.clear()
    assert client.post("/api/users", **sent).status_code == 401


def test_a_key_that_is_not_there_or_of_somebody_else(client, kid, store):
    before, theirs = said(client), store.add_key("admin", "Private name", None)["id"]
    for key in ("none", theirs):
        assert kid.delete(f"/api/me/keys/{key}").status_code == 204
    assert said(client) == before and len(store.keys("admin")) == 1
    assert client.delete(f"/api/me/keys/{theirs}").status_code == 204
    assert said(client)[0] == ("key-delete", "admin", "Private name", 1)


def test_an_app_that_signs_out(client, store):
    key = store.add_key("admin", "Kobo", None)["key"]
    assert TestClient(client.app).delete("/api/v1/me/key", headers={"Authorization": f"Bearer {key}"}).status_code == 204
    entry = seen(client)[0]
    assert (entry["action"], entry["who"], entry["key"], entry["about"]) == ("key-delete", "admin", "Kobo", "Kobo")


def test_an_upload_that_was_there_or_is_asked_twice(uploads_client):
    data, part = comic(), begin(uploads_client, "One.cbz", len(comic())).json()["id"]
    assert uploads_client.put(f"/api/uploads/{part}", params={"at": 0}, content=data).status_code == 200
    for _ in range(2):
        assert uploads_client.post(f"/api/uploads/{part}/finish").status_code == 200
    assert send(uploads_client, "Again.cbz", data).json()["known"]
    assert [e[0] for e in said(uploads_client)].count("upload") == 1


def test_the_series_author_and_genre_have_a_name(client, store):
    with store.db() as db:
        db.execute("UPDATE comics SET series='Saga'")
    many, one = len(rows(store)), next(iter(rows(store).values()))["id"]
    put_details(client, one, authors=["Ann Bee"])
    assert client.put("/api/series/direction", json={"library": "main", "key": "saga", "direction": "rtl"}).status_code == 204
    action, who, about, count = said(client)[0]
    assert (action, who, count) == ("direction", "admin", many) and about in rows(store)
    asked = client.put("/api/author", params={"name": "Ann Bee"}, json={"text": "Writes.", "years": ""})
    assert asked.status_code == 204, asked.text
    assert said(client)[0] == ("author", "admin", "Ann Bee", 1)
    put_details(client, one, genres=["Drama"])
    assert client.put("/api/genres", json={"genre": "Drama", "name": ""}).status_code == 204
    assert said(client)[0] == ("names", "admin", "Drama", 1)


def test_a_picture_that_says_it_is_json(client, store):
    data, one = BytesIO(), next(iter(rows(store).values()))
    Image.new("RGB", (400, 600), "red").save(data, "PNG")
    assert client.put(f"/api/comics/{one['id']}/cover", content=data.getvalue(), headers={"content-type": "application/json"}).status_code < 300
    assert said(client)[0] == ("cover", "admin", one["title"], 1)


def test_what_is_read_is_what_the_address_asks_for(client):
    """Else somebody could send one name to the app and another to the log."""
    asked = {}
    for route in client.app.routes:
        for method in route.methods:
            asked[f"{method} {route.path}"] = {f for body in route.dependant.body_params for f in getattr(body.field_info.annotation, "model_fields", {})}
    assert set(audit.READS) <= set(audit.WHAT)
    for name, field in audit.READS.items():
        assert field in asked[name], name


@pytest.mark.parametrize("more", [{"series": "Else"}, {"genre": "Else"}, {"comics": ["x"]}, {"keys": ["x"]}, {"rows": [{"id": "x"}]}, {"series": "\ud800"}, {"about": "Else", "who": "Else"}])
def test_more_than_was_asked_for_changes_nothing_in_the_log(client, kid, store, more):
    def sent(app, address, body, kind="application/json"):
        assert app.post(address, content=json.dumps({**body, **more}), headers={"content-type": kind}).status_code < 300
        return seen(client)[0]
    kid.cookies.clear()
    entry = sent(kid, "/api/login", {"name": "KID", "password": NEW}, "Application/JSON")
    assert (entry["action"], entry["who"], entry["about"]) == ("sign-in", store.user(kid.id)["name"], None)
    entry = sent(kid, "/api/me/keys", {"name": "Mine", "password": NEW})
    assert (entry["action"], entry["who"], entry["about"], entry["count"]) == ("key-add", store.user(kid.id)["name"], "Mine", 1)
    entry = sent(TestClient(client.app), "/api/v1/sign-in", {"name": "admin", "password": "secret", "app": "Kobo"})
    assert (entry["action"], entry["who"], entry["about"]) == ("sign-in", "admin", None)


def test_spaces_do_not_hide_a_name(client, kid):
    assert kid.post("/api/me/keys", json={"name": " " * 400 + "Mine", "password": NEW}).status_code < 300
    assert said(client)[0][2] == "Mine"


@pytest.mark.parametrize("way", ["back", "empty"])
def test_a_broken_key_keeps_nothing_out_of_the_log(client, way):
    one = client.get("/api/comics").json()[0]["id"]
    key = client.post("/api/trash", json={"comics": [one]}).json()["moved"][0]["key"]
    before = said(client)
    sent = {"content": json.dumps({"keys": [key, "\ud800"]}), "headers": {"content-type": "application/json"}}
    assert client.post(f"/api/trash/{way}", **sent).status_code == 422
    assert said(client) == before and client.get("/api/trash").json()["titles"][0]["key"] == key


def test_only_what_was_changed_is_named_and_counted(client, store, library):
    first, second = client.get("/api/comics").json()[:2]
    assert client.put("/api/ages", json={"comics": ["none", second["id"], second["id"], "other"], "age": 13}).status_code == 204
    assert said(client)[0][2:] == (second["title"], 1)
    before = said(client)
    assert client.put("/api/ages", json={"comics": ["none"], "age": 13}).status_code == 204
    assert said(client) == before
    key = client.post("/api/trash", json={"comics": [second["id"]]}).json()["moved"][0]["key"]
    found = client.post("/api/trash/back", json={"keys": ["none", key]}).json()
    assert set(found) == {"back", "refused"} and said(client)[0] == ("trash-back", "admin", second["title"], 1)
    with store.db() as db:
        path = db.execute("SELECT path FROM comics WHERE id=?", (second["id"],)).fetchone()[0]
        db.execute("UPDATE comics SET missing=1 WHERE id=?", (second["id"],))
    next(library.parent.rglob(path)).unlink()
    assert client.post("/api/comics/clear", json={"comics": [first["id"], second["id"]]}).json() == {"cleared": 1}
    assert said(client)[0] == ("clear", "admin", second["title"], 1)
