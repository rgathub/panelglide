"""Keeping a library tidy: skipped folders, comics whose files are gone, and genres with another name."""
import shutil
import sqlite3

import epubs
import pytest
from fastapi.testclient import TestClient
from helpers import make_comic, sign_in, with_info
from old_databases import TWENTY

from panelglide.scan import LibraryUnavailable, scan
from panelglide.store import Store
from panelglide.web import Scanner, create_app

GOOD = "Good, Vol. 1"


def info(genres):
    return f"<ComicInfo><Genre>{genres}</Genre></ComicInfo>"


@pytest.fixture
def client(store, library):
    with_info(library / "C" / "one.cbz", info("Horror, Comics &amp; Graphic Novels"))
    with_info(library / "C" / "two.cbz", info("horror, Comics"), pages=3)
    scanner = Scanner(store, library.parent)
    scanner.start = scanner.run     # at once, for the tests
    scanner.run()
    with TestClient(create_app(store, library.parent, "secret", scanner=scanner)) as c:
        sign_in(c)
        c.scanner = scanner
        yield c


def comics(c):
    return {x["title"]: x for x in c.get("/api/comics").json()}


def genres(c, title):
    return comics(c)[title]["genres"]


# --- skipped folders ---

def test_a_folder_with_the_file_is_skipped_with_all_in_it(client, store, library):
    make_comic(library / "C" / "deep" / "three.cbz", colour=30)
    (library / "C" / ".ignore").touch()
    client.scanner.run()
    found = comics(client)
    assert found["one"]["missing"] and found["two"]["missing"] and "three" not in found and not found[GOOD]["missing"]
    assert client.get("/api/libraries").json()["libraries"][0]["skipped"] == 1
    store.save_place("admin", found["one"]["id"], 1, 0)
    (library / "C" / ".ignore").unlink()
    client.scanner.run()
    found = comics(client)
    assert not found["one"]["missing"] and found["one"]["place"] == {"page": 1, "panel": 0} and "three" in found
    assert client.get("/api/libraries").json()["libraries"][0]["skipped"] == 0


def test_the_file_does_nothing_in_the_library_itself(client, library):
    (library / ".ignore").touch()
    client.scanner.run()
    assert not any(c["missing"] for c in comics(client).values())


def test_every_folder_can_be_skipped(client, store, library):
    for folder in "ABC":
        (library / folder / ".ignore").touch()
    assert scan(store, library.parent)["missing"] == 4       # not taken for a folder that is not mounted


def test_one_skipped_folder_does_not_excuse_the_others(client, store, library):
    (library / "extras").mkdir()
    (library / "extras" / ".ignore").touch()
    for file in library.rglob("*.cbz"):
        file.unlink()
    with pytest.raises(LibraryUnavailable):
        scan(store, library.parent)
    assert not any(c["missing"] for c in comics(client).values())


# --- clearing ---

def clear(c, *titles):
    found = comics(c)
    return c.post("/api/comics/clear", json={"comics": [found[t]["id"] for t in titles]})


def test_clear_what_is_missing(client, store, library):
    key = comics(client)["one"]["id"]
    store.save_place("admin", key, 1, 0)
    store.add_reading("admin", key, 90, 1)
    (library / "C" / "one.cbz").rename(library.parent / "kept.cbz")
    client.scanner.run()
    before = client.get("/api/stats").json()["days"]
    assert clear(client, "one", "two").json() == {"cleared": 1}      # the other is still there
    assert "one" not in comics(client) and "two" in comics(client) and client.get("/api/stats").json()["days"] == before
    (library.parent / "kept.cbz").rename(library / "C" / "one.cbz")
    client.scanner.run()
    assert comics(client)["one"]["id"] == key and comics(client)["one"]["place"]


def test_a_file_that_is_back_is_not_cleared(client, library):
    (library / "C" / "one.cbz").rename(library.parent / "kept.cbz")
    client.scanner.run()
    (library.parent / "kept.cbz").rename(library / "C" / "one.cbz")
    assert clear(client, "one").json() == {"cleared": 0} and "one" in comics(client)


