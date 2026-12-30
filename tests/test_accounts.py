import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers import REAL_COST, rows, sign_in

from panelglide import __version__
from panelglide.accounts import STANDARD, hashed, matches
from panelglide.web import create_app

NEW = "a longer one"
SRC = str(Path(__file__).parents[1] / "src")


def start(store, library, password=None):
    return TestClient(create_app(store, library.parent, password))


def own(client, password, old=""):
    return client.put("/api/me/password", json={"old": old, "password": password}).status_code


def add(client, name="Kid", password=NEW, **more):
    r = client.post("/api/users", json={"name": name, "password": password, **more})
    return r.json()["id"] if r.status_code == 200 else r.status_code


def test_passwords_are_salted_and_not_kept():
    one, two = hashed("péss"), hashed("péss")
    assert one != two and "péss" not in one and matches("péss", one) and matches("péss", two)
    assert not matches("pess", one) and not matches("", None) and not matches("", "")


def test_passwords_are_slow_to_guess(slow_passwords):
    assert REAL_COST == {"n": 2 ** 14, "r": 8, "p": 1}     # a lower one is only for the tests
    assert matches("péss", hashed("péss"))


def test_fresh_install_opens_only_the_form_for_a_new_password(store, library, capsys):
    c = start(store, library)
    first = re.search(r"password ([a-z0-9-]{19}),", capsys.readouterr().out)[1]
    assert sign_in(c, STANDARD) == 401
    r = c.post("/api/login", json={"name": " Admin ", "password": first})
    assert r.json() == {"id": "admin", "must_change": True}
    assert c.get("/api/me").json() == {"id": "admin", "name": "admin", "admin": True, "fix": True, "edit": True, "upload": False, "download": True, "share": True, "watch": True, "whole_page": False, "near_end": True, "must_change": True, "version": __version__, "update": None, "settings": None, "looks": [], "languages": {}, "libraries": []}
    for route in c.app.routes:
        if not route.path.startswith("/api/") or route.path in ("/api/health", "/api/v1/openapi.json", "/api/v1/sign-in", "/api/login", "/api/logout", "/api/me", "/api/me/password"):
            continue
        for method in route.methods - {"HEAD"}:
            url = route.path.replace("{number}", "0")
            refused = 401 if url.startswith("/api/v1/") else 403       # these take a key, which nobody can have yet
            assert c.request(method, url, json={}).status_code == refused, (method, url)
    assert own(c, STANDARD) == 422 and own(c, "short") == 422
    assert own(c, NEW) == 204 and c.get("/api/comics").status_code == 200
    again = start(store, library)
    assert sign_in(again, first) == 401 and sign_in(again, NEW) == 200 and "password" not in capsys.readouterr().out


def test_password_setting_counts_only_the_first_time(store, library):
    c = start(store, library, "from the setting")
    assert sign_in(c, STANDARD) == 401
    assert sign_in(c, "from the setting") == 200 and not c.get("/api/me").json()["must_change"]
    assert own(c, NEW, "from the setting") == 204
    later = start(store, library, "from the setting")
    assert sign_in(later, "from the setting") == 401 and sign_in(later, NEW) == 200


def test_the_standard_password_as_the_setting_must_be_replaced_too(store, library):
    c = start(store, library, STANDARD)
    sign_in(c, STANDARD)
    assert c.get("/api/me").json()["must_change"]


def test_changing_a_password_needs_the_old_one_and_ends_other_sessions(client, store, library):
    other = TestClient(client.app)
    assert sign_in(client) == sign_in(other) == 200
    assert own(client, NEW, "wrong") == 403
    assert other.get("/api/me").status_code == 200
    assert own(client, NEW, "secret") == 204
    assert client.get("/api/me").status_code == 200 and other.get("/api/me").status_code == 401


def test_guessing_the_old_password_is_limited(client):
    sign_in(client)
    assert [own(client, NEW, "wrong") for _ in range(6)] == [403] * 5 + [429]


def test_unknown_names_look_like_wrong_passwords(client):
    sign_in(client)
    key = add(client)
    client.put(f"/api/users/{key}", json={"disabled": True})
    answers = [client.post("/api/login", json={"name": n, "password": NEW}) for n in ("nobody", "admin", "Kid")]
    assert {(a.status_code, a.text) for a in answers} == {(401, '{"detail":"Wrong name or password"}')}


