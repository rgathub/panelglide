"""Keys, with which other apps read as one user."""
import hashlib
import re
import time

import pytest
from fastapi.testclient import TestClient
from test_access import NEW, kid  # noqa: F401 (fixture)
from test_app import client, library, sign_in, store  # noqa: F401 (fixtures)
from test_upgrade import NEWER

from panelglide.keys import MOST, tidy


@pytest.fixture
def signed(client):
    sign_in(client)
    return client


def make(c, password="secret", name="Kobo", days=None):
    return c.post("/api/me/keys", json={"name": name, "password": password, "days": days})


def me(c, key):
    """What this key opens the API as, from an app that has no cookie."""
    return TestClient(c.app).get("/api/v1/me", headers={"Authorization": f"Bearer {key}"})


def test_a_key_is_shown_once_and_only_its_sums_are_kept(signed, store):
    answer = make(signed)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    key = answer.json()["key"]
    assert re.fullmatch(r"([a-km-np-z2-9]{4}-){4}[a-km-np-z2-9]{4}", key)
    [found] = signed.get("/api/me/keys").json()
    assert found == {"id": answer.json()["id"], "name": "Kobo", "created": pytest.approx(time.time(), abs=9), "expires": None, "used": None}
    kept = b"".join(p.read_bytes() for p in store.data.glob("panelglide.db*"))
    md5 = [hashlib.md5(form.encode()).hexdigest() for form in (key, tidy(key))]
    assert not any(secret.encode() in kept for secret in (key, tidy(key), *md5))
    assert make(signed).json()["key"] != key


def test_a_key_opens_as_its_user_however_it_is_typed(signed):
    key = make(signed).json()["key"]
    for typed in (key, key.upper(), key.replace("-", ""), key.replace("-", " ")):
        assert me(signed, typed).json()["name"] == "admin"
    assert signed.get("/api/me/keys").json()[0]["used"] == pytest.approx(time.time(), abs=9)
    for wrong in ("", "x", key[:-1], "é" * 20, "a" * 100_000):
        refused = TestClient(signed.app).get("/api/v1/me", headers={"Authorization": f"Bearer {wrong}".encode()})
        assert refused.status_code == 401 and refused.headers["www-authenticate"].startswith("Bearer")
    assert TestClient(signed.app).get("/opds").headers["www-authenticate"].startswith("Basic")       # so that an app asks for the name and password


def test_making_one_needs_the_password(signed):
    assert make(signed, "wrong").status_code == 403 and not signed.get("/api/me/keys").json()
    assert make(signed, name="  ").status_code == 422
    assert make(signed, days=31).status_code == 422


def test_a_key_ends(signed, store):
    key = make(signed, days=30).json()["key"]
    assert signed.get("/api/me/keys").json()[0]["expires"] == pytest.approx(time.time() + 30 * 86400, abs=9)
    assert me(signed, key).status_code == 200
    with store.db() as db:
        db.execute("UPDATE keys SET expires=?", (time.time() - 1,))
    assert me(signed, key).status_code == 401
    assert signed.get("/api/me/keys").json()[0]["name"] == "Kobo"        # it says why the app stopped


def test_removing_one(signed):
    keys = [make(signed, name=n).json() for n in ("Kobo", "Phone")]
    assert signed.delete(f"/api/me/keys/{keys[0]['id']}").status_code == 204
    assert [me(signed, k["key"]).status_code for k in keys] == [401, 200]
    assert [k["name"] for k in signed.get("/api/me/keys").json()] == ["Phone"]


def test_there_are_not_endless_keys(signed, store):
    for n in range(MOST):
        store.add_key("admin", str(n), None)
    assert make(signed).status_code == 409


def test_a_key_of_someone_else(signed, kid):
    mine, theirs = make(signed).json(), make(kid, NEW).json()
    assert me(signed, theirs["key"]).json()["name"] == "Kid"
    assert [k["id"] for k in kid.get("/api/me/keys").json()] == [theirs["id"]]
    assert kid.delete(f"/api/me/keys/{mine['id']}").status_code == 204
    assert me(signed, mine["key"]).status_code == 200


def test_keys_end_with_the_password_and_the_user(signed, kid, store):
    def key():
        return store.add_key(kid.id, "Kobo", None)["key"]
    first = key()
    assert kid.put("/api/me/password", json={"old": NEW, "password": "another long one"}).status_code == 204
    assert me(signed, first).status_code == 401 and not kid.get("/api/me/keys").json()
    second = key()
    with store.db() as db:
        db.execute("UPDATE users SET disabled=1 WHERE id=?", (kid.id,))
    assert me(signed, second).status_code == 401
    with store.db() as db:
        db.execute("UPDATE users SET disabled=0, must_change=1 WHERE id=?", (kid.id,))
    assert me(signed, second).status_code == 401
    signed.delete(f"/api/users/{kid.id}")
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM keys").fetchone()


def test_a_key_does_not_open_the_web_app_nor_a_cookie_the_api(signed):
    key = make(signed).json()["key"]
    app = TestClient(signed.app)
    for how in ({"Authorization": f"Bearer {key}"}, {"x-auth-key": hashlib.md5(key.encode()).hexdigest()}):
        assert app.get("/api/comics", headers=how).status_code == 401
    assert app.get("/api/comics", auth=("admin", key)).status_code == 401
    for path in ("/opds", "/api/v1/me", "/koreader/users/auth"):
        assert signed.get(path).status_code == 401


def test_what_koreader_sends_opens_only_its_sync(signed):
    key = make(signed).json()["key"]
    app = TestClient(signed.app)
    for typed in (key, tidy(key)):
        sent = hashlib.md5(typed.encode()).hexdigest()
        assert app.get("/koreader/users/auth", headers={"x-auth-user": "anyone", "x-auth-key": sent}).status_code == 200
        assert me(signed, sent).status_code == 401 and app.get("/opds", auth=("admin", sent)).status_code == 401
    assert app.get("/koreader/users/auth", headers={"x-auth-user": "admin", "x-auth-key": key}).status_code == 401


def test_a_database_from_before_gets_them(store):
    with store.db() as db:
        db.execute("PRAGMA user_version=25")
        for change in NEWER:
            db.execute(change)
        for table in ("keys", "files", "synced"):
            db.execute(f"DROP TABLE {table}")
    again = type(store)(store.data)
    assert again.key_user(again.add_key("admin", "Kobo", None)["key"])["id"] == "admin"
    assert (store.data / "panelglide-before-v31.db").is_file()
