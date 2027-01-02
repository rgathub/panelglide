"""Admins that the main admin made: they may do all but make, change or remove an admin."""
import pytest
from fastapi.testclient import TestClient
from helpers import NEW, make_comic, sign_in, titles
from test_access import WHO, ask

from panelglide.scan import scan
from panelglide.store import Store

ADMINS = [address for address, who in WHO.items() if who == "the admin"]


def add(client, name="Ann", **more):
    r = client.post("/api/users", json={"name": name, "password": NEW, **more})
    assert r.status_code == 200, r.text
    other = TestClient(client.app)
    assert sign_in(other, NEW, name) == 200
    other.id = r.json()["id"]
    return other


@pytest.fixture
def ann(client):
    assert sign_in(client) == 200
    return add(client, admin=True)


def test_an_admin_sees_all_whatever_the_profile_says(client, store, library, ann):
    kid = add(client, "Kid")
    assert titles(kid) == [] and titles(ann) == titles(client) != []
    for profile in ({"tag_access": "only", "tags": []}, {"age_limit": 10}, {"all_libraries": False, "libraries": []}):
        assert client.put(f"/api/users/{ann.id}", json=profile).status_code == 204
    assert titles(ann) == titles(client) and len(ann.get("/api/me").json()["libraries"]) == len(client.get("/api/me").json()["libraries"])
    me = ann.get("/api/me").json()
    assert all(me[right] for right in ("admin", "fix", "edit", "download", "share", "watch"))
    assert {u["name"]: u["admin"] for u in ann.get("/api/users").json()} == {"admin": True, "Ann": True, "Kid": False}


def test_no_address_refuses_another_admin(client, ann):
    comic = client.get("/api/comics").json()[0]["id"]
    for name in ADMINS:
        assert ask(ann, name, comic).status_code not in (401, 403), name


def test_only_the_main_admin_makes_or_changes_an_admin(client, store, ann):
    bob, kid = add(client, "Bob", admin=True), add(client, "Kid")
    assert ann.post("/api/users", json={"name": "Eve", "password": NEW, "admin": True}).status_code == 403
    assert ann.put(f"/api/users/{kid.id}", json={"admin": True}).status_code == 403
    for body in ({"admin": False}, {"disabled": True}, {"password": "taken over now"}, {"name": "Rob"}, {"age_limit": 10}):
        for other in (bob, ann):
            assert ann.put(f"/api/users/{other.id}", json=body).status_code == 403
        assert ann.put("/api/users/admin", json=body).status_code == 409
    assert ann.delete(f"/api/users/{bob.id}").status_code == 403 and ann.delete("/api/users/admin").status_code == 409
    assert store.user(kid.id)["admin"] == 0 and store.user(bob.id)["name"] == "Bob" and bob.get("/api/users").status_code == 200
    # Everyone else is theirs to manage
    assert ann.put(f"/api/users/{kid.id}", json={"edit": True, "password": "another long one"}).status_code == 204
    assert ann.delete(f"/api/users/{kid.id}").status_code == 204
    assert add(ann, "Eve").get("/api/users").status_code == 403


def test_what_is_taken_away_ends_at_once(client, ann):
    assert ann.get("/api/users").status_code == 200
    assert client.put(f"/api/users/{ann.id}", json={"admin": False}).status_code == 204
    assert ann.get("/api/users").status_code == 403 and ann.get("/api/trash").status_code == 403 and titles(ann) == []
    assert client.put(f"/api/users/{ann.id}", json={"admin": True}).status_code == 204 and titles(ann) != []
    assert client.put(f"/api/users/{ann.id}", json={"disabled": True}).status_code == 204 and ann.get("/api/me").status_code == 401


def test_nobody_else_can_make_one(client, ann):
    kid = add(client, "Kid", edit=True, fix=True, upload=True)
    assert kid.put(f"/api/users/{kid.id}", json={"admin": True}).status_code == 403
    assert kid.post("/api/users", json={"name": "Eve", "password": NEW, "admin": True}).status_code == 403


def test_tags_are_seen_by_admins_and_decide_nothing_for_them(client, store, library, ann):
    good = client.get("/api/comics").json()[0]["id"]
    tag = client.post("/api/tags", json={"name": "Kids"}).json()["id"]
    assert client.put(f"/api/tags/{tag}/comics", json={"comics": [good], "tagged": True}).status_code == 204
    client.put(f"/api/users/{ann.id}", json={"tag_access": "only", "tags": [tag]})
    assert next(c for c in ann.get("/api/comics").json() if c["id"] == good)["tags"] == [tag]
    assert ann.get("/api/tags").json()[0]["users"] == []


def test_a_collection_of_an_admin_can_be_shared(client, ann):
    good, kid = client.get("/api/comics").json()[0]["id"], add(client, "Kid", tag_access="all")
    key = ann.post("/api/collections", json={"name": "Best"}).json()["id"]
    assert ann.put(f"/api/collections/{key}/comics/{good}").status_code == 204
    assert ann.put(f"/api/collections/{key}", json={"name": "Best", "shared": True}).status_code == 204
    assert [c["name"] for c in kid.get("/api/collections").json()] == ["Best"]


def test_users_from_before_are_no_admins(tmp_path):
    store = Store(tmp_path)
    key = store.save_user(name="Ann", password=NEW, edit=True)
    with store.db() as db:
        db.execute("ALTER TABLE users DROP COLUMN admin")
        db.execute("ALTER TABLE keys DROP COLUMN admin")
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=37")
    assert Store(tmp_path).user(key)["admin"] == 0


def test_the_check_up_tells_an_admin_what_they_read_themselves(client, store, library, ann):
    for name in ("One", "Two"):
        make_comic(library / name / "Same.cbz", colour=77)
    scan(store, library.parent)
    first = next(c for c in client.get("/api/comics").json() if c["title"] == "Same")
    assert client.put(f"/api/comics/{first['id']}/finished", json={"finished": True}).status_code == 204
    read = lambda c: [bool(copy["finished"]) for group in c.get("/api/checkup").json()["twice"] for copy in group if copy["title"] == "Same"]
    assert sorted(read(client)) == [False, True] and read(ann) == [False, False]
