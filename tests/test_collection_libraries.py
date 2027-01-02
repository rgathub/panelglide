"""Every collection is of one library."""
import json
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient
from helpers import make_comic, person, rows, sign_in

from panelglide import store as stores
from panelglide.scan import Folders, scan
from panelglide.store import Store
from panelglide.web import create_app

VIEW = {"filters": [{"kind": "genre", "value": "Horror"}], "sort": "title", "descending": False, "grouped": False}


@pytest.fixture
def two(store, tmp_path):
    """Two libraries: Comics with A1 to A3, and Books with B1 and B2."""
    root = tmp_path / "both"
    for i, name in enumerate(("Comics/A1", "Comics/A2", "Comics/A3", "Books/B1", "Books/B2")):
        make_comic(root / f"{name}.cbz", pages=1, colour=100 + i)
    with store.db() as db:
        db.execute("DELETE FROM libraries")
    keys = {name: store.name_library(name, folder=name) for name in ("Comics", "Books")}

    def look():
        for key in keys.values():
            if any(x["id"] == key for x in store.libraries()):
                scan(store, Folders(root), key)
    look()
    with TestClient(create_app(store, Folders(root), "secret")) as c:
        sign_in(c)
        c.store, c.root, c.keys, c.look = store, root, keys, look
        yield c


def ids(c):
    return {title: r["id"] for title, r in rows(c.store).items()}


def listed(c):
    titles = {key: title for title, key in ids(c).items()}
    return {x["name"]: (x["library"], [titles[i] for i in x["comics"]]) for x in c.get("/api/collections").json()}


def make(c, name, library=None, *titles):
    r = c.post("/api/collections", json={"name": name, **({"library": c.keys[library]} if library else {})})
    if r.status_code != 200:
        return r.status_code
    for t in titles:
        assert put(c, r.json()["id"], t) == 204
    return r.json()["id"]


def put(c, key, title):
    return c.put(f"/api/collections/{key}/comics/{ids(c)[title]}").status_code


def test_only_titles_of_its_library(two):
    key = make(two, "Best", "Comics", "A1")
    answer = two.put(f"/api/collections/{key}/comics/{ids(two)['B1']}")
    assert answer.status_code == 409 and "another library" in answer.json()["detail"]
    assert listed(two) == {"Best": (two.keys["Comics"], ["A1"])}
    assert two.post("/api/collections", json={"name": "x", "library": "none"}).status_code == 404


def test_the_first_title_decides(two):
    key = make(two, "Best")
    assert listed(two) == {"Best": (None, [])}
    assert put(two, key, "B1") == 204 and put(two, key, "A1") == 409
    two.delete(f"/api/collections/{key}/comics/{ids(two)['B1']}")
    assert listed(two) == {"Best": (two.keys["Books"], [])} and put(two, key, "A1") == 409


def test_the_same_for_other_apps(two):
    http, head = TestClient(two.app), {"Authorization": "Bearer " + two.post("/api/me/keys", json={"name": "app", "password": "secret"}).json()["key"]}
    call = lambda method, path, **more: http.request(method, f"/api/v1/collections{path}", headers=head, **more)
    assert call("POST", "", json={"name": "x", "library": "none"}).status_code == 404
    made = call("POST", "", json={"name": "Best", "library": two.keys["Comics"]})
    assert made.status_code == 201 and made.json()["library"] == two.keys["Comics"]
    refused = call("PUT", f"/{made.json()['id']}/comics/{ids(two)['B1']}")
    assert refused.status_code == 409 and "another library" in refused.text
    assert call("PUT", f"/{made.json()['id']}/comics/{ids(two)['A1']}").status_code == 204


def entry(comic=None, number="1"):
    return {"comic": comic, "series": "Saga", "number": number, "volume": "", "year": ""}


def sagas(c):
    """A volume of the same series in each library."""
    for title, number in (("A2", 2), ("B2", 2), ("B1", 1)):
        c.store.edit(c.store.user("admin"), [ids(c)[title]], lambda i, now, n=number: {"series": "Saga", "series_index": n})


def test_an_import_stays_in_its_library(two):
    sagas(two)
    file = b'<ReadingList><Name>L</Name><Books><Book Series="Saga" Number="2" /></Books></ReadingList>'
    for library, title in (("Comics", "A2"), ("Books", "B2")):
        found = two.post("/api/collections/read", params={"library": two.keys[library]}, content=file).json()["entries"][0]
        assert (found["state"], found["comics"]) == ("sure", [ids(two)[title]])
    assert two.post("/api/collections/read", params={"library": "none"}, content=file).status_code == 404
    body = {"name": "L", "library": two.keys["Comics"], "entries": [entry(ids(two)["A1"]), entry(ids(two)["B1"])]}
    assert two.post("/api/collections/import", json=body).status_code == 404 and listed(two) == {}
    assert two.post("/api/collections/import", json={**body, "entries": body["entries"][:1]}).status_code == 200
    assert listed(two) == {"L": (two.keys["Comics"], ["A1"])}


