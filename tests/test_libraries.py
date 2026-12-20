import shutil

import pytest
from fastapi.testclient import TestClient
from test_app import Detector, library, make_comic, rows, sign_in, store  # noqa: F401 (fixtures)

from panelglide import worker
from panelglide.libraries import Folders
from panelglide.scan import scan
from panelglide.web import Scanner, create_app

NEW = "a longer one"


@pytest.fixture
def folders(library, tmp_path):
    more = tmp_path / "libraries"
    make_comic(more / "manga" / "S" / "Saga Vol. 1 (5)" / "saga.cbz", colour=50)
    make_comic(more / "manga" / "O" / "Other Vol. 3 (2)" / "copy.cbz", colour=51)
    (more / ".hidden").mkdir()
    (more / "empty").mkdir()
    return Folders(library, more)


@pytest.fixture
def client(store, folders):
    scanner = Scanner(store, folders)
    scanner.start = scanner.run         # at once, for the tests
    scanner.run()
    c = TestClient(create_app(store, folders, "secret", scanner=scanner))
    sign_in(c)
    return c


def add(client, folder="manga", name="Manga"):
    r = client.post("/api/libraries", json={"name": name, "folder": folder})
    return r.json()["id"] if r.status_code == 200 else r.status_code


def titles(c, library=None):
    return [x["title"] for x in c.get("/api/comics", params={"library": library} if library else {}).json()]


def test_folders_that_can_be_added(client, folders, tmp_path):
    assert client.get("/api/libraries").json() == {
        "libraries": [{"id": "main", "name": "Comics", "folder": "", "comics": 2, "upload": True, "error": None}],
        "available": ["empty", "manga"]}
    for folder in ("..", "../comics", "manga/S", ".hidden", "none", "", str(tmp_path)):
        assert add(client, folder) == 409, folder
    key = add(client)
    assert len(titles(client, key)) == 2 and len(titles(client, "main")) == 2 and len(titles(client)) == 4
    assert client.get("/api/libraries").json()["available"] == ["empty"]
    assert add(client, "empty", "MANGA") == 409
    assert client.put(f"/api/libraries/{key}", json={"name": "Comics"}).status_code == 409
    assert client.put(f"/api/libraries/{key}", json={"name": "Mangas"}).status_code == 204
    assert [one["name"] for one in client.get("/api/me").json()["libraries"]] == ["Comics", "Mangas"]


def test_a_folder_that_holds_the_first_library_cannot_be_added(store, library, tmp_path):
    assert Folders(tmp_path / "comics" / "A", tmp_path).available([""]) == ["data"]


def test_without_a_folder_for_more(store, library):
    assert Folders(library).available([]) == [""]
    assert Folders(library, library / "none").available([""]) == []


def test_the_same_series_in_two_libraries_is_two_series(client):
    key = add(client)
    others = [c for c in client.get("/api/comics").json() if c["series_key"] == "other"]
    assert [(c["position"], c["library"]) for c in others] in ([(0, "main"), (0, key)], [(0, key), (0, "main")])
    body = {"library": key, "key": "other", "direction": "rtl"}
    assert client.put("/api/series/direction", json=body).status_code == 204
    assert {c["library"]: c["direction"] for c in client.get("/api/comics").json() if c["series_key"] == "other"} == {"main": "ltr", key: "rtl"}
    assert client.get("/api/stats", params={"library": key}).json()["series"] == 2
    assert all(c["library"] == key for s in client.get("/api/home", params={"library": key}).json() for c in s["comics"])


def test_a_user_with_one_library(client):
    key = add(client)
    client.post("/api/users", json={"name": "Kid", "password": NEW, "tag_access": "all", "all_libraries": False, "libraries": [key]})
    kid = TestClient(client.app)
    sign_in(kid, NEW, "Kid")
    assert kid.get("/api/me").json()["libraries"] == [{"id": key, "name": "Manga", "upload": False}]
    assert len(titles(kid)) == 2 and titles(kid, "main") == [] and kid.get("/api/stats").json()["comics"] == 2
    hidden = next(c["id"] for c in client.get("/api/comics").json() if c["library"] == "main")
    assert kid.get(f"/api/comics/{hidden}").status_code == 404


def test_removing_hides_and_adding_again_brings_back(client, store, folders):
    key = add(client)
    comic = client.get("/api/comics", params={"library": key}).json()[0]["id"]
    client.put(f"/api/comics/{comic}/place", json={"page": 1})
    assert client.delete(f"/api/libraries/{key}").status_code == 204
    assert len(titles(client)) == 2 and client.get(f"/api/comics/{comic}").status_code == 404
    assert client.get("/api/status").json()["counts"] == {"queued": 2}
    assert len(client.get("/api/me").json()["libraries"]) == 1
    claimed = [store.claim()["library"], store.claim()["library"], store.claim()]
    assert claimed == ["main", "main", None]
    assert (folders.more / "manga").is_dir()
    assert add(client, name="Again") == key
    assert client.get(f"/api/comics/{comic}").json()["place"]["page"] == 1


