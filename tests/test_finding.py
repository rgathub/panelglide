"""Characters, teams, story arcs, language and the other details to find comics by, and saved filters."""
import io
import json
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from helpers import NEW, made, make_comic, person, rows, sign_in, with_info

from panelglide.accounts import ADMIN
from panelglide.codes import isbn, language
from panelglide.scan import comicinfo, scan
from panelglide.shelves import entries
from panelglide.store import Store

ME = {"id": ADMIN}
INFO = """<ComicInfo><Title>Night</Title><Series>Watch</Series><Number>5</Number><Count>12</Count><Year>2011</Year><Month>3</Month><Day>9</Day>
<Characters>Moon Knight, Echo,Moon Knight</Characters><Teams>The Watch</Teams><StoryArc>Long Night, Dawn</StoryArc><StoryArcNumber>3,1</StoryArcNumber>
<LanguageISO>en-US</LanguageISO><Web>javascript:alert(1) https://example.com/night https://example.com/b</Web><GTIN>978-0-306-40615-7</GTIN></ComicInfo>"""
OWN = {"#read": {"name": "Read", "datatype": "bool", "#value#": True}, "#shelf": {"name": "Shelf", "datatype": "text", "#value#": ["Up", "Left"]},
       "#kind": {"name": "Kind", "datatype": "enumeration", "#value#": "Hardcover"}, "#size": {"name": "Size", "datatype": "float", "#value#": 2.0},
       "#none": {"name": "None", "datatype": "bool", "#value#": None}, "#long": {"name": "Long", "datatype": "comments", "#value#": "<p>x</p>"}}


@pytest.fixture
def client(store, folders):
    return made(store, folders)


def opf(more="", date="2006-11-28T08:00:00+00:00", own=OWN):
    from xml.sax.saxutils import quoteattr
    metas = "".join(f'<meta name="calibre:user_metadata:{k}" content={quoteattr(json.dumps(v))}/>' for k, v in own.items())
    return f"""<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
<dc:title>Good, Vol. 1</dc:title><dc:creator opf:file-as="Le Guin, Ursula K. &amp; One, Ann" opf:role="aut">Ursula K. Le Guin</dc:creator>
<dc:creator opf:file-as="Le Guin, Ursula K. &amp; One, Ann" opf:role="aut">Ann One</dc:creator>
<dc:identifier opf:scheme="calibre" id="calibre_id">12</dc:identifier><dc:identifier opf:scheme="uuid" id="uuid_id">a-b</dc:identifier>
<dc:identifier opf:scheme="ISBN">0-306-40615-2</dc:identifier><dc:identifier opf:scheme="GOODREADS">4395</dc:identifier>
<dc:language>eng</dc:language><dc:date>{date}</dc:date>{more}{metas}</metadata></package>"""


def beside(library, text):
    (library / "A/Good (1)/metadata.opf").write_text(text, "utf-8")


def listed(store, title, user=ME):
    return next(e for e in entries(store.library(user)) if e["title"] == title)


@pytest.mark.parametrize("text, wanted", [("eng", "en"), ("en-US", "en"), ("EN", "en"), ("ger", "de"), ("deu", "de"), ("jpn", "ja"), ("fil", "fil"),
                                          ("und", ""), ("zxx", ""), ("English", ""), ("", ""), (None, "")])
def test_languages_have_one_code(text, wanted):
    assert language(text) == wanted


@pytest.mark.parametrize("text, wanted", [("978-0-306-40615-7", "9780306406157"), ("urn:isbn:0306406152", "0306406152"), ("0-8044-2957-X", "080442957X"),
                                          ("9780306406158", ""), ("12", ""), ("", ""), (None, ""), ("٩٧٨٠٣٠٦٤٠٦١٥٧", "")])
def test_only_a_real_isbn_is_one(text, wanted):
    assert isbn(text) == wanted