def test_gaps_fill_from_its_library_only(two):
    two.post("/api/collections/import", json={"name": "L", "library": two.keys["Comics"], "entries": [entry(number="1"), entry(number="2")]})
    sagas(two)
    two.look()
    one = two.get("/api/collections").json()[0]
    assert listed(two) == {"L": (two.keys["Comics"], ["A2"])} and [g["number"] for g in one["gaps"]] == ["1"]


def test_the_first_gap_decides(two):
    two.post("/api/collections/import", json={"name": "L", "entries": [entry(number="1"), entry(number="2")]})
    assert listed(two)["L"][0] is None
    sagas(two)
    two.look()      # number 1 is only in Books, number 2 is in both
    assert listed(two) == {"L": (two.keys["Books"], ["B1", "B2"])}


def kept(c, name, library):
    return c.post("/api/filters", json={"name": name, "library": c.keys[library], "home": False, "view": VIEW}).status_code


def test_a_name_once_in_a_library(two):
    assert isinstance(make(two, "Best", "Comics"), str) and isinstance(make(two, "best", "Books"), str)
    assert make(two, "BEST", "Comics") == 409 and kept(two, "best", "Comics") == 409 and make(two, "Best") == 409
    assert kept(two, "Scary", "Comics") == 200 and make(two, "scary", "Comics") == 409
    other = make(two, "Scary", "Books")
    assert kept(two, "Scary", "Books") == 409
    assert two.put(f"/api/collections/{other}", json={"name": "scary"}).status_code == 204      # its own name
    assert two.put(f"/api/collections/{other}", json={"name": "best"}).status_code == 409
    mine = next(f["id"] for f in two.get("/api/filters").json())
    assert two.put(f"/api/filters/{mine}", json={"name": "Best"}).status_code == 409
    assert two.put(f"/api/filters/{mine}", json={"name": "SCARY"}).status_code == 204
    assert isinstance(make(two, "Undecided"), str) and make(two, "undecided", "Books") == 409 and kept(two, "undecided", "Books") == 409


def test_getting_a_library_is_never_refused_for_a_name(two):
    key = make(two, "Best")
    with two.store.db() as db:
        db.execute("INSERT INTO collections (id, user_id, name, created, library) VALUES ('o', 'admin', 'Best', 1, ?)", (two.keys["Books"],))
    assert put(two, key, "B1") == 204


def move(c, title, where):
    shutil.move(c.root / f"{title[0] == 'A' and 'Comics' or 'Books'}/{title}.cbz", c.root / f"{where}/{title}.cbz")
    c.look()
    c.look()


def test_a_title_that_moved_is_not_shown_and_comes_back(two):
    make(two, "Best", "Comics", "A1", "A2")
    move(two, "A1", "Books")
    assert listed(two) == {"Best": (two.keys["Comics"], ["A2"])}
    shutil.move(two.root / "Books/A1.cbz", two.root / "Comics/A1.cbz")
    two.look()
    two.look()
    assert listed(two) == {"Best": (two.keys["Comics"], ["A1", "A2"])}


def test_it_follows_when_all_titles_moved(two):
    make(two, "Best", "Comics", "A1", "A2")
    move(two, "A1", "Books")
    move(two, "A2", "Books")
    assert listed(two) == {"Best": (two.keys["Books"], ["A1", "A2"])}


def test_a_removed_library_hides_them_and_brings_them_back(two):
    key = make(two, "Best", "Books", "B1")
    two.store.remove_library(two.keys["Books"])
    assert listed(two) == {} and two.put(f"/api/collections/{key}", json={"name": "x"}).status_code == 404
    other = make(two, "Best")
    assert isinstance(other, str) and two.delete(f"/api/collections/{other}").status_code == 204
    assert two.store.name_library("Books", folder="Books") == two.keys["Books"]
    assert listed(two) == {"Best": (two.keys["Books"], ["B1"])}


