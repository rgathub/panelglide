"""The same letters, stored in another way: "é" is one character, or an "e" and an accent. They look the same."""
import json
import unicodedata

from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)
from test_comicinfo import with_info
from test_edit import details, put

from panelglide.scan import scan

ONE, TWO = (unicodedata.normalize(form, "Astérix") for form in ("NFC", "NFD"))
INFO = "<ComicInfo><Title>{0} {1}</Title><Series>{0}</Series><Number>{1}</Number><Writer>{0}</Writer><Genre>{0}</Genre></ComicInfo>"


def both(store, library):
    for number, name in ((1, ONE), (2, TWO)):
        with_info(library / f"A/{number}/{number}.cbz", INFO.format(name, number), pages=number + 5)
    scan(store, library.parent)


def ours(client):
    return [c for c in client.get("/api/comics").json() if c["title"].startswith("Ast")]


def test_they_are_one_series_author_and_genre(client, store, library):
    assert ONE != TWO
    both(store, library)
    sign_in(client)
    found = ours(client)
    assert [c["title"] for c in sorted(found, key=lambda c: c["position"])] == [f"{ONE} 1", f"{ONE} 2"]
    for of in ("series", "series_key"):
        assert len({c[of] for c in found}) == 1
    for of in ("authors", "genres"):
        assert {tuple(c[of]) for c in found} == {(ONE,)}


def test_the_next_scan_mends_what_an_older_version_stored(client, store, library):
    both(store, library)
    sign_in(client)
    key = rows(store)[f"{ONE} 2"]["id"]
    with store.db() as db:      # as it was before
        db.execute("UPDATE comics SET series=?, authors=? WHERE id=?", (TWO, TWO, key))
        db.execute("UPDATE comic_authors SET name=? WHERE comic_id=?", (TWO, key))
        db.execute("UPDATE comic_tags SET tag=? WHERE comic_id=?", (TWO, key))
        db.execute("INSERT INTO corrected VALUES (?,?,?)", (key, "authors", json.dumps([TWO])))
    assert len({c["series_key"] for c in ours(client)}) == 1        # before the scan too
    scan(store, library.parent)
    values = details(client, key)["values"]
    assert values["series"] == ONE and values["authors"] == values["genres"] == [ONE]
    assert details(client, key)["found"] == {"authors": [ONE]}      # still a correction


def test_typed_names_are_the_same_too(client, store, library):
    both(store, library)
    sign_in(client)
    key = rows(store)["Good, Vol. 1"]["id"]
    put(client, key, series=TWO, authors=[ONE, TWO], genres=[TWO], description=TWO)
    values = details(client, key)["values"]
    assert values["series"] == values["description"] == ONE and values["authors"] == values["genres"] == [ONE]


def test_a_genre_renamed_by_an_older_version(client, store, library):
    both(store, library)
    sign_in(client)
    with store.db() as db:
        db.execute("INSERT INTO genre_rules VALUES (?,?,?)", (TWO.casefold(), TWO, "Gauls"))
    scan(store, library.parent)
    assert {tuple(c["genres"]) for c in ours(client)} == {("Gauls",)}
    changed = client.get("/api/genres").json()["changed"]
    assert client.post("/api/genres/undo", json={"genre": changed[0]["genre"]}).status_code == 204
    scan(store, library.parent)
    assert {tuple(c["genres"]) for c in ours(client)} == {(ONE,)}