def test_comicinfo_has_more_to_find_it_by():
    found = comicinfo(INFO.encode())
    assert (found["characters"], found["teams"], found["arcs"]) == (["Moon Knight", "Echo"], ["The Watch"], ["Long Night", "Dawn"])
    assert (found["language"], found["isbn"], found["published"]) == ("en", "9780306406157", "2011-03-09")
    assert (found["count"], found["web"], found["arc_numbers"]) == (12, "https://example.com/night", {"Long Night": "3", "Dawn": "1"})


@pytest.mark.parametrize("day, wanted", [("<Month>3</Month>", "2011-03"), ("<Month>2</Month><Day>30</Day>", "2011-02"), ("<Month>13</Month>", None), ("<Day>3</Day>", None)])
def test_dates_of_comicinfo(day, wanted):
    assert comicinfo(f"<ComicInfo><Year>2011</Year>{day}</ComicInfo>".encode()).get("published") == wanted


def test_a_scan_keeps_them_all(client, store, library):
    with_info(library / "night.cbz", INFO)
    beside(library, opf())
    scan(store, library.parent)
    night, good = listed(store, "Night"), listed(store, "Good, Vol. 1")
    assert (night["characters"], night["teams"], night["arcs"], night["language"]) == (["Moon Knight", "Echo"], ["The Watch"], ["Long Night", "Dawn"], "en")
    assert night["published"] == "2011-03-09" and good["published"] == "2006-11-28"
    assert good["language"] == "en" and good["own"] == {"Read": True, "Shelf": ["Up", "Left"], "Kind": "Hardcover", "Size": 2}
    assert good["sorts"] == {"Ursula K. Le Guin": "Le Guin, Ursula K."}      # the other is as anyone would guess
    assert not {"characters", "teams", "arcs", "own", "sorts", "published", "language"} & listed(store, "Other Vol. 3").keys()       # a long list stays small
    sign_in(client)
    page = client.get(f"/api/comics/{night['id']}").json()
    assert (page["count"], page["web"], page["arc_numbers"], page["isbn"]) == (12, "https://example.com/night", {"Long Night": "3", "Dawn": "1"}, "9780306406157")
    page = client.get(f"/api/comics/{good['id']}").json()
    assert page["ids"] == {"goodreads": "4395"} and page["isbn"] == "0306406152"


def test_own_columns_of_the_newer_format(store, library):
    beside(library, opf(f'<meta property="calibre:user_metadata">{json.dumps({"#read": OWN["#read"]})}</meta>', own={}))
    scan(store, library.parent)
    assert listed(store, "Good, Vol. 1")["own"] == {"Read": True}


def test_odd_columns_do_not_stop_a_scan(store, library):
    beside(library, opf('<meta name="calibre:user_metadata:#a" content="not json"/><meta name="calibre:user_metadata:#b" content="[1]"/>'
                        '<meta name="calibre:user_metadata:#c" content="{&quot;name&quot;: 5, &quot;datatype&quot;: &quot;float&quot;, &quot;#value#&quot;: NaN}"/>', own={}))
    scan(store, library.parent)
    assert "own" not in listed(store, "Good, Vol. 1")


def test_a_date_of_another_year_or_without_a_day_is_not_shown(client, store, library):
    beside(library, opf(date="2006-01-01T00:00:00+00:00"))      # what is written for a year
    scan(store, library.parent)
    assert "published" not in listed(store, "Good, Vol. 1")
    beside(library, opf())
    scan(store, library.parent)
    sign_in(client)
    good = listed(store, "Good, Vol. 1")
    client.put(f"/api/comics/{good['id']}/details", json={"year": 2010})
    assert "published" not in listed(store, "Good, Vol. 1")