def test_someone_who_loses_a_library(two):
    ann = person(two)
    key = make_for(two, ann, "Hers", "Books", "B1")
    change = {"name": "Ann", "tag_access": "all", "all_libraries": False}
    two.store.save_user(ann.id, **change, libraries=[two.keys["Comics"]])
    assert ann.get("/api/collections").json() == [] and ann.put(f"/api/collections/{key}", json={"name": "x"}).status_code == 404
    assert ann.post("/api/collections", json={"name": "x", "library": two.keys["Books"]}).status_code == 404
    two.store.save_user(ann.id, **change, libraries=[two.keys["Books"]])
    assert [c["id"] for c in ann.get("/api/collections").json()] == [key]


def make_for(c, who, name, library, title):
    key = who.post("/api/collections", json={"name": name, "library": c.keys[library]}).json()["id"]
    assert who.put(f"/api/collections/{key}/comics/{ids(c)[title]}").status_code == 204
    return key


def test_one_that_shares_its_name_can_still_be_changed(two):
    """The upgrade keeps two of one name. Only a new name has to be free."""
    key = make(two, "Best", "Comics", "A1")
    with two.store.db() as db:
        db.execute("INSERT INTO saved_filters VALUES ('f', 'admin', ?, 'Best', 0, ?, 1)", (two.keys["Comics"], json.dumps(VIEW)))
    assert two.put("/api/filters/f", json={"name": "Best", "home": True, "view": {**VIEW, "descending": True}}).status_code == 204
    assert two.store.filters("admin")[0]["view"]["descending"] is True
    assert two.put(f"/api/collections/{key}", json={"name": "Best"}).status_code == 204
    make(two, "Other", "Comics")
    assert two.put("/api/filters/f", json={"name": "Other"}).status_code == 409


def test_a_renamed_folder_with_a_title_that_is_gone(two):
    make(two, "Best", "Comics", "A1", "A2", "A3")
    (two.root / "Comics/A3.cbz").unlink()
    two.look()
    shutil.move(two.root / "Comics", two.root / "New")
    two.store.remove_library(two.keys["Comics"])
    two.keys["New"] = two.store.name_library("New", folder="New")
    two.look()
    two.look()
    assert listed(two) == {"Best": (two.keys["New"], ["A1", "A2"])}


@pytest.mark.parametrize("seen", [False, True])
def test_a_folder_that_is_divided(two, seen):
    """Also when a scan saw before that its files are gone."""
    make(two, "Best", "Comics", "A1", "A2", "A3")
    make_comic(two.root / "Comics/Other.cbz", pages=1, colour=90)
    for name, titles in (("Marvel", ("A1",)), ("DC", ("A2", "A3"))):
        (two.root / name).mkdir()
        for t in titles:
            shutil.move(two.root / f"Comics/{t}.cbz", two.root / f"{name}/{t}.cbz")
    if seen:
        two.look()
    two.store.remove_library(two.keys["Comics"])
    for name in ("Marvel", "DC"):       # one is scanned before the other is there
        two.keys[name] = two.store.name_library(name, folder=name)
        two.look()
        two.look()
    assert sorted(listed(two).values()) == sorted([(two.keys["Marvel"], ["A1"]), (two.keys["DC"], ["A2", "A3"])])


def test_a_list_without_titles_outlives_its_library(two):
    """Nothing could ever lead it to another library, and its owner could not reach it."""
    make(two, "Empty", "Comics")
    two.store.remove_library(two.keys["Comics"])
    two.look()
    assert listed(two) == {"Empty": (None, [])}


def test_a_library_that_is_only_removed_for_a_while(two):
    make(two, "Best", "Comics", "A1", "A2", "A3")
    move(two, "A3", "Books")
    two.store.remove_library(two.keys["Comics"])
    two.look()
    assert listed(two) == {}
    two.store.name_library("Comics", folder="Comics")
    assert listed(two) == {"Best": (two.keys["Comics"], ["A1", "A2"])}


def test_the_order_keeps_the_place_of_one_that_is_elsewhere(two):
    key = make(two, "Best", "Comics", "A1", "A2", "A3")
    move(two, "A1", "Books")
    i = ids(two)
    assert two.put(f"/api/collections/{key}", json={"comics": [i["A3"], i["A2"]]}).status_code == 204
    shutil.move(two.root / "Books/A1.cbz", two.root / "Comics/A1.cbz")
    two.look()
    two.look()
    assert listed(two)["Best"][1] == ["A1", "A3", "A2"]


def test_a_library_one_lost_blocks_no_name(two):
    ann = person(two)
    make_for(two, ann, "Hers", "Books", "B1")
    two.store.save_user(ann.id, name="Ann", tag_access="all", all_libraries=False, libraries=[two.keys["Comics"]])
    assert ann.post("/api/collections", json={"name": "Hers"}).status_code == 200


# --- the upgrade ---

