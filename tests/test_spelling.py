"""The same letters, stored in another way: "é" is one character, or an "e" and an accent. They look the same."""
import json
import unicodedata

from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)
from test_comicinfo import with_info
from test_edit import details, put

from panelglide.scan import scan
from panelglide.shelves import composed
from panelglide.store import Store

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


def older(store, *changes):
    """The database as version 18 kept it, with these changes, opened by this version."""
    from test_upgrade import TWENTY
    with store.db() as db:
        for change, *values in (*((c,) for c in TWENTY), *changes):
            db.execute(change, values)
        db.execute("PRAGMA user_version=18")
    return Store(store.data)


def test_an_upgrade_mends_what_is_stored(client, store, library):
    both(store, library)
    sign_in(client)
    key = rows(store)[f"{ONE} 2"]["id"]
    older(store, ("UPDATE comics SET title=?, series=?, authors=?, missing=1 WHERE id=?", TWO, TWO, f"{ONE}, {TWO}", key),
          ("INSERT INTO comic_authors VALUES (?,1,?)", key, TWO), ("UPDATE comic_tags SET tag=? WHERE comic_id=?", TWO, key),
          ("INSERT INTO comic_roles VALUES (?,?,'Writer')", key, TWO),
          ("INSERT INTO corrected VALUES (?,?,?)", key, "authors", json.dumps([TWO])),
          ("INSERT INTO hidden VALUES ('admin','main',?,'',9e12)", TWO.casefold()))
    values, found = store.details(key)
    assert (values["title"], values["series"], values["authors"], values["genres"]) == (ONE, ONE, [ONE], [ONE])
    assert values["roles"] == [[ONE, "Writer"]] and found == {"authors": [ONE]}
    with store.db() as db:
        assert db.execute("SELECT authors FROM comics WHERE id=?", (key,)).fetchone()[0] == ONE
    assert {c["series_hidden"] for c in ours(client)} == {True}        # hidden from Home before, so hidden now


def test_genre_rules_of_an_older_version(client, store, library):
    both(store, library)
    sign_in(client)
    change = "INSERT INTO genre_rules VALUES (?,?,?)"
    older(store, (change, TWO.casefold(), TWO, "Gauls"), (change, "comics", "Comics", TWO))
    scan(store, library.parent)
    assert {tuple(c["genres"]) for c in ours(client)} == {("Gauls",)}
    assert {(g["genre"], g["name"]) for g in client.get("/api/genres").json()["changed"]} == {(ONE, "Gauls"), ("Comics", ONE)}
    assert client.post("/api/genres/undo", json={"genre": ONE}).status_code == 204
    scan(store, library.parent)
    assert {tuple(c["genres"]) for c in ours(client)} == {(ONE,)}


def test_a_genre_left_out_in_one_form_only_stays(client, store, library):
    both(store, library)
    sign_in(client)
    key = rows(store)[f"{ONE} 2"]["id"]
    older(store, ("INSERT INTO genre_rules VALUES (?,?,'')", TWO.casefold(), TWO), ("DELETE FROM comic_tags WHERE comic_id=?", key))
    scan(store, library.parent)
    assert {tuple(c["genres"]) for c in ours(client)} == {(ONE,)}


def test_japanese_names_keep_their_own_characters():
    assert composed("\ufa19") == "\ufa19" and composed("\ufa19" + TWO) == "\ufa19" + ONE


def test_typed_names_are_the_same_too(client, store, library):
    both(store, library)
    sign_in(client)
    key = rows(store)["Good, Vol. 1"]["id"]
    put(client, key, series=TWO, authors=[ONE, TWO], genres=[TWO], description=TWO)
    values = details(client, key)["values"]
    assert values["series"] == values["description"] == ONE and values["authors"] == values["genres"] == [ONE]