def test_corrections_of_the_new_details_stay_and_can_be_undone(client, store, library):
    with_info(library / "night.cbz", INFO)
    scan(store, library.parent)
    sign_in(client)
    at = f"/api/comics/{listed(store, 'Night')['id']}/details"
    new = {"characters": ["Echo", "Ronin"], "teams": [], "arcs": ["Dusk"], "language": "de", "isbn": "0-306-40615-2"}
    assert client.put(at, json=new).status_code == 204
    scan(store, library.parent)
    told = client.get(at).json()
    assert {k: told["values"][k] for k in new} == {**new, "isbn": "0306406152"}
    assert told["found"]["characters"] == ["Moon Knight", "Echo"] and told["found"]["language"] == "en"
    assert client.put(at, json={"back": list(new)}).status_code == 204
    assert client.get(at).json()["found"] == {} and listed(store, "Night")["teams"] == ["The Watch"]
    assert client.put(at, json={"isbn": "123"}).status_code == 422 and client.put(at, json={"language": "English"}).status_code == 422
    assert client.put(at, json={"language": "", "isbn": ""}).status_code == 204


def test_several_at_once(client, store, library):
    with_info(library / "night.cbz", INFO)
    scan(store, library.parent)
    sign_in(client)
    ids = [r["id"] for r in rows(store).values()]
    body = {"comics": ids, "language": "fr", "characters": {"how": "add", "names": ["Ronin"]}, "teams": {"how": "replace", "names": ["All"]}, "arcs": {"how": "remove", "names": ["dawn"]}}
    assert client.put("/api/details", json=body).status_code == 204
    assert all(e["language"] == "fr" and e["teams"] == ["All"] for e in entries(store.library(ME)))
    assert listed(store, "Night")["characters"] == ["Moon Knight", "Echo", "Ronin"] and listed(store, "Night")["arcs"] == ["Long Night"]


def test_what_only_the_opf_said_stays_without_it(store, library):
    beside(library, opf())
    scan(store, library.parent)
    (library / "A/Good (1)/metadata.opf").unlink()
    scan(store, library.parent)
    kept = next(e for e in entries(store.library(ME)) if e.get("own"))
    assert kept["own"]["Read"] is True
    make_comic(library / "A/Good (1)/good.cbz", pages=5)        # another file is not what that was about
    scan(store, library.parent)
    assert not any(e.get("own") for e in entries(store.library(ME)))


def test_an_epub_says_its_isbn_and_language(store, library):
    from epubs import book
    path = library / "novel.epub"
    book(path)
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    name = next(n for n in parts if n.endswith(".opf"))
    parts[name] = parts[name].replace(b"</metadata>", b'<dc:identifier xmlns:dc="http://purl.org/dc/elements/1.1/">urn:isbn:9780306406157</dc:identifier></metadata>')
    with zipfile.ZipFile(path, "w") as z:
        for n, data in parts.items():
            z.writestr(n, data)
    scan(store, library.parent)
    with store.db() as db:
        assert db.execute("SELECT isbn FROM comics WHERE kind='book'").fetchone()[0] == "9780306406157"


# --- own columns ---

def test_own_columns_are_the_admins_until_opened(client, store, library):
    beside(library, opf())
    scan(store, library.parent)
    kid = store.save_user(None, name="Kid", tag_access="all")
    kid = dict(store.user(kid))
    assert "own" not in listed(store, "Good, Vol. 1", kid)
    sign_in(client)
    told = next(one for one in client.get("/api/libraries").json()["libraries"] if one["id"] == "main")["columns"]
    assert told == [{"name": "Kind", "comics": 1, "yes": None, "seen": "admins"}, {"name": "Read", "comics": 1, "yes": 1, "seen": "admins"},
                    {"name": "Shelf", "comics": 1, "yes": None, "seen": "admins"}, {"name": "Size", "comics": 1, "yes": None, "seen": "admins"}]
    assert client.put("/api/libraries/main/columns", json={"name": "Kind", "seen": "everyone"}).status_code == 204
    assert listed(store, "Good, Vol. 1", kid)["own"] == {"Kind": "Hardcover"}
    assert client.put("/api/libraries/main/columns", json={"name": "Kind", "seen": "admins"}).status_code == 204
    assert "own" not in listed(store, "Good, Vol. 1", kid)
    assert client.put("/api/libraries/main/columns", json={"name": "Nothing", "seen": "everyone"}).status_code == 404