def test_a_library_that_is_not_there_leaves_the_others_alone(client, store, folders, tmp_path):
    key = add(client)
    shutil.move(folders.more / "manga", tmp_path / "away")
    make_comic(folders.main / "New (7)" / "new.cbz", colour=70)
    client.post("/api/scan")
    assert len(titles(client, "main")) == 3 and not any(c["missing"] for c in client.get("/api/comics").json())
    found = {one["id"]: one["error"] for one in client.get("/api/libraries").json()["libraries"]}
    assert found == {"main": None, key: "The library folder is not there"}
    assert client.get("/api/status").json()["scan"]["error"] == "Manga: The library folder is not there"


@pytest.mark.parametrize("first", ["main", "manga"])
def test_a_file_moved_to_another_library_keeps_everything(client, store, folders, first):
    key = add(client)
    comic = rows(store)["Good, Vol. 1"]["id"]
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [comic], "tagged": True})
    client.put(f"/api/comics/{comic}/place", json={"page": 1})
    shutil.move(folders.main / "A" / "Good (1)", folders.more / "manga" / "Good (1)")
    for one in ("main", key) if first == "main" else (key, "main"):
        scan(store, folders, one)
    moved = client.get(f"/api/comics/{comic}").json()
    assert (moved["library"], moved["missing"], moved["place"]["page"], moved["tags"]) == (key, False, 1, [tag])
    assert len(titles(client)) == 4


def test_a_copy_in_another_library_is_another_comic(client, store, folders):
    key = add(client)
    shutil.copytree(folders.main / "A" / "Good (1)", folders.more / "manga" / "Good (1)")
    scan(store, folders, key)
    assert titles(client).count("Good, Vol. 1") == 2


def test_pages_and_panels_come_from_the_right_folder(client, store, folders):
    key = add(client)
    comic = client.get("/api/comics", params={"library": key}).json()[0]["id"]
    assert client.get(f"/api/comics/{comic}/pages/0").status_code == client.get(f"/api/comics/{comic}/cover").status_code == 200
    store.set("running", True)
    store.bump(comic)
    worker.process(store, folders, store.claim(), Detector())
    assert store.comic(comic)["state"] == "done"


def test_a_scan_asked_for_during_a_scan_follows_it(store, library, monkeypatch):
    scanner, seen = Scanner(store, library), []

    def fake(*_):
        seen.append(1)
        if len(seen) == 1:
            scanner.run()
        return {}
    monkeypatch.setattr("panelglide.web.scan", fake)
    scanner.run()
    assert len(seen) == 2 and not store.get("scan")["active"]


def test_everything_moved_out_of_a_library_waits_until_that_one_is_removed(client, store, folders):
    """An empty folder can also be one that is not mounted, so the files are neither taken over nor added as new."""
    key = add(client)
    good = rows(store)["Good, Vol. 1"]["id"]
    tag = client.post("/api/tags", json={"name": "Adult"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [good], "tagged": True})
    client.put(f"/api/comics/{good}/place", json={"page": 1})
    for one in list(folders.main.iterdir()):
        shutil.move(one, folders.more / "manga" / one.name)
    for _ in range(2):
        client.post("/api/scan")
        assert len(titles(client, key)) == 2 and len(titles(client)) == 4
    error = next(one["error"] for one in client.get("/api/libraries").json()["libraries"] if one["id"] == key)
    assert "2 files" in error and "Comics" in error
    assert client.delete("/api/libraries/main").status_code == 204      # scans again
    found = client.get(f"/api/comics/{good}").json()
    assert (found["library"], found["tags"], found["place"]["page"]) == (key, [tag], 1)
    assert len(titles(client)) == 4
    assert all(one["error"] is None for one in client.get("/api/libraries").json()["libraries"])


@pytest.mark.parametrize("left", ["nothing", "empty"])
def test_comics_of_a_library_that_is_not_there_wait(client, store, folders, tmp_path, left):
    key = add(client)
    shutil.move(folders.more / "manga", tmp_path / "away")
    if left == "empty":
        (folders.more / "manga").mkdir()
    store.set("running", True)
    claimed = []
    while comic := worker.take(store, folders):
        claimed.append(comic["library"])
    assert claimed == ["main", "main"]
    # gone between taking it and reading it
    comic = store.claim()
    assert comic["library"] == key
    worker.process(store, folders, comic, Detector())
    assert store.comic(comic["id"])["state"] == "queued"
    if left == "empty":
        (folders.more / "manga").rmdir()
    shutil.move(tmp_path / "away", folders.more / "manga")
    assert worker.take(store, folders)["library"] == key


def test_the_name_of_a_library_with_only_hidden_comics_is_not_told(client, store):
    manga = add(client)
    tag = store.save_tag("Kid")
    store.save_user(name="Kid", password=NEW, tags=[tag])
    kid = TestClient(client.app)
    sign_in(kid, NEW, "Kid")

    def names():
        return [one["name"] for one in kid.get("/api/me").json()["libraries"]]
    assert names() == []
    store.tag(tag, [client.get("/api/comics", params={"library": manga}).json()[0]["id"]], True)
    assert names() == ["Manga"]
    store.save_user(store.user_named("Kid")["id"], tag_access="except")
    assert names() == ["Comics", "Manga"]
    store.save_user(store.user_named("Kid")["id"], tag_access="all")
    add(client, "empty", "Empty")
    assert names() == ["Comics", "Empty", "Manga"]
