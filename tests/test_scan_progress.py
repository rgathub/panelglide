"""The right to see how scans and the panel finder go, without changing anything."""
import sqlite3

import pytest
from helpers import make_comic, person, rows, sign_in

from panelglide.scan import scan
from panelglide.store import Store


def status(c):
    answer = c.get("/api/status")
    assert answer.status_code == 200
    return answer.json()


@pytest.fixture
def two(client, store, library, folders):
    """A second library, with one comic."""
    make_comic(library.parent / "secret" / "Hidden one.cbz", colour=5)
    key = store.name_library("Secret", folder="secret")
    scan(store, folders, key)
    sign_in(client)
    return key


def test_only_with_the_right(client, store, two):
    ann = person(client)
    assert ann.get("/api/me").json()["watch"] is False and ann.get("/api/status").status_code == 403
    client.put(f"/api/users/{ann.id}", json={"watch": True})
    assert next(u for u in client.get("/api/users").json() if u["id"] == ann.id)["watch"] is True
    assert ann.get("/api/me").json()["watch"] is True and client.get("/api/me").json()["watch"] is True
    assert {one["name"]: one["counts"] for one in status(ann)["libraries"]} == {one["name"]: one["counts"] for one in status(client)["libraries"]}
    client.put(f"/api/users/{ann.id}", json={"watch": False})
    assert ann.get("/api/status").status_code == 403


def test_seeing_is_not_changing(client, store, two):
    ann = person(client, watch=True)
    for method, path, body in (("POST", "scan", None), ("PUT", "scan", {"hours": 6}), ("POST", "libraries/main/scan", None), ("PUT", "libraries/main/finding", {"running": False}),
                               ("PUT", "libraries/main/splitting", {"sure": 80}), ("GET", "libraries", None), ("GET", "checkup", None)):
        assert ann.request(method, f"/api/{path}", json=body).status_code == 403, path


def test_only_the_libraries_they_see(client, store, two):
    hidden = rows(store)["Hidden one"]["id"]
    with store.db() as db:
        db.execute("UPDATE comics SET state='processing' WHERE id=?", (hidden,))
    ann = person(client, watch=True, all_libraries=False, libraries=["main"])
    assert status(client)["current"]["id"] == hidden
    found = ann.get("/api/status")
    assert [one["id"] for one in found.json()["libraries"]] == ["main"] and found.json()["current"] is None
    assert "Secret" not in found.text and "Hidden" not in found.text and two not in found.text


def test_a_library_of_which_they_see_nothing_is_not_named(client, store, two):
    """Its name can tell what is hidden, as in the list at the top."""
    tag = client.post("/api/tags", json={"name": "Ok"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [rows(store)["Good, Vol. 1"]["id"]], "tagged": True})
    ann = person(client, watch=True, upload=False, tag_access="only", tags=[tag])
    (one,) = status(ann)["libraries"]
    assert one["id"] == "main" and sum(one["counts"].values()) == 1
    assert [one["id"] for one in ann.get("/api/me").json()["libraries"]] == ["main"]


def test_a_scan_of_a_hidden_library_is_not_hinted_at(client, store, two, monkeypatch):
    """That theirs waits for another one would tell that there is another one."""
    now = []
    monkeypatch.setattr("panelglide.scanner.Scanner.waits", lambda self, library: True)
    monkeypatch.setattr("panelglide.scanner.Scanner.now", property(lambda self: now[0], lambda self, value: None), raising=False)
    ann = person(client, watch=True, all_libraries=False, libraries=["main"])

    def told(c):
        return {one["id"]: (one["scanning"], one["in_line"]) for one in status(c)["libraries"]}
    now[:] = [two]
    assert told(client) == {"main": (True, True), two: (True, False), "uploads": (True, True)}
    assert told(ann) == {"main": (False, False)}
    now[:] = ["main"]
    assert told(ann) == {"main": (True, False)}


def test_what_went_wrong_is_for_the_admin(client, store, two):
    """It can name folders and files."""
    store.set("scan", {"active": False, "errors": {"main": "The folder /comics/x is not there"}})
    store.set("worker", {"device": "nvidia", "warning": "No model at /data/models/x"})
    ann = person(client, watch=True)
    found = ann.get("/api/status")
    assert "/comics/x" in client.get("/api/status").text and "/data/models" in client.get("/api/status").text
    assert "/comics/x" not in found.text and "/data/models" not in found.text and found.json()["worker"] == {"device": "nvidia"}


def test_nobody_has_the_right_after_an_upgrade(client, store):
    sign_in(client)
    ann = person(client)
    with sqlite3.connect(store.data / "panelglide.db") as db:
        db.execute("ALTER TABLE comics DROP COLUMN finder")
        db.execute("ALTER TABLE users DROP COLUMN watch")
        db.execute("ALTER TABLE users DROP COLUMN admin")
        db.execute("ALTER TABLE keys DROP COLUMN admin")
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=33")
    again = Store(store.data)
    assert not again.user(ann.id)["watch"]