def test_an_ignored_column_is_no_filter_for_anyone(client, store, library):
    beside(library, opf())
    scan(store, library.parent)
    kid = dict(store.user(store.save_user(None, name="Kid", tag_access="all")))
    sign_in(client)

    def choose(seen):
        assert client.put("/api/libraries/main/columns", json={"name": "Kind", "seen": seen}).status_code == 204

    def told():
        columns = next(one for one in client.get("/api/libraries").json()["libraries"] if one["id"] == "main")["columns"]
        return {c["name"]: c["seen"] for c in columns}
    choose("everyone")
    choose("nobody")
    assert "own" not in listed(store, "Good, Vol. 1", kid)
    assert listed(store, "Good, Vol. 1")["own"].keys() == {"Read", "Shelf", "Size"}
    assert told() == {"Kind": "nobody", "Read": "admins", "Shelf": "admins", "Size": "admins"}      # it can be brought back
    beside(library, opf(date="2007-01-01T00:00:00+00:00"))
    scan(store, library.parent)
    assert listed(store, "Good, Vol. 1")["year"] == 2007 and "Kind" not in listed(store, "Good, Vol. 1")["own"]       # a scan does not bring it back
    choose("admins")
    assert listed(store, "Good, Vol. 1")["own"]["Kind"] == "Hardcover" and "own" not in listed(store, "Good, Vol. 1", kid)
    assert client.put("/api/libraries/main/columns", json={"name": "Kind", "seen": "some"}).status_code == 422


def test_choices_at_once_leave_one(store, library):
    """Else other users could see a column that Settings says nobody sees."""
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: store.show_column("main", f"C{i % 3}", ("everyone", "nobody", "admins")[i % 7 % 3]), range(150)))
    assert not set(store.get("columns:main")) & set(store.get("ignored:main"))
    for name in ("C0", "C1", "C2"):
        store.show_column("main", name, "everyone")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: store.show_column("main", f"C{i}", "nobody"), range(3)))
    assert store.get("columns:main") == [] and sorted(store.get("ignored:main")) == ["C0", "C1", "C2"]      # none got lost


def test_details_taken_along_have_ignored_columns(client, store, library, monkeypatch):
    beside(library, opf())
    scan(store, library.parent)
    sign_in(client)
    key = listed(store, "Good, Vol. 1")["id"]
    client.put("/api/libraries/main/columns", json={"name": "Kind", "seen": "nobody"})
    (library / "A/Good (1)/metadata.opf").unlink()        # so that they can only come from the database
    exported = zipfile.ZipFile(io.BytesIO(client.post("/api/details/export", json={"comics": [key]}).content))
    assert any(b"Hardcover" in exported.read(name) for name in exported.namelist() if name.endswith(".opf"))
    monkeypatch.setattr("panelglide.carry._inside", lambda *a: None)       # as for a CBR
    copy = zipfile.ZipFile(io.BytesIO(client.get(f"/api/comics/{key}/file?details=true").content))
    assert b"Hardcover" in copy.read("metadata.opf")
    assert b"Hardcover" not in person(client).get(f"/api/comics/{key}/file?details=true").content       # it was never open to others


def test_read_in_calibre_becomes_finished_once(client, store, library):
    beside(library, opf())
    scan(store, library.parent)
    sign_in(client)
    key = listed(store, "Good, Vol. 1")["id"]
    assert not listed(store, "Good, Vol. 1")["finished"]        # no scan does it
    assert client.post("/api/libraries/main/read", json={"name": "Read"}).json() == {"marked": 1}
    assert listed(store, "Good, Vol. 1")["finished"] and not listed(store, "Other Vol. 3")["finished"]
    assert client.get("/api/stats").json()["finished"] == {"all": 0, "year": 0}      # nobody knows when it was read
    client.put(f"/api/comics/{key}/finished", json={"finished": False})
    assert client.post("/api/libraries/main/read", json={"name": "Read"}).json() == {"marked": 0}      # it was marked as unread since
    assert client.post("/api/libraries/main/read", json={"name": "Kind"}).status_code == 404