def test_a_skipped_one_can_be_cleared(client, library):
    (library / "C" / ".ignore").touch()
    client.scanner.run()
    assert clear(client, "one", "two").json() == {"cleared": 2}
    assert (library / "C" / "one.cbz").exists()


def test_one_behind_a_link_can_be_cleared(client, library):
    shutil.move(library / "C", library.parent / "elsewhere")
    try:
        (library / "C").symlink_to(library.parent / "elsewhere", target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    client.scanner.run()        # does not follow it
    assert clear(client, "one").json() == {"cleared": 1}


def test_nothing_is_cleared_while_the_folder_is_away(client, store, library):
    (library / "C" / "one.cbz").unlink()
    client.scanner.run()
    shutil.move(library, library.parent / "away")
    assert clear(client, "one").status_code == 409
    library.mkdir()
    assert clear(client, "one").status_code == 409 and comics(client)["one"]["missing"]
    with pytest.raises(LibraryUnavailable):
        scan(store, library.parent)


def test_only_the_admin_tidies(client, store):
    store.save_user(name="Kid", password="a longer one", tag_access="all", edit=True)
    client.post("/api/logout")
    sign_in(client, "a longer one", "Kid")
    assert client.post("/api/comics/clear", json={"comics": []}).status_code == 403
    assert client.get("/api/genres").status_code == 403
    assert client.put("/api/genres", json={"genre": "Horror", "name": "Fear"}).status_code == 403
    assert client.post("/api/genres/undo", json={"genre": "Horror"}).status_code == 403


# --- genres ---

def change(c, genre, name):
    return c.put("/api/genres", json={"genre": genre, "name": name}).status_code


def test_a_genre_gets_another_name_for_good(client, library):
    assert change(client, "Horror", " Fear ") == 204
    assert genres(client, "one") == ["Fear", "Comics & Graphic Novels"] and genres(client, "two") == ["Fear", "Comics"]
    with_info(library / "C" / "new.cbz", info("HORROR"), pages=4)
    client.scanner.run()
    assert genres(client, "new") == ["Fear"] and genres(client, "one")[0] == "Fear"
    assert client.get("/api/genres").json() == {"genres": ["Comics", "Comics & Graphic Novels", "Fear", "Manga"], "both": [], "changed": [{"genre": "Horror", "name": "Fear"}]}
    details = client.get(f"/api/comics/{comics(client)['one']['id']}/details").json()
    assert details["found"] == {}       # not a correction
    assert client.post("/api/genres/undo", json={"genre": "horror"}).status_code == 204
    assert genres(client, "one")[0] == "Horror" and genres(client, "new") == ["HORROR"]


def test_merge_and_remove(client):
    assert change(client, "Comics & Graphic Novels", "comics") == 204
    assert genres(client, "one") == ["Horror", "Comics"]        # as it is spelled already
    assert change(client, "Horror", "Comics") == 204
    assert genres(client, "one") == genres(client, "two") == ["Comics"]      # once
    assert change(client, "Comics", "") == 204
    assert genres(client, "one") == genres(client, "two") == []
    client.scanner.run()
    assert genres(client, "one") == []
    assert {g["name"] for g in client.get("/api/genres").json()["changed"]} == {""}
    assert change(client, "None such", "X") == 404


def test_names_that_lead_to_each_other(client):
    change(client, "Horror", "Fear")
    assert change(client, "Comics", "Horror") == 409        # it would not keep that name
    change(client, "Fear", "Horror")
    client.scanner.run()
    assert genres(client, "two") == ["Horror", "Comics"]
    assert change(client, "Horror", "horror") == 204
    client.scanner.run()
    assert genres(client, "one")[0] == genres(client, "two")[0] == "horror"
    assert change(client, "Horror", "A, B") == 422


def test_the_spelling_that_was_changed_is_listed(client):
    assert change(client, "horror", "Horror") == 204
    assert client.get("/api/genres").json()["changed"] == [{"genre": "horror", "name": "Horror"}]
    assert client.post("/api/genres/undo", json={"genre": "horror"}).status_code == 204
    assert genres(client, "two")[0] == "horror"


def test_genres_by_hand_change_once(client, store):
    key = comics(client)["one"]["id"]
    put = lambda *names: client.put("/api/details/rows", json={"rows": [{"id": key, "genres": list(names)}]}).status_code
    assert put("Horror", "Mine") == 204
    change(client, "Horror", "Fear")
    assert genres(client, "one") == ["Fear", "Mine"]
    assert client.get(f"/api/comics/{key}/details").json()["found"]["genres"] == ["Fear", "Comics & Graphic Novels"]
    assert put("Horror") == 204
    client.scanner.run()
    assert genres(client, "one") == ["Horror"]
    client.post("/api/genres/undo", json={"genre": "Horror"})
    assert client.get(f"/api/comics/{key}/details").json()["found"]["genres"] == ["Horror", "Comics & Graphic Novels"]


def test_what_a_comic_lacks(client):
    one, good = comics(client)["one"], comics(client)[GOOD]
    assert "genre" not in one["lacks"] and {"year", "publisher", "description"} <= set(one["lacks"])
    assert "author" not in good["lacks"] and one["size"] > 0


def test_a_tag_of_a_file_gets_another_name_as_a_genre_does(client, library):
    with_info(library / "C" / "three.cbz", "<ComicInfo><Genre>War</Genre><Tags>Horror, Loan</Tags></ComicInfo>", pages=5)
    client.scanner.run()
    assert (genres(client, "three"), comics(client)["three"]["labels"]) == (["War"], ["Horror", "Loan"])
    assert change(client, "Horror", "Fear") == 204 and change(client, "Loan", "") == 204
    client.scanner.run()
    assert comics(client)["three"]["labels"] == ["Fear"] and genres(client, "two") == ["Fear", "Comics"]
    assert "Fear" in client.get("/api/genres").json()["genres"]
    client.post("/api/genres/undo", json={"genre": "Loan"})
    assert comics(client)["three"]["labels"] == ["Fear", "Loan"]


def test_an_upgrade_parts_tags_and_genres(client, store, library):
    """Before version 32 the tags of the files were genres."""
    with_info(library / "C" / "three.cbz", "<ComicInfo><Genre>War</Genre><Tags>Loan</Tags></ComicInfo>", pages=5)
    epubs.book(library / "B" / "book.epub")
    client.scanner.run()
    ids = {title: c["id"] for title, c in comics(client).items()}
    with store.db() as db:
        db.execute("UPDATE epubs SET found=json_set(json_remove(found, '$.details.labels'), '$.details.tags', json('[\"Night\"]'))")
        db.execute("UPDATE comic_info SET found=json_set(json_remove(found, '$.labels', '$.genres'), '$.tags', json('[\"War\", \"Loan\"]')) WHERE json_extract(found, '$.labels') IS NOT NULL")
        db.execute("INSERT INTO comic_tags VALUES (?,1,'Loan'),(?,0,'Manga')", (ids["three"], ids[GOOD]))
        db.execute("DROP TABLE comic_labels")
        db.execute("ALTER TABLE comics DROP COLUMN finder")
        db.execute("ALTER TABLE users DROP COLUMN watch")
        db.execute("ALTER TABLE users DROP COLUMN admin")
        db.execute("ALTER TABLE keys DROP COLUMN admin")
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=31")
    Store(store.data)
    client.scanner.run()
    now = comics(client)
    assert (now["three"]["genres"], now["three"]["labels"]) == (["War"], ["Loan"])
    assert (now[GOOD]["genres"], now[GOOD]["labels"]) == ([], ["Manga"])
    book, = (c for c in now.values() if c["kind"] == "book")
    assert (book["genres"], book["labels"]) == ([], ["Night"])


def test_upgrade_from_16(tmp_path):
    Store(tmp_path)
    db = sqlite3.connect(tmp_path / "panelglide.db")
    for change in ("DROP TABLE genre_rules", *TWENTY, "PRAGMA user_version=16"):
        db.execute(change)
    db.commit()
    db.close()
    assert Store(tmp_path).genres() == {"genres": [], "both": [], "changed": []}
