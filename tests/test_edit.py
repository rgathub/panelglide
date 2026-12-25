"""Correcting details: what the owner typed stays, what the scan found stays known."""
import io
import os
import shutil

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_access import NEW, give, kid  # noqa: F401 (fixture)
from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

from panelglide.scan import scan

OPF = """<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:subject>{genre}</dc:subject><dc:publisher>{publisher}</dc:publisher>
<dc:date>{year}-01-01T00:00:00+00:00</dc:date><dc:description>{description}</dc:description>
<meta name="calibre:series" content="{series}"/><meta name="calibre:series_index" content="{number}"/></metadata></package>"""
FIRST = dict(title="First  one", author="Ann", genre="Manga", publisher="P1", year=2001, description="D1", series="S1", number=1)
SECOND = dict(title="Second", author="Bo", genre="Horror", publisher="P2", year=2002, description="D2", series="S2", number=2)
MINE = {"title": "Mine", "authors": ["Cy, Jr.", "Di"], "series": "My series", "series_index": 7.5, "publisher": "Me", "year": 1999,
        "genres": ["Noir"], "description": "Line\n\nline"}
MORE = {"characters": [], "teams": [], "arcs": [], "language": "", "isbn": ""}
EMPTY = {**MORE, "authors": [], "series": "", "series_index": None, "publisher": "", "year": None, "genres": [], "description": "", "roles": []}


def write(library, values):
    (library / "A/Good (1)/metadata.opf").write_text(OPF.format(**values), "utf-8")


@pytest.fixture
def good(client, store, library):
    """The id of a comic with every detail, and the admin signed in."""
    sign_in(client)
    key = rows(store)["Good, Vol. 1"]["id"]
    write(library, FIRST)
    scan(store, library.parent)
    return key


def found_as(values):
    return {"title": values["title"], "authors": [values["author"]], "series": values["series"], "series_index": values["number"],
            "publisher": values["publisher"], "year": values["year"], "genres": [values["genre"]], "description": values["description"], "roles": [], **MORE}


def details(c, key):
    return c.get(f"/api/comics/{key}/details").json()


def put(c, key, status=204, **changes):
    answer = c.put(f"/api/comics/{key}/details", json=changes)
    assert answer.status_code == status, answer.text
    return answer


def several(c, ids, status=204, **changes):
    answer = c.put("/api/details", json={"comics": ids, **changes})
    assert answer.status_code == status, answer.text
    return answer


@pytest.mark.parametrize("field", MINE)
def test_a_corrected_field_stays_and_the_others_follow_the_scan(client, store, library, good, field):
    put(client, good, **{field: MINE[field]})
    assert details(client, good)["values"] == {**found_as(FIRST), field: MINE[field]}
    assert details(client, good)["found"] == {field: found_as(FIRST)[field]}
    write(library, SECOND)
    scan(store, library.parent)
    now = details(client, good)
    assert now["values"] == {**found_as(SECOND), field: MINE[field]} and now["found"] == {field: found_as(SECOND)[field]}
    put(client, good, back=[field])
    now = details(client, good)
    assert now["values"] == found_as(SECOND) and now["found"] == {}


def test_emptied_fields_stay_empty_and_come_back(client, store, library, good):
    put(client, good, **EMPTY)
    scan(store, library.parent)
    assert details(client, good)["values"] == {"title": FIRST["title"], **EMPTY}
    shown = client.get(f"/api/comics/{good}").json()
    assert (shown["series"], shown["series_index"], shown["authors"], shown["genres"]) == ("", None, [], [])
    put(client, good, back=list(EMPTY))
    assert details(client, good)["values"] == found_as(FIRST)


def test_everything_shows_the_corrected_details(client, good):
    put(client, good, **MINE)
    shown = next(c for c in client.get("/api/comics").json() if c["id"] == good)
    assert all(shown[k] == v for k, v in MINE.items() if k != "description") and shown["series_key"] == "my series"
    assert client.get(f"/api/comics/{good}").json()["description"] == MINE["description"]
    figures = client.get("/api/stats").json()
    assert ["Noir", 1] in figures["top_genres"] and ["Di", 1] in figures["top_authors"]
    assert "Manga" not in str(figures["top_genres"])


def test_typing_the_found_value_again_is_no_correction(client, good):
    put(client, good, publisher="X", series="Y")
    put(client, good, publisher="P1", series="S1", year=2001)
    assert details(client, good)["found"] == {}


def test_a_genre_does_not_turn_the_reading_direction(client, store, good):
    put(client, good, genres=["Noir"])
    before = store.comic(good)["direction"]
    put(client, good, genres=["Noir", "Manga"])
    assert store.comic(good)["direction"] == before


def test_spaces_and_doubles_are_tidied(client, good):
    put(client, good, title="  A   b ", authors=[" Ann ", "ann", "", "Bo"], description="  x\r\ny  ")
    values = details(client, good)["values"]
    assert (values["title"], values["authors"], values["description"]) == ("A b", ["Ann", "Bo"], "x\ny")