def test_read_in_calibre_is_for_the_admin_who_asks(client, store, library):
    beside(library, opf())
    scan(store, library.parent)
    ann = store.save_user(None, name="Ann", password=NEW, admin=True)
    sign_in(client, NEW, "Ann")
    assert client.post("/api/libraries/main/read", json={"name": "Read"}).json() == {"marked": 1}
    assert listed(store, "Good, Vol. 1", dict(store.user(ann)))["finished"] and not listed(store, "Good, Vol. 1")["finished"]


def test_a_place_is_not_lost_to_the_read_column(client, store, library):
    beside(library, opf())
    scan(store, library.parent)
    store.save_place(ADMIN, listed(store, "Good, Vol. 1")["id"], 1, 0)
    sign_in(client)
    assert client.post("/api/libraries/main/read", json={"name": "Read"}).json() == {"marked": 0}
    assert listed(store, "Good, Vol. 1")["place"]["page"] == 1


# --- saved filters ---

VIEW = {"filters": [{"kind": "genre", "value": "Horror"}], "sort": "title", "descending": False, "grouped": True}


def test_saved_filters(client, store, library):
    scan(store, library.parent)
    sign_in(client)
    new = {"name": "Scary", "library": "main", "home": True, "view": VIEW}
    key = client.post("/api/filters", json=new).json()["id"]
    assert client.get("/api/filters").json() == [{"id": key, **new}]
    assert client.post("/api/filters", json={**new, "name": "scary"}).status_code == 409
    assert client.put(f"/api/filters/{key}", json={"name": "Scarier", "home": False}).status_code == 204
    assert client.put(f"/api/filters/{key}", json={"view": {**VIEW, "descending": True}}).status_code == 204
    assert client.get("/api/filters").json() == [{"id": key, **new, "name": "Scarier", "home": False, "view": {**VIEW, "descending": True}}]
    assert client.put("/api/filters/nothing", json={"home": True}).status_code == 404
    assert client.delete(f"/api/filters/{key}").status_code == 204 and client.get("/api/filters").json() == []


def test_saved_filters_are_ones_own_and_not_endless(client, store, library):
    scan(store, library.parent)
    kid = store.save_user(None, name="Kid", tag_access="all")
    theirs = store.save_filter(kid, name="Mine", library="main", home=True, view=VIEW)
    sign_in(client)
    assert client.get("/api/filters").json() == []
    assert client.put(f"/api/filters/{theirs}", json={"home": False}).status_code == 404
    assert client.delete(f"/api/filters/{theirs}").status_code == 404
    new = {"library": "main", "home": False, "view": VIEW}
    for i in range(50):
        assert client.post("/api/filters", json={**new, "name": f"F{i}"}).status_code == 200
    assert client.post("/api/filters", json={**new, "name": "One more"}).status_code == 409
    assert client.post("/api/filters", json={**new, "name": "x", "library": "nowhere"}).status_code == 404
    assert client.post("/api/filters", json={**new, "name": "x", "view": {**VIEW, "filters": [{"kind": "x" * 9000, "value": ""}]}}).status_code == 422
    store.delete_user(kid)
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM saved_filters WHERE user_id=?", (kid,)).fetchone()[0] == 0


# --- the upgrade ---

def test_upgrade_from_26_reads_the_files_again(store, library):
    with_info(library / "night.cbz", INFO)
    beside(library, opf())
    scan(store, library.parent)
    store.save_place(ADMIN, listed(store, "Night")["id"], 1, 0)
    with sqlite3.connect(store.data / "panelglide.db") as db:
        db.execute("UPDATE comic_info SET found='{}'")       # as if the version before had read it
        for change in OLDER:
            db.execute(change)
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("PRAGMA user_version=26")
    db.close()
    now = Store(store.data)
    assert (store.data / "panelglide-before-v46.db").is_file() and listed(now, "Night")["place"]["page"] == 1
    scan(now, library.parent)
    assert listed(now, "Night")["characters"] == ["Moon Knight", "Echo"] and listed(now, "Good, Vol. 1")["own"]["Read"] is True


