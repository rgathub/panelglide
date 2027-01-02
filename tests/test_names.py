"""Another name for an author, a series or a publisher, in all titles and for good."""
import sqlite3

import pytest
from fastapi.testclient import TestClient
from helpers import person, sign_in, with_info

from panelglide.store import Store
from panelglide.web import Scanner, create_app


def info(title, writer="Brian K Vaughan", series="Saga", publisher="Image"):
    return (f"<ComicInfo><Title>{title}</Title><Writer>{writer}</Writer><Series>{series}</Series>"
            f"<Publisher>{publisher}</Publisher></ComicInfo>")


@pytest.fixture
def client(store, library):
    with_info(library / "N" / "one.cbz", info("One"))
    with_info(library / "N" / "two.cbz", info("Two", "Brian K. Vaughan, Fiona Staples", "SAGA!", "Image Comics"), pages=3)
    scanner = Scanner(store, library.parent)
    scanner.start = scanner.run     # at once, for the tests
    scanner.run()
    with TestClient(create_app(store, library.parent, "secret", scanner=scanner)) as c:
        sign_in(c)
        c.scanner = scanner
        yield c


def one(c, title):
    return next(x for x in c.get("/api/comics").json() if x["title"] == title)


def change(c, kind, name, now, library=""):
    return c.put(f"/api/names/{kind}", json={"name": name, "now": now, "library": library}).status_code


def undo(c, kind, name, library=""):
    return c.post(f"/api/names/{kind}/undo", json={"name": name, "library": library}).status_code


def test_an_author_gets_another_name_for_good(client, library):
    assert change(client, "authors", "Brian K Vaughan", " Brian K. Vaughan ") == 204
    assert one(client, "One")["authors"] == ["Brian K. Vaughan"]
    with_info(library / "N" / "new.cbz", info("New", "brian k vaughan"), pages=4)
    client.scanner.run()
    assert one(client, "New")["authors"] == one(client, "One")["authors"] == ["Brian K. Vaughan"]
    found = client.get(f"/api/comics/{one(client, 'One')['id']}/details").json()
    assert found["found"] == {}       # not a correction
    assert ["Brian K. Vaughan", "Writer"] in [list(p) for p in found["values"]["roles"]]
    assert client.get("/api/names/authors").json()["changed"] == [{"name": "Brian K Vaughan", "now": "Brian K. Vaughan", "library": ""}]
    assert undo(client, "authors", "brian k vaughan") == 204
    assert one(client, "One")["authors"] == ["Brian K Vaughan"] and one(client, "New")["authors"] == ["brian k vaughan"]
    assert undo(client, "authors", "brian k vaughan") == 404


def test_two_authors_of_one_title_become_one(client):
    assert change(client, "authors", "Fiona Staples", "brian k. vaughan") == 204
    assert one(client, "Two")["authors"] == ["Brian K. Vaughan"]      # as it is spelled already


def test_a_publisher(client):
    assert change(client, "publishers", "Image", "Image Comics") == 204
    client.scanner.run()
    assert one(client, "One")["publisher"] == one(client, "Two")["publisher"] == "Image Comics"
    names = client.get("/api/names/publishers").json()["names"]
    assert {"name": "Image Comics", "comics": 2, "library": ""} in names and "Image" not in {n["name"] for n in names}


def test_a_series_of_one_library(client, store):
    where = one(client, "One")["library"]
    store.hide("admin", True, library=where, series="saga!")
    assert change(client, "series", "SAGA!", "Saga", where) == 204
    client.scanner.run()
    assert one(client, "One")["series"] == one(client, "Two")["series"]
    with store.db() as db:
        assert [r["series"] for r in db.execute("SELECT series FROM hidden ORDER BY series")] == ["saga", "saga!"]
    assert change(client, "series", "Saga", "X", "none") == 404
    assert change(client, "series", "Saga", "X") == 404       # a series is of a library


def test_a_name_typed_by_hand_follows(client):
    change(client, "publishers", "Image", "Image Comics")
    key = one(client, "Two")["id"]
    assert client.put("/api/details/rows", json={"rows": [{"id": key, "publisher": "image"}]}).status_code == 204
    assert one(client, "Two")["publisher"] == "Image Comics"


