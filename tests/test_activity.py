"""The activity log: what admins see of who changed what."""
import time

import pytest
from fastapi.testclient import TestClient
from helpers import begin, comic, rows, send, sign_in, titles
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
    monkeypatch.setattr(audit, "MOST_FAILED", 3)
    with store.db() as db:
        db.execute("INSERT INTO activity (at, action) VALUES (?, 'trash')", (time.time() - audit.KEPT - 5,))
    assert [e["action"] for e in audit.entries(store)] == ["sign-in"]
    for n in range(9):
        audit.record(store, "trash", about=str(n))
        audit.record(store, audit.FAILED, about=str(n))
    kept = audit.entries(store)
    assert [e["about"] for e in kept if e["action"] == "trash"] == list("87654")
    assert [e["about"] for e in kept if e["action"] == audit.FAILED] == list("876")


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
    before = said(client)
    audit.record(store, "details", about="\ud800")
    assert said(client) == before
    sent = {"content": b'{"name": "\\ud800", "password": "x"}', "headers": {"content-type": "application/json"}}
    client.cookies.clear()
    assert client.post("/api/users", **sent).status_code == 401