def before(c, *collections):
    """The database as version 45 had it, with these collections: id, name, whether it is shared, and its titles in order, where None is a gap."""
    known = ids(c)
    with c.store.db() as db:
        for key, name, shared, titles in collections:
            db.execute("INSERT INTO collections (id, user_id, name, created, shared) VALUES (?,'admin',?,1,?)", (key, name, shared))
            for i, t in enumerate(titles):
                if t:
                    db.execute("INSERT INTO collection_comics VALUES (?,?,?)", (key, known[t], i))
                else:
                    db.execute("INSERT INTO collection_gaps (collection_id, position, series, number, volume, year) VALUES (?,?,'Saga','9','','')", (key, i))
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=45")


def upgraded(c):
    c.store = Store(c.store.data)
    titles = {key: title for title, key in ids(c).items()}
    return {x["name"]: (x["id"], x["library"], x["shared"], [titles[i] for i in x["comics"]], [g["at"] for g in x["gaps"]])
            for x in c.store.collections(c.store.user("admin"))}


def test_upgrade_splits_a_mixed_one(two):
    before(two, ("k", "Best", 1, ["A1", None, "B1", "A2", "B2", "A3"]))
    found = upgraded(two)
    assert found["Best"] == ("k", two.keys["Comics"], True, ["A1", "A2", "A3"], [1])
    assert found["Best (Books)"][1:] == (two.keys["Books"], True, ["B1", "B2"], []) and len(found) == 2
    with sqlite3.connect(two.store.data / f"panelglide-before-v{stores.VERSION}.db") as copy:
        assert copy.execute("SELECT count(*) FROM collection_comics").fetchone()[0] == 5


def test_upgrade_cases(two, monkeypatch):
    monkeypatch.setattr(stores, "MOST_COLLECTIONS", 1)
    with two.store.db() as db:
        db.execute("INSERT INTO saved_filters VALUES ('f', 'admin', ?, 'Mix (Books) 2', 0, ?, 1)", (two.keys["Books"], json.dumps(VIEW)))
    before(two, ("one", "One", 0, ["B2", "B1"]), ("none", "None", 0, [None]), ("mix", "Mix", 0, ["A1", "A2", "B1"]), ("taken", "mix (books)", 0, ["A1"]),
           ("long", "x" * 100, 0, ["A1", "A2", "B1"]))
    found = upgraded(two)
    assert found["One"][:2] == ("one", two.keys["Books"]) and found["One"][3] == ["B2", "B1"]
    assert found["None"][:2] == ("none", None) and found["None"][4] == [0]
    assert found["Mix (Books) 3"][3] == ["B1"]
    assert found["x" * 92 + " (Books)"][3] == ["B1"] and found["x" * 100][0] == "long"


def test_upgrade_gives_it_to_a_library_that_is_there(two):
    two.store.remove_library(two.keys["Comics"])
    before(two, ("k", "Best", 0, ["A1", "A2", "B1"]))
    assert upgraded(two) == {"Best": ("k", two.keys["Books"], False, ["B1"], [])}
    two.store.name_library("Comics", folder="Comics")
    assert upgraded(two)["Best (Comics)"][3] == ["A1", "A2"]


def test_upgrade_goes_by_titles_that_are_not_deleted(two):
    with two.store.db() as db:
        db.execute("UPDATE comics SET missing=2 WHERE title IN ('A1', 'A2')")
    before(two, ("k", "Best", 0, ["A1", "A2", "B1"]))
    assert upgraded(two) == {"Best": ("k", two.keys["Books"], False, ["B1"], [])}


def test_upgrade_with_only_deleted_titles(two):
    with two.store.db() as db:
        db.execute("UPDATE comics SET missing=2")
    before(two, ("k", "Best", 0, ["A1", "A2", "B1"]))
    assert {name: one[1] for name, one in upgraded(two).items()} == {"Best": two.keys["Comics"], "Best (Books)": two.keys["Books"]}


def test_upgrade_from_one_library_for_all_folders(two):
    """Before version 9 the whole mount was one library, which is removed now."""
    with two.store.db() as db:
        db.execute("INSERT INTO libraries (id, name, folder, removed) VALUES ('main', 'Comics', '', 1)")
        db.execute("UPDATE comics SET path=(SELECT folder FROM libraries WHERE id=library) || '/' || path, library='main'")
    before(two, ("k", "Best", 0, ["A1", "B1", "A2"]))
    assert upgraded(two) == {}
    two.look()
    two.look()
    assert sorted(t for _, titles in listed(two).values() for t in titles) == ["A1", "A2", "B1"]
    assert listed(two)["Best"] == (two.keys["Comics"], ["A1", "A2"])