def test_what_is_kept_beneath_a_correction_changes_too(client):
    key = one(client, "One")["id"]
    client.put("/api/details/rows", json={"rows": [{"id": key, "publisher": "Mine"}]})
    change(client, "publishers", "Image", "Image Comics")
    details = client.get(f"/api/comics/{key}/details").json()
    assert one(client, "One")["publisher"] == "Mine" and details["found"]["publisher"] == "Image Comics"


def test_names_that_lead_to_each_other(client):
    assert change(client, "publishers", "Image", "Image Comics") == 204
    assert change(client, "publishers", "Image Comics", "Image") == 204      # back again, for both
    client.scanner.run()
    assert one(client, "One")["publisher"] == one(client, "Two")["publisher"] == "Image"
    assert change(client, "authors", "Fiona Staples", "Fiona") == 204
    assert change(client, "authors", "Brian K Vaughan", "Fiona Staples") == 409     # it would not keep that name


def test_what_is_refused(client):
    assert change(client, "publishers", "None such", "X") == 404
    assert change(client, "publishers", "Image", "  ") == 422
    assert change(client, "titles", "One", "X") in (404, 422)


def test_the_authors_page_goes_along(client, store):
    with store.db() as db:
        db.execute("INSERT INTO authors VALUES ('Brian K Vaughan','A writer','','','','','',0,'person',1)")
    change(client, "authors", "Brian K Vaughan", "Brian K. Vaughan")
    with store.db() as db:
        assert [tuple(r) for r in db.execute("SELECT name, text FROM authors ORDER BY name")] == [("Brian K Vaughan", "A writer"), ("Brian K. Vaughan", "A writer")]       # still there after an undo


def test_only_the_admin(client, store):
    kid = person(client)
    assert kid.get("/api/names/authors").status_code == 403
    assert change(kid, "authors", "Fiona Staples", "X") == 403 and undo(kid, "authors", "Fiona Staples") == 403


def test_the_check_up_shows_names_in_several_spellings(client):
    groups = {g["kind"]: g for g in client.get("/api/checkup").json()["spelled"]}
    assert [n["name"] for n in groups["authors"]["names"]] == ["Brian K Vaughan", "Brian K. Vaughan"]
    assert len(groups["series"]["names"]) == 2 and groups["series"]["library"] and "publishers" not in groups
    change(client, "authors", "Brian K Vaughan", "Brian K. Vaughan")
    assert "authors" not in {g["kind"] for g in client.get("/api/checkup").json()["spelled"]}


def test_names_that_are_meant_to_differ(client, library):
    names = ["Brian K Vaughan", "Brian K. Vaughan"]
    assert client.put("/api/checkup/apart", json={"kind": "authors", "names": names}).status_code == 204
    kinds = lambda: {g["kind"] for g in client.get("/api/checkup").json()["spelled"]}
    assert "authors" not in kinds()
    with_info(library / "N" / "new.cbz", info("New", "Brian K.Vaughan"), pages=4)
    client.scanner.run()
    assert "authors" in kinds()       # one more


def test_saved_filters_follow(client, store):
    where = one(client, "One")["library"]
    view = {"filters": [{"kind": "publisher", "value": "Image"}], "sort": "title", "descending": False}
    r = client.post("/api/filters", json={"name": "Mine", "library": where, "home": False, "view": {**view, "grouped": False}})
    assert r.status_code == 200, r.text
    change(client, "publishers", "Image", "Image Comics")
    assert store.filters("admin")[0]["view"]["filters"] == [{"kind": "publisher", "value": "Image Comics"}]


def test_upgrade_from_30(tmp_path):
    Store(tmp_path)
    db = sqlite3.connect(tmp_path / "panelglide.db")
    db.execute("DROP TABLE name_rules")
    db.execute("DROP TABLE typed")
    db.execute("ALTER TABLE users DROP COLUMN share")
    db.execute("ALTER TABLE comics DROP COLUMN finder")
    db.execute("ALTER TABLE users DROP COLUMN watch")
    db.execute("ALTER TABLE users DROP COLUMN admin")
    db.execute("ALTER TABLE keys DROP COLUMN admin")
    db.execute("ALTER TABLE collections DROP COLUMN shared")
    db.execute("ALTER TABLE comics DROP COLUMN magazine")
    db.execute("ALTER TABLE libraries DROP COLUMN guided")
    db.execute("ALTER TABLE collections DROP COLUMN library")
    db.execute("PRAGMA user_version=30")
    db.commit()
    db.close()
    assert Store(tmp_path).names("authors") == {"names": [], "changed": []}