@pytest.mark.parametrize("field, value, said", [
    ("year", 1999.5, "The year must be a whole number"), ("year", "soon", "The year must be a whole number"),
    ("title", "  ", "title cannot be empty"), ("title", None, ""), ("title", "x" * 501, "500"), ("year", 99999, "1000 and 9999"), ("year", 12, "1000"),
    ("series_index", -1, "number"), ("series_index", 1e9, "number"), ("genres", ["x" * 201], "200"), ("authors", [f"a{n}" for n in range(101)], "100"),
    ("description", "x" * 20_001, "20000"), ("back", ["nothing"], ""), ("title", "\ud800", "")])
def test_wrong_values_save_nothing(client, good, field, value, said):
    import json
    answer = client.put(f"/api/comics/{good}/details", content=json.dumps({"publisher": "Z", field: value}),
                        headers={"Content-Type": "application/json"})
    assert answer.status_code == 422 and said in answer.json()["detail"] and answer.json()["field"] == field
    assert details(client, good)["values"] == found_as(FIRST)


def test_a_moved_file_keeps_its_corrections(client, store, library, good):
    put(client, good, title="Mine", cover_page=1, version=details(client, good)["version"])
    shutil.move(library / "A/Good (1)", library / "A/Elsewhere (5)")
    scan(store, library.parent)
    now = details(client, good)
    assert now["values"]["title"] == "Mine" and now["cover_page"] == 1 and now["found"] == {"title": "First  one"}


def test_a_replaced_file_keeps_all_but_the_cover_page(client, store, library, good):
    put(client, good, title="Mine", cover_page=1, version=details(client, good)["version"])
    make_comic(library / "A/Good (1)/good.cbz", pages=3, colour=77)
    scan(store, library.parent)
    now = details(client, good)
    assert now["values"]["title"] == "Mine" and now["cover_page"] is None


# --- cover ---

def colour(client, key, **params):
    answer = client.get(f"/api/comics/{key}/cover", params=params)
    assert answer.status_code == 200
    return tuple(round(c / 50) * 50 for c in Image.open(io.BytesIO(answer.content)).getpixel((5, 5)))


def test_a_page_as_the_cover(client, store, library, good):
    make_comic(library / "A/Good (1)/good.cbz", pages=3, colour=250)
    Image.new("RGB", (400, 600), (0, 200, 0)).save(library / "A/Good (1)/cover.jpg")
    scan(store, library.parent)
    before, version = client.get(f"/api/comics/{good}").json()["cover_version"], details(client, good)["version"]
    assert colour(client, good) == (0, 200, 0) and details(client, good)["pages"] == 3
    put(client, good, cover_page=2, version=version)
    assert colour(client, good) == (250, 0, 0) and colour(client, good, found=True) == (0, 200, 0)
    assert client.get(f"/api/comics/{good}").json()["cover_version"] != before
    scan(store, library.parent)
    assert details(client, good)["cover_page"] == 2
    put(client, good, 422, cover_page=3, version=version)
    put(client, good, 422, cover_page=-1, version=version)
    put(client, good, 409, cover_page=1, version="another")
    assert details(client, good)["cover_page"] == 2
    put(client, good, cover_page=None)
    assert colour(client, good) == (0, 200, 0)


def test_a_chosen_page_that_cannot_be_read(client, store, library, good):
    make_comic(library / "A/Good (1)/good.cbz", pages=3, colour=250, bad=1)
    scan(store, library.parent)
    put(client, good, cover_page=1, version=details(client, good)["version"])
    assert colour(client, good) == (250, 0, 0)


# --- several ---

@pytest.fixture
def three(client, store, library, good):
    for n in (1, 2, 3):
        make_comic(library / f"S/Saga Vol. {n} (9)/{n}.cbz", colour=20 + n)
    scan(store, library.parent)
    return [rows(store)[f"Saga Vol. {n}"]["id"] for n in (1, 2, 3)]


def test_several_at_once_change_only_what_was_asked(client, good, three):
    before = [details(client, key)["values"] for key in (good, *three)]
    several(client, [good, *three], genres={"how": "add", "names": ["Space", "manga"]}, year=2020)
    for key, old in zip((good, *three), before):
        genres = ["Manga", "Space"] if key == good else ["Space", "manga"]
        assert details(client, key)["values"] == {**old, "genres": genres, "year": 2020}
    several(client, [good, *three], genres={"how": "remove", "names": ["MANGA"]}, publisher="All")
    assert [details(client, key)["values"]["genres"] for key in (good, *three)] == [["Space"]] * 4
    several(client, three, authors={"how": "replace", "names": ["One"]})
    assert [details(client, key)["values"]["authors"] for key in (good, *three)] == [["Ann"], ["One"], ["One"], ["One"]]


def test_rename_and_number_a_series(client, store, library, three):
    several(client, [three[2], three[0], three[1]], series="New name", number_from=5)
    scan(store, library.parent)
    shown = {c["id"]: c for c in client.get("/api/comics").json()}
    assert [(shown[k]["series"], shown[k]["series_index"], shown[k]["position"]) for k in three] == [
        ("New name", 6, 1), ("New name", 7, 2), ("New name", 5, 0)]