def test_users_are_added_changed_and_deleted(client, store):
    sign_in(client)
    assert add(client, password="short") == 422 and add(client, password=STANDARD) == 422 and add(client, name=" ") == 422
    key = add(client, "Zoë")
    assert add(client, "ZOË") == 409 and add(client, "ADMIN") == 409
    kid = next(u for u in client.get("/api/users").json() if u["id"] == key)
    assert kid == {"id": key, "name": "Zoë", "admin": False, "must_change": False, "disabled": False, "fix": False, "edit": False, "upload": False, "download": False, "share": False, "watch": False, "whole_page": False, "near_end": True, "all_libraries": True,
                   "tag_access": "only", "age_limit": None, "unrated": False, "without_rating": 0, "comics": 0, "tags": [], "libraries": []}
    them = TestClient(client.app)
    assert sign_in(them, NEW, "zoë") == 200
    for change in ({"password": "another long one"}, {"disabled": True}):
        assert them.get("/api/me").status_code == 200
        assert client.put(f"/api/users/{key}", json=change).status_code == 204
        assert them.get("/api/me").status_code == 401
        client.put(f"/api/users/{key}", json={"disabled": False})
        sign_in(them, "another long one", "Zoë")
    assert client.put(f"/api/users/{key}", json={"name": "Admin"}).status_code == 409
    comic = next(iter(rows(store).values()))["id"]
    client.put(f"/api/users/{key}", json={"tag_access": "all"})
    them.put(f"/api/comics/{comic}/place", json={"page": 1})
    them.put(f"/api/comics/{comic}/finished", json={"finished": True})
    them.post(f"/api/comics/{comic}/reading", json={"seconds": 5, "pages": 1})
    mine = them.post("/api/collections", json={"name": "Mine"}).json()["id"]
    them.put(f"/api/collections/{mine}/comics/{comic}")
    assert client.delete(f"/api/users/{key}").status_code == 204
    assert them.get("/api/me").status_code == 401 and client.delete(f"/api/users/{key}").status_code == 404
    with store.db() as db:
        for table in ("progress", "finishes", "reading", "collections", "collection_comics"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone(), table


def test_the_admin_cannot_be_changed_or_deleted_as_a_user(client):
    sign_in(client)
    assert client.delete("/api/users/admin").status_code == 409
    assert client.put("/api/users/admin", json={"disabled": True}).status_code == 409


def test_a_request_meant_for_someone_else_is_refused(client, store):
    sign_in(client)
    key = add(client, tag_access="all")
    comic = next(iter(rows(store).values()))["id"]
    sign_in(client, NEW, "Kid")      # in another tab of the same browser
    late = client.put(f"/api/comics/{comic}/place", json={"page": 1}, headers={"PanelGlide-User": "admin"})
    assert late.status_code == 401
    assert client.put(f"/api/comics/{comic}/place", json={"page": 1}, headers={"PanelGlide-User": key}).status_code == 204
    with store.db() as db:
        assert [r["user_id"] for r in db.execute("SELECT * FROM progress")] == [key]


def test_two_people_on_one_comic(client, store):
    sign_in(client)
    add(client, tag_access="all")
    kid, comic = TestClient(client.app), next(iter(rows(store).values()))["id"]
    sign_in(kid, NEW, "Kid")
    client.put(f"/api/comics/{comic}/place", json={"page": 1})
    client.post(f"/api/comics/{comic}/reading", json={"seconds": 60, "pages": 4})
    kid.put(f"/api/comics/{comic}/finished", json={"finished": True})
    mine, theirs = client.get(f"/api/comics/{comic}").json(), kid.get(f"/api/comics/{comic}").json()
    assert mine["place"]["page"] == 1 and not mine["finished"] and theirs["finished"] and theirs["place"]["page"] == 0
    one = client.post("/api/collections", json={"name": "Best"}).json()["id"]
    assert kid.post("/api/collections", json={"name": "Best"}).status_code == 200       # names are per person
    assert kid.put(f"/api/collections/{one}", json={"name": "x"}).status_code == 404
    assert kid.delete(f"/api/collections/{one}").status_code == 404 and len(client.get("/api/collections").json()) == 1
    a, b = client.get("/api/stats").json(), kid.get("/api/stats").json()
    assert (len(a["days"]), a["finished"]["all"], len(b["days"]), b["finished"]["all"]) == (1, 0, 0, 1)


def test_reset_command_while_the_app_runs(slow_passwords, client, store, library):
    sign_in(client)
    env = {**os.environ, "PANELGLIDE_DATA": str(store.data), "PANELGLIDE_LIBRARY": str(library), "PYTHONPATH": SRC}
    done = subprocess.run([sys.executable, "-m", "panelglide", "reset-admin"], env=env, capture_output=True, text=True, timeout=60)
    made = re.search(r"password ([a-z0-9-]{19}),", done.stdout)
    assert done.returncode == 0 and made, done
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/login", json={"name": "admin", "password": made[1]}).json()["must_change"]


@pytest.mark.parametrize("wrong", ["reset", "reset-admin now"])
def test_unknown_commands_do_nothing(wrong):
    done = subprocess.run([sys.executable, "-m", "panelglide", *wrong.split()], env={**os.environ, "PYTHONPATH": SRC},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "Usage" in done.stderr


def test_signing_in_as_oneself_does_not_allow_more_guesses(client):
    sign_in(client)
    add(client)
    other = TestClient(client.app)
    assert [sign_in(other, "wrong") for _ in range(4)] == [401] * 4
    assert sign_in(other, NEW, "Kid") == 200
    assert [sign_in(other, "wrong", " ADMIN") for _ in range(2)] == [401, 429]
    assert sign_in(other, NEW, "Kid") == 200        # and the admin's guesses do not stop the others


def test_guessing_many_names_is_limited_too(client):
    answers = [sign_in(client, "wrong", f"name {n}") for n in range(40)]
    assert answers[:30] == [401] * 30 and set(answers[30:]) == {429}


def meanwhile(monkeypatch, change):
    """Runs `change` right after the next password was found to be right."""
    def slow(password, stored):
        right = matches(password, stored)
        if right:
            monkeypatch.undo()
            change()
        return right
    monkeypatch.setattr("panelglide.guard.matches", slow)


def test_signing_in_while_the_password_is_changed(client, store, monkeypatch):
    sign_in(client)
    key = add(client)
    for change in (lambda: store.set_password(key, "quite another"), lambda: store.save_user(key, disabled=True), lambda: store.delete_user(key)):
        store.save_user(key, password=NEW, disabled=False)
        c = TestClient(client.app)
        meanwhile(monkeypatch, change)
        answer = c.post("/api/login", json={"name": "Kid", "password": NEW})
        assert (answer.status_code, answer.json()["detail"]) == (401, "Wrong name or password")
        assert c.get("/api/me").status_code == 401
        with store.db() as db:
            assert not db.execute("SELECT 1 FROM sessions WHERE user_id=?", (key,)).fetchone()


def test_a_password_changed_meanwhile_is_not_replaced(client, store, monkeypatch):
    sign_in(client)
    key = add(client)
    c = TestClient(client.app)
    assert sign_in(c, NEW, "Kid") == 200
    meanwhile(monkeypatch, lambda: store.set_password(key, "from the admin"))
    assert own(c, "from a thief", NEW) == 403
    assert c.get("/api/me").status_code == 401
    assert sign_in(c, "from a thief", "Kid") == 401 and sign_in(c, "from the admin", "Kid") == 200


def test_a_large_request_needs_someone_signed_in(store, tmp_path):
    with TestClient(create_app(store, tmp_path, "secret"), headers={"origin": "http://testserver"}) as c:
        sent = 0

        def body(size):
            nonlocal sent
            sent = 0
            yield b'{"name": "admin", "password": "'
            while sent < size:
                sent += 65536
                yield b"x" * 65536
            yield b'"}'

        assert c.post("/api/login", content=body(50_000_000)).status_code == 401
        assert c.post("/api/login", json={"name": "admin", "password": "secret"}).status_code == 200
        assert c.put("/api/me/settings", content=body(1_000_000)).status_code == 422       # looked at
        assert c.put("/api/me/settings", content=body(50_000_000)).status_code == 413


@pytest.mark.parametrize("name", ["Two words", "Two\u00a0words", "a\tb", "Bob\u200b", "\u200bBob", "B\u00adob", "Bob\u3164", "Bob\ufe0f", "B\u034fob", "Bob\U000e0100"])
def test_a_user_name_has_no_spaces_or_what_cannot_be_seen(client, name):
    sign_in(client)
    more = {"password": "a longer one"}
    asked = client.post("/api/users", json={"name": name, **more})
    assert asked.status_code == 422 and asked.json()["detail"] == "A user name cannot have spaces or invisible characters"
    zoe = client.post("/api/users", json={"name": "  Zoe ", **more}).json()["id"]
    assert client.put(f"/api/users/{zoe}", json={"name": name}).status_code == 422
    assert client.put(f"/api/users/{zoe}", json={"name": "Zo\u00e9"}).status_code == 204
    assert sign_in(TestClient(client.app), "a longer one", "ZOE\u0301") == 200


def test_a_user_from_before_keeps_the_spaces(client, store):
    sign_in(client)
    key = store.save_user(name="Two   words", password="a longer one")
    assert client.put(f"/api/users/{key}", json={"name": "Two   words", "upload": True}).status_code == 204
    assert store.user(key)["name"] == "Two   words" and store.user(key)["upload"]
    assert sign_in(TestClient(client.app), "a longer one", "two   words") == 200
    assert client.put(f"/api/users/{key}", json={"name": "Three words"}).status_code == 422
    assert client.put(f"/api/users/{key}", json={"name": "Words"}).status_code == 204


def test_other_names_look_as_they_are(client):
    sign_in(client)
    for name in ("", "   ", "\u200b", " \u200d ", "\u3164", "\u2800"):
        asked = client.post("/api/tags", json={"name": name})
        assert asked.status_code == 422 and asked.json()["detail"] == "The name cannot be empty"
    assert client.post("/api/tags", json={"name": "x" * 101}).json()["detail"] == "The name can have at most 100 characters"
    assert client.post("/api/tags", json={"name": " Two \t words "}).status_code == 200
    assert client.post("/api/tags", json={"name": "two words"}).status_code == 409
    assert client.post("/api/tags", json={"name": "می\u200cخواهم"}).status_code == 200
    assert {t["name"] for t in client.get("/api/tags").json()} == {"Two words", "می\u200cخواهم"}


def test_wrong_passwords_count_for_every_spelling_of_a_name(client, store):
    sign_in(client)
    store.save_user(name="Jos\u00e9", password="a longer one")
    other = TestClient(client.app)
    asked = [sign_in(other, "wrong", name) for name in ("Jos\u00e9", "Jose\u0301", "JOSE\u0341", " jos\u00e9 ", "Jose\u0301", "Jos\u00e9")]
    assert asked == [401] * 5 + [429]


def test_two_users_from_before_with_names_that_look_the_same(client, store):
    sign_in(client)
    one = store.save_user(name="Jose\u0301", password="the first one")
    with store.db() as db:
        db.execute("INSERT INTO users (id, name) VALUES ('two', 'Jos\u00e9')")
    store.save_user("two", password="the second one")
    assert sign_in(TestClient(client.app), "the first one", "Jose\u0301") == 200
    assert sign_in(TestClient(client.app), "the second one", "Jos\u00e9") == 200
    assert client.put(f"/api/users/{one}", json={"name": "Jose\u0301", "upload": True}).status_code == 204
    assert store.user(one)["upload"]
    assert client.put(f"/api/users/{one}", json={"name": "JOS\u00e9"}).status_code == 409        # it would be the name of the other
    assert sign_in(TestClient(client.app), "the second one", "Jos\u00e9") == 200
    mine = TestClient(client.app)
    asked = []
    for _ in range(6):      # to sign in as oneself does not allow more guesses for the other
        asked.append(sign_in(mine, "wrong", "Jos\u00e9"))
        sign_in(mine, "the first one", "Jose\u0301")
    assert asked == [401] * 5 + [429]
    assert client.post("/api/users", json={"name": "JOS\u00c9", "password": "a longer one"}).status_code == 409


def test_a_name_from_before_with_two_spaces_has_no_twin(client, store):
    sign_in(client)
    tag = store.save_tag("Two  words")
    assert client.post("/api/tags", json={"name": "Two words"}).status_code == 409
    assert client.put(f"/api/tags/{tag}", json={"name": "Two words"}).status_code in (200, 204)
    assert [t["name"] for t in client.get("/api/tags").json()] == ["Two words"]