def test_undo_brings_back_what_was_typed(client):
    key = one(client, "One")["id"]
    client.put("/api/details/rows", json={"rows": [{"id": key, "authors": ["Jane Doe"], "series": "Mine", "publisher": "Tor"}]})
    here = one(client, "One")["library"]
    for kind, old, new, library in (("authors", "Jane Doe", "J. Doe", ""), ("series", "Mine", "Ours", here), ("publishers", "Tor", "Tor Books", "")):
        assert change(client, kind, old, new, library) == 204
        assert undo(client, kind, old, library) == 204
    client.scanner.run()
    now = one(client, "One")
    assert (now["authors"], now["series"], now["publisher"]) == (["Jane Doe"], "Mine", "Tor")
    assert "publisher" in client.get(f"/api/comics/{key}/details").json()["found"]       # still a correction


def test_undo_after_several_changes(client):
    key = one(client, "One")["id"]
    typed = lambda name: client.put("/api/details/rows", json={"rows": [{"id": key, "publisher": name}]})
    typed("A")
    change(client, "publishers", "A", "B")
    change(client, "publishers", "B", "C")
    undo(client, "publishers", "B")
    assert one(client, "One")["publisher"] == "C"       # A is still shown as C
    undo(client, "publishers", "A")
    assert one(client, "One")["publisher"] == "A"
    change(client, "publishers", "A", "B")
    typed("Else")
    typed("B")      # by hand now, so it is no longer A
    undo(client, "publishers", "A")
    assert one(client, "One")["publisher"] == "B"


def test_undo_of_a_name_that_was_typed_after_the_change(client):
    change(client, "publishers", "Image", "Image Comics")
    key = one(client, "Two")["id"]
    change(client, "publishers", "Image Comics", "IC")
    client.put("/api/details/rows", json={"rows": [{"id": key, "publisher": "Tor"}]})
    change(client, "publishers", "Tor", "Tor Books")
    client.put("/api/details/rows", json={"rows": [{"id": key, "publisher": "x"}]})
    client.put("/api/details/rows", json={"rows": [{"id": key, "publisher": "Tor"}]})
    assert one(client, "Two")["publisher"] == "Tor Books"
    undo(client, "publishers", "Tor")
    assert one(client, "Two")["publisher"] == "Tor"


# --- rules with a genre ---

def ruled(client, kind, value, name="Mine", who=None):
    view = {"filters": [{"kind": kind, "value": value}, {"kind": "publisher", "value": value}], "sort": "title", "descending": False, "grouped": False}
    where = one(client, "One")["library"]
    assert (who or client).post("/api/filters", json={"name": name, "library": where, "home": False, "view": view}).status_code == 200


def rules(store, user="admin"):
    return {f["name"]: [x["value"] for x in f["view"]["filters"]] for f in store.filters(user)}


def test_dynamic_collections_follow_a_genre(client, store):
    store.edit(store.user("admin"), [one(client, "One")["id"]], lambda i, now: {"genres": ["Romance"]})
    ruled(client, "genre", "romance")
    ruled(client, "label", "Romance", "Tagged")
    ruled(client, "character", "Romance", "Another kind")
    assert client.put("/api/genres", json={"genre": "Romance", "name": "Love"}).status_code == 204
    assert rules(store) == {"Mine": ["Love", "romance"], "Tagged": ["Love", "Romance"], "Another kind": ["Romance", "Romance"]}


def test_a_removed_genre_leaves_the_rule(client, store):
    store.edit(store.user("admin"), [one(client, "One")["id"]], lambda i, now: {"genres": ["Romance"]})
    ruled(client, "genre", "Romance")
    assert client.put("/api/genres", json={"genre": "Romance", "name": ""}).status_code == 204
    assert rules(store)["Mine"][0] == "Romance"


def test_a_guessed_genre_tells_nothing(client, store):
    store.edit(store.user("admin"), [one(client, "One")["id"]], lambda i, now: {"genres": ["Romance"]})
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    kid = person(client, tag_access="only", tags=[tag])
    ruled(client, "genre", "Romance", who=kid)
    assert client.put("/api/genres", json={"genre": "Romance", "name": "Love"}).status_code == 204
    assert rules(store, kid.id)["Mine"][0] == "Romance"
