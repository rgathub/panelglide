"""More like this: titles that share something with one."""
import shutil

import pytest
from helpers import give, make_comic

from panelglide.scan import scan


@pytest.fixture
def client(checkup_client):
    return checkup_client


@pytest.fixture
def add(client, store, library):
    """Adds titles by name, each with its details. Returns their ids."""
    for old in library.iterdir():
        shutil.rmtree(old) if old.is_dir() else old.unlink()

    def make(**wanted):
        for name in wanted:
            make_comic(library / name / f"{name}.cbz", colour=len(list(library.iterdir())), pages=1)
        scan(store, library.parent)
        with store.db() as db:
            ids = {path.split("/")[0]: key for key, path in db.execute("SELECT id, path FROM comics")}
        for name, details in wanted.items():
            r = client.put(f"/api/comics/{ids[name]}/details", json={"title": name, **details})
            assert r.status_code in (200, 204), r.text
        return ids
    return make


def like(c, key):
    r = c.get(f"/api/comics/{key}/like")
    assert r.status_code == 200, r.text
    return [x["title"] for x in r.json()]


def test_what_counts_most(client, add):
    ids = add(It=dict(authors=["Ann"], characters=["Mask"], teams=["League"], genres=["Rare", "Common"]), Both=dict(authors=["Ann"], characters=["Mask"]),
              One=dict(characters=["Mask"]), Team=dict(teams=["League"]), Genre=dict(genres=["Rare"]), **{f"N{i}": dict(genres=["Common"]) for i in range(12)})
    found = like(client, ids["It"])
    assert found[:3] == ["Both", "One", "Team"] and found[3] == "Genre" and not any(t.startswith("N") for t in found)


def test_nothing_in_common(client, add):
    ids = add(It=dict(authors=["Ann"]), Other=dict(authors=["Bo"]), Bare={})
    assert like(client, ids["It"]) == [] and like(client, ids["Bare"]) == []


def test_not_its_own_series_nor_a_copy_nor_one_that_is_gone(client, store, library, add):
    ids = add(It=dict(authors=["Ann"], series="S", series_index=1), Next=dict(authors=["Ann"], series="s", series_index=2), Copy=dict(authors=["Ann"], title="it!"),
              Gone=dict(authors=["Ann"]), Good=dict(authors=["Ann"]), Far=dict(authors=["Bo"]))
    (library / "Gone/Gone.cbz").unlink()
    scan(store, library.parent)
    assert like(client, ids["It"]) == ["Good"]


def test_a_few_of_each(client, add):
    """Four by one author at most, the first unread of a series, and those that were read last."""
    ids = add(It=dict(authors=["Ann"], genres=["Rare"]), **{f"A{i}": dict(authors=["Ann"]) for i in range(6)},
              V1=dict(authors=["Bo"], genres=["Rare"], series="V", series_index=1), V2=dict(authors=["Bo"], genres=["Rare"], series="V", series_index=2),
              V3=dict(authors=["Bo"], genres=["Rare"], series="V", series_index=3), **{f"X{i}": {} for i in range(12)})
    client.put(f"/api/comics/{ids['V1']}/finished", json={"finished": True})
    found = like(client, ids["It"])
    assert sum(t.startswith("A") for t in found) == 4 and [t for t in found if t.startswith("V")] == ["V2"]
    for i in range(6):
        client.put(f"/api/comics/{ids[f'A{i}']}/finished", json={"finished": True})
    assert like(client, ids["It"])[0] == "V2"


def test_twelve_at_most(client, add):
    ids = add(It=dict(characters=["Mask"]), **{f"C{i}": dict(characters=["Mask"]) for i in range(15)}, **{f"X{i}": {} for i in range(5)})
    assert len(like(client, ids["It"])) == 12


def test_only_what_one_may_see(client, add, kid):
    ids = add(It=dict(authors=["Ann"]), Seen=dict(authors=["Ann"]), Unseen=dict(authors=["Ann"]), Far={})
    give(client, kid, ids["It"], ids["Seen"])
    assert like(kid, ids["It"]) == ["Seen"]
    assert kid.get(f"/api/comics/{ids['Unseen']}/like").status_code == 404


def test_capitals_make_no_other_genre_or_tag(client, add):
    others = {f"N{i}": dict(authors=[f"A{i}"]) for i in range(8)}
    ids = add(It=dict(genres=["Rare"], labels=["ÉLAN"]), One=dict(genres=["rare"], labels=["élan"]), **others)
    assert like(client, ids["It"]) == ["One"]
    listed = client.get("/api/genres").json()
    assert (listed["genres"], listed["both"]) == (["Rare", "ÉLAN"], [])      # each once
    figures = client.get("/api/stats").json()
    assert (figures["top_genres"], figures["top_tags"]) == ([["Rare", 2]], [["ÉLAN", 2]])