def test_one_unknown_comic_among_several_saves_nothing(client, good, three):
    before = details(client, three[0])
    several(client, [three[0], "unknown"], 404, publisher="X")
    several(client, [three[0]], 422, year=5)
    several(client, [], 422, publisher="X")
    assert details(client, three[0]) == before


# --- rights ---

def test_an_editor_changes_only_what_they_see(client, store, good, three, kid):  # noqa: F811
    give(client, kid, three[0])
    assert not kid.get("/api/me").json()["edit"]
    put(kid, three[0], 403, title="X")
    client.put(f"/api/users/{kid.id}", json={"edit": True})
    assert kid.get("/api/me").json()["edit"] and client.get("/api/me").json()["edit"]
    put(kid, three[0], title="X")
    assert client.get(f"/api/comics/{three[0]}").json()["title"] == "X"       # for everyone
    unknown = several(kid, [three[0], "unknown"], 404, series="Y")
    assert several(kid, [three[0], three[1]], 404, series="Y").text == unknown.text
    assert put(kid, three[1], 404, title="X").text == put(kid, "unknown", 404, title="X").text
    assert kid.get(f"/api/comics/{three[1]}/details").status_code == 404
    several(kid, [three[0]], series="Y")
    assert [details(client, k)["values"]["series"] for k in three] == ["Y", "Saga", "Saga"]
    client.put(f"/api/users/{kid.id}", json={"edit": False})
    several(kid, [three[0]], 403, series="Z")


def test_details_of_a_comic_without_its_file(client, store, library, good):
    os.remove(library / "A/Good (1)/good.cbz")
    assert details(client, good)["pages"] == 2 or details(client, good)["pages"] == 0
    scan(store, library.parent)
    assert store.comic(good)["missing"]
    several(client, [good], publisher="Still")
    assert store.comic(good)["publisher"] == "Still"


def test_the_last_number_must_fit_too(client, three):
    several(client, three, 422, number_from=99_999)
    several(client, three, number_from=99_998)


def test_doubles_leave_the_order_alone(client, good):
    put(client, good, genres=["A", "B", "a", "C", "b"])
    assert details(client, good)["values"]["genres"] == ["A", "B", "C"]


def test_comics_without_a_series_get_no_number(client, store, good, three):
    several(client, [three[0], good], series="")
    before = details(client, good)["values"]["series_index"]
    several(client, [three[1], good, three[2]], number_from=5)
    assert [details(client, k)["values"]["series_index"] for k in (three[1], good, three[2])] == [5, before, 7]
    several(client, [good, three[0]], number_from=5, series="New")
    assert [details(client, k)["values"]["series_index"] for k in (good, three[0])] == [5, 6]
    several(client, [good], number_from=9, series="")
    assert details(client, good)["values"]["series_index"] == 5


def test_each_comic_knows_its_own_spelling_of_the_series(client, three):
    several(client, three[:1], series="SAGA")
    shown = {c["id"]: c for c in client.get("/api/comics").json()}
    assert [(shown[k]["series"], shown[k]["series_spelled"]) for k in three] == [("Saga", "SAGA"), ("Saga", "Saga"), ("Saga", "Saga")]


def test_a_cover_page_chosen_while_the_file_is_replaced(client, store, library, good, monkeypatch):
    version, real = details(client, good)["version"], store.edit

    def replaced_first(*given, **more):
        make_comic(library / "A/Good (1)/good.cbz", pages=3, colour=77)
        scan(store, library.parent)
        return real(*given, **more)
    monkeypatch.setattr(store, "edit", replaced_first)
    put(client, good, 409, cover_page=1, title="X", version=version)
    now = details(client, good)
    assert now["cover_page"] is None and now["values"]["title"] == "First  one"


def test_rows_save_each_their_own(client, good, three):
    answer = client.put("/api/details/rows", json={"rows": [{"id": good, "title": "One", "year": 1990}, {"id": three[0], "genres": ["X"]}]})
    assert answer.status_code == 204, answer.text
    assert details(client, good)["values"]["year"] == 1990 and details(client, good)["values"]["title"] == "One"
    assert details(client, three[0])["values"]["genres"] == ["X"]


def test_one_bad_cell_saves_nothing(client, good, three):
    answer = client.put("/api/details/rows", json={"rows": [{"id": good, "title": "New"}, {"id": three[0], "year": 99999}]})
    assert answer.status_code == 422
    assert answer.json()["row"] == 1 and answer.json()["field"] == "year" and "9999" in answer.json()["detail"]
    assert details(client, good)["values"]["title"] != "New"


def test_rows_of_a_comic_not_seen_save_nothing(client, good):
    answer = client.put("/api/details/rows", json={"rows": [{"id": good, "title": "New"}, {"id": "nothing", "title": "X"}]})
    assert answer.status_code == 404 and details(client, good)["values"]["title"] != "New"