OLDER = tuple(f"ALTER TABLE comics DROP COLUMN {name}" for name in ("finder", "language", "isbn", "published", "sorts", "own", "more")) + ("ALTER TABLE collections DROP COLUMN library", "ALTER TABLE users DROP COLUMN share", "ALTER TABLE users DROP COLUMN watch", "ALTER TABLE users DROP COLUMN admin", "ALTER TABLE keys DROP COLUMN admin", "ALTER TABLE collections DROP COLUMN shared") + tuple(
    f"DROP TABLE {name}" for name in ("comic_characters", "comic_teams", "comic_arcs", "saved_filters"))


# --- what a review found ---

@pytest.mark.parametrize("day", ["99999999999999999999", "0", "31x"])
def test_an_impossible_day_does_not_stop_a_scan(store, library, day):
    with_info(library / "night.cbz", f"<ComicInfo><Title>Night</Title><Year>2000</Year><Month>1</Month><Day>{day}</Day></ComicInfo>")
    scan(store, library.parent)
    assert listed(store, "Night")["published"] == "2000-01"


def test_odd_values_of_own_columns_do_not_stop_a_scan(store, library):
    beside(library, opf(own={"#big": {"name": "Big", "datatype": "int", "#value#": 10 ** 400}, "#odd": {"name": "Odd \ud800", "datatype": "text", "#value#": "a\ud800b"},
                             "#read": OWN["#read"]}))
    scan(store, library.parent)
    assert listed(store, "Good, Vol. 1")["own"] == {"Odd ?": "a?b", "Read": True}


def test_a_name_sorts_as_said_however_its_letters_are_stored(store, library):
    import unicodedata
    name = unicodedata.normalize("NFD", "José Ortiz Núñez")
    beside(library, opf().replace("</metadata>", f'<dc:creator opf:file-as="{unicodedata.normalize("NFD", "Ortiz Núñez, José")}">{name}</dc:creator></metadata>'))
    scan(store, library.parent)
    with store.db() as db:
        assert json.loads(db.execute("SELECT sorts FROM comics WHERE title='Good, Vol. 1'").fetchone()[0])["José Ortiz Núñez"] == "Ortiz Núñez, José"


def test_numbers_of_other_sites_stay_without_the_opf(client, store, library):
    with_info(next((library / "A/Good (1)").glob("*.cbz")), "<ComicInfo><Count>12</Count></ComicInfo>")
    beside(library, opf())
    scan(store, library.parent)
    sign_in(client)
    key = listed(store, "Good, Vol. 1")["id"]
    assert client.get(f"/api/comics/{key}").json()["ids"] == {"goodreads": "4395"}
    next(library.rglob("metadata.opf")).unlink()
    scan(store, library.parent)
    page = client.get(f"/api/comics/{key}").json()
    assert (page["ids"], page["count"]) == ({"goodreads": "4395"}, 12)


def test_a_marked_title_stays_known_as_finished_and_out_of_the_days(client, store, library):
    beside(library, opf())
    scan(store, library.parent)
    sign_in(client)
    key = listed(store, "Good, Vol. 1")["id"]
    client.post("/api/libraries/main/read", json={"name": "Read"})
    told = lambda: client.get(f"/api/comics/{key}/history").json()
    assert told() == {"started": None, "finishes": [], "marked": True, "days": []}
    assert client.get("/api/history").json()["days"] == []
    assert not listed(store, "Good, Vol. 1")["updated"]          # nobody knows when it was read
    store.save_place(ADMIN, key, 1, 0)                           # reading it again
    assert told()["marked"] and not listed(store, "Good, Vol. 1")["finished"]
    store.set_finished(ADMIN, key, True)
    assert client.get("/api/stats").json()["finished"] == {"all": 1, "year": 1}
    assert len(told()["finishes"]) == 1 and told()["marked"]
    assert client.get("/api/stats/year").json()["years"] == [date.today().year]
    store.set_finished(ADMIN, key, False)
    assert not told()["marked"]
