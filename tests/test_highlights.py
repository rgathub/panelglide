"""Highlights in books, each user's own."""
import sqlite3

import pytest
from test_access import give, kid  # noqa: F401
from test_books import client, store, titles  # noqa: F401 (fixtures)
from test_upgrade import TWENTYTHREE

from panelglide.store import Store

ONE, TWO = "1" * 32, "2" * 32
WHOLE = {"chapter": 1, "panel": 2, "start": 40, "end": 50, "text": "some words", "color": "yellow", "note": ""}


@pytest.fixture
def novel(client):  # noqa: F811
    return titles(client)["Novel"]["id"]


def put(c, book, key=ONE, **more):
    return c.put(f"/api/comics/{book}/highlights/{key}", json={**WHOLE, **more}).status_code


def of(c, book):
    return [{k: v for k, v in h.items() if k != "created"} for h in c.get(f"/api/comics/{book}").json()["highlights"]]


def test_highlights_of_a_book(client, novel):  # noqa: F811
    assert of(client, novel) == []
    assert put(client, novel, note="  Look ") == put(client, novel, TWO, chapter=0) == put(client, novel, TWO, chapter=0) == 204
    assert of(client, novel) == [{**WHOLE, "id": TWO, "chapter": 0}, {**WHOLE, "id": ONE, "note": "Look"}]
    put(client, novel, color="blue", note="New", start=1, text="other")
    assert of(client, novel)[1] == {**WHOLE, "id": ONE, "color": "blue", "note": "New"}       # its place stays
    assert client.delete(f"/api/comics/{novel}/highlights/{ONE}").status_code == client.delete(f"/api/comics/{novel}/highlights/{ONE}").status_code == 204
    assert [h["id"] for h in of(client, novel)] == [TWO]
    found = client.get("/api/highlights").json()
    assert [(h["id"], h["comic"]["title"]) for h in found] == [(TWO, "Novel")] and client.get("/api/highlights?library=none").json() == []


@pytest.mark.parametrize("wrong", [{"start": 50}, {"end": 40}, {"color": "red"}, {"text": ""}, {"text": "x" * 5001}, {"note": "x" * 501}, {"chapter": -1}])
def test_what_is_refused(client, novel, wrong):  # noqa: F811
    assert put(client, novel, **wrong) == 422 and put(client, novel, "short") == 422


def test_only_books_have_them_and_not_without_end(client, novel, monkeypatch):  # noqa: F811
    assert put(client, titles(client)["Epub comic"]["id"]) == 404
    monkeypatch.setattr("panelglide.store.MOST_HIGHLIGHTS", 1)
    assert put(client, novel) == 204 and put(client, novel, TWO) == 422 and put(client, novel, color="pink") == 204


def test_nobody_sees_or_changes_those_of_others(client, kid, novel, store):  # noqa: F811
    put(client, novel, note="Mine")
    assert put(kid, novel) == 404 and kid.get("/api/highlights").json() == []
    give(client, kid, novel)
    assert of(kid, novel) == [] and kid.delete(f"/api/comics/{novel}/highlights/{ONE}").status_code == 204
    assert put(kid, novel, note="Theirs") == 204
    assert (of(client, novel)[0]["note"], of(kid, novel)[0]["note"]) == ("Mine", "Theirs")
    store.delete_user(kid.get("/api/me").json()["id"])
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM highlights").fetchone()[0] == 1


def test_one_that_becomes_a_comic_loses_them(client, novel):  # noqa: F811
    put(client, novel)
    assert client.put(f"/api/comics/{novel}/kind", json={"kind": "comic"}).status_code == 204
    assert of(client, novel) == []


def test_upgrade_from_21(tmp_path):
    Store(tmp_path)
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        for change in (*TWENTYTHREE, "ALTER TABLE progress DROP COLUMN share", "ALTER TABLE progress DROP COLUMN upto", "DROP TABLE highlights", "DROP TABLE made_contents", "PRAGMA user_version=21"):
            db.execute(change)
    db.close()
    store = Store(tmp_path)  # noqa: F811
    assert store.highlight("admin", "a", ONE, **WHOLE) and store.made_contents("f") is None
    assert (tmp_path / "panelglide-before-v31.db").is_file()


def test_one_made_without_a_connection_arrives_though_the_file_is_missing_now(client, novel, store):  # noqa: F811
    with store.db() as db:
        db.execute("UPDATE comics SET missing=1 WHERE id=?", (novel,))
    assert put(client, novel) == 204
    assert client.get(f"/api/comics/{novel}").status_code == 410       # and not as one that was deleted or hidden, which leaves the device
