"""Matching a comic against Google Books, Comic Vine and Metron. No request leaves the computer: answers are canned."""
import base64
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from helpers import person, rows, sign_in

from panelglide.fetch import FetchError
from panelglide.match import CACHE_MOST, CACHE_SECONDS, MatchError, Providers
from panelglide.store import Store
from panelglide.web import Scanner, create_app

GOOGLE = {"items": [{"id": "g1", "volumeInfo": {
    "title": "The Long Night", "authors": ["Ann One"], "publisher": "Big House", "publishedDate": "2011-03-01",
    "description": "<p>It is <b>dark</b>.</p>", "categories": ["Comics & Graphic Novels"],
    "imageLinks": {"thumbnail": "http://books.google.com/books/content?id=g1"}}}]}
VINE_SEARCH = {"status_code": 1, "results": [{"id": 77, "name": "Dark", "issue_number": "4", "volume": {"name": "Night Watch"},
                                              "cover_date": "2011-03-01", "image": {"medium_url": "https://comicvine.gamespot.com/a.jpg"}}]}
VINE_ISSUE = {"status_code": 1, "results": {
    "id": 77, "name": "Dark", "issue_number": "4", "volume": {"name": "Night Watch"}, "cover_date": "2011-03-01",
    "description": "<p>Night.</p>", "image": {"medium_url": "https://comicvine.gamespot.com/a.jpg"},
    "person_credits": [{"name": "Ann One", "role": "writer, cover"}, {"name": "Bo Two", "role": "penciler"},
                       {"name": "Cy", "role": "production"}]}}
METRON_SEARCH = {"count": 1, "results": [{"id": 5, "series": {"name": "Night Watch"}, "number": "4", "issue": "Night Watch #4",
                                          "cover_date": "2011-03-01", "image": "https://static.metron.cloud/a.jpg"}]}
METRON_ISSUE = {"id": 5, "publisher": {"name": "Big House"}, "series": {"name": "Night Watch", "genres": [{"name": "Horror"}]},
                "number": "4", "title": "", "name": ["Dark"], "cover_date": "2011-03-01", "desc": "Night.",
                "image": "https://static.metron.cloud/a.jpg",
                "credits": [{"creator": "Ann One", "role": [{"name": "Writer"}, {"name": "Cover"}]},
                            {"creator": "Di Four", "role": [{"name": "Colorist"}]}]}


class Web:
    """Stands in for fetch.get, and notes every request."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, url, headers=None, **_):
        self.asked.append((url, headers or {}))
        for start, answer in self.answers.items():
            if url.startswith(start):
                if isinstance(answer, Exception):
                    raise answer
                return (answer if isinstance(answer, bytes) else json.dumps(answer).encode()), "application/json"
        raise FetchError("nothing canned for " + url)


def everything():
    return Web({"https://www.googleapis.com/books/v1/volumes": GOOGLE,
                "https://comicvine.gamespot.com/api/search/": VINE_SEARCH,
                "https://comicvine.gamespot.com/api/issue/4000-77/": VINE_ISSUE,
                "https://metron.cloud/api/issue/?": METRON_SEARCH, "https://metron.cloud/api/issue/5/": METRON_ISSUE})


def providers(web, **secrets):
    return Providers(get=web, wait=0, **{"google_key": "g-key", **secrets})


class Settings(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value):
        self[key] = value


def test_google_books_results():
    found = providers(everything()).search(Settings(match_google=True), "google", "The Long Night")
    assert found[0] == {"provider": "google", "id": "g1", "title": "The Long Night", "series": "", "series_index": None,
                        "year": 2011, "publisher": "Big House", "description": "It is dark.", "authors": ["Ann One"],
                        "roles": [], "genres": ["Comics & Graphic Novels"], "cover": "https://books.google.com/books/content?id=g1",
                        "full": True, "characters": [], "teams": [], "arcs": [], "language": "", "isbn": ""}


def test_what_each_provider_needs():
    listed = {p["id"]: p for p in providers(everything()).list(Settings())}
    assert listed["google"]["ready"] and not listed["google"]["on"]
    assert listed["comicvine"]["needs"] == ["PANELGLIDE_COMICVINE_KEY"]
    assert listed["metron"]["needs"] == ["PANELGLIDE_METRON_USER", "PANELGLIDE_METRON_PASSWORD"]
    ready = providers(everything(), comicvine_key="k", metron_user="u", metron_password="p").list(Settings())
    assert all(p["ready"] for p in ready)


def test_a_provider_that_is_off_or_not_ready_is_refused():
    with pytest.raises(MatchError, match="turned off"):
        providers(everything()).search(Settings(), "google", "x")
    with pytest.raises(MatchError, match="PANELGLIDE_COMICVINE_KEY"):
        providers(everything()).search(Settings(match_comicvine=True), "comicvine", "x")


def test_comicvine_sends_its_key_only_to_comicvine_and_credits_become_roles():
    web = everything()
    match = providers(web, comicvine_key="vine-secret")
    found = match.search(Settings(match_comicvine=True), "comicvine", "Night Watch 4")
    assert (found[0]["id"], found[0]["series"], found[0]["series_index"], found[0]["full"]) == ("77", "Night Watch", 4.0, False)
    one = match.one(Settings(match_comicvine=True), "comicvine", "77")
    assert one["roles"] == [["Ann One", "Writer"], ["Bo Two", "Penciller"], ["Ann One", "CoverArtist"]]
    assert one["authors"] == ["Ann One", "Bo Two"] and one["description"] == "Night."
    assert all(url.startswith("https://comicvine.gamespot.com/api/") for url, _ in web.asked)


def test_metron_signs_in_and_maps_credits():
    web = everything()
    match = providers(web, metron_user="me", metron_password="pw")
    found = match.search(Settings(match_metron=True), "metron", "Night Watch", series="Night Watch", number="4")
    assert found[0]["title"] == "Night Watch #4" and found[0]["id"] == "5"
    one = match.one(Settings(match_metron=True), "metron", "5")
    assert one["roles"] == [["Ann One", "Writer"], ["Di Four", "Colorist"], ["Ann One", "CoverArtist"]]
    assert (one["publisher"], one["genres"], one["year"], one["title"]) == ("Big House", ["Horror"], 2011, "Dark")
    assert all(h["Authorization"] == "Basic " + base64.b64encode(b"me:pw").decode() for _, h in web.asked)


@pytest.mark.parametrize("answer", [FetchError("timed out"), b"<html>no</html>", {"items": "odd"}, {"items": [{"volumeInfo": 5}]}])
def test_a_broken_answer_is_a_plain_message(answer):
    with pytest.raises(MatchError):
        providers(Web({"https://": answer})).search(Settings(match_google=True), "google", "x")


@pytest.fixture
def app(store, folders, library):
    def build(**secrets):
        scanner = Scanner(store, folders)
        scanner.start = scanner.run
        c = TestClient(create_app(store, folders, "secret", scanner=scanner, match=providers(everything(), **secrets)))
        scanner.run()
        sign_in(c)
        return c
    return build


def test_secrets_never_reach_the_browser(app):
    c = app(comicvine_key="vine-secret", metron_password="metron-secret")
    text = c.get("/api/match/providers").text
    assert "vine-secret" not in text and "metron-secret" not in text


def test_switches_are_for_the_admin_and_start_off(app):
    c = app()
    assert not next(p for p in c.get("/api/match/providers").json() if p["id"] == "google")["on"]
    assert c.put("/api/match/providers/metron", json={"on": True}).status_code == 409      # needs its account
    assert c.put("/api/match/providers/google", json={"on": True}).status_code == 204
    other = person(c, edit=True)
    assert other.put("/api/match/providers/google", json={"on": False}).status_code == 403
    assert next(p for p in other.get("/api/match/providers").json() if p["id"] == "google")["on"]


def test_matching_a_comic(app, store):
    c = app()
    c.put("/api/match/providers/google", json={"on": True})
    key = next(iter(rows(store).values()))["id"]
    answer = c.get(f"/api/comics/{key}/match", params={"provider": "google", "q": "The Long Night"})
    assert answer.status_code == 200 and answer.json()[0]["title"] == "The Long Night"
    assert c.get(f"/api/comics/{key}/match", params={"provider": "comicvine", "q": "x"}).status_code == 409
    assert c.get("/api/comics/nothing/match", params={"provider": "google", "q": "x"}).status_code == 404


def test_where_details_were_looked_up_is_remembered(app, store):
    c = app()
    key = next(iter(rows(store).values()))["id"]

    def save(**body):
        return c.put(f"/api/comics/{key}/details", json=body).status_code

    def matched():
        return c.get(f"/api/comics/{key}/details").json()["matched"]
    assert matched() is None and save(publisher="Typed") == 204 and matched() is None
    start = time.time()
    assert save(publisher="Big House", matched={"provider": "google", "id": "g1"}) == 204
    first = matched()
    assert first["name"] == "Google Books" and start <= first["at"] <= time.time() and store.matched(key)["id"] == "g1"
    assert save(year=2001) == 204 and matched() == first          # what is typed later does not change it
    assert save(year=2002, matched={"provider": "metron", "id": "7"}) == 204 and matched()["name"] == "Metron"      # the last one
    assert save(matched={"provider": "elsewhere", "id": "1"}) == 422 and save(matched={"provider": "google", "id": ""}) == 422
    assert save(back=["publisher"]) == 204 and matched()["name"] == "Metron"
    assert save(back=["year"]) == 204 and matched() is None       # nothing of it is left
    was = c.get(f"/api/comics/{key}/details").json()["values"]["publisher"]
    assert save(publisher="Big House", matched={"provider": "google", "id": "g1"}) == 204 and matched()
    assert save(publisher=was) == 204 and matched() is None       # typed as the file says it
    assert save(publisher="Typed") == 204 and save(publisher=was, matched={"provider": "google", "id": "g1"}) == 204 and matched() is None      # found, but as the file says it
    assert save(matched={"provider": "google", "id": "g1"}) == 204 and matched() is None        # nothing is from there
    store.set_own_cover(key, b"picture")
    assert save(matched={"provider": "google", "id": "g1"}) == 204 and save(publisher=was) == 204 and matched()     # the cover is left
    assert save(cover_page=None) == 204 and matched() is None
    assert c.put("/api/details/rows", json={"rows": [{"id": key, "year": 1999, "matched": {"provider": "google", "id": "g1"}}]}).status_code == 422
    assert person(c).get(f"/api/comics/{key}/details").status_code == 403


def test_a_database_from_before_matches_were_remembered(tmp_path):
    with Store(tmp_path).db() as db:
        db.execute("DROP TABLE matched")
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=41")
    assert Store(tmp_path).matched("x") is None


def test_google_needs_a_key():
    """Google allows no searches a day without one."""
    none = Providers(get=everything(), wait=0)
    google = next(p for p in none.list(Settings(match_google=True)) if p["id"] == "google")
    assert not google["ready"] and google["needs"] == ["PANELGLIDE_GOOGLE_KEY"]
    with pytest.raises(MatchError, match="needs PANELGLIDE_GOOGLE_KEY"):
        none.search(Settings(match_google=True), "google", "x")


@pytest.mark.parametrize("status, says", [(429, "Google Books allows no more searches for now"), (420, "Google Books allows no more searches for now"), (400, "Google Books did not accept the key"),
                                          (403, "Google Books did not accept the key"), (500, "answered 500")])
def test_a_refusal_says_what_to_do(status, says):
    web = Web({"https://": FetchError(f"www.googleapis.com answered {status}", status)})
    with pytest.raises(MatchError, match=says):
        providers(web).search(Settings(match_google=True), "google", "x")


def test_the_cache_does_not_keep_growing():
    web = everything()
    p, on = providers(web), Settings(match_google=True)
    for n in range(CACHE_MOST + 30):
        p.search(on, "google", f"comic {n}")
    assert len(p._cache) <= CACHE_MOST
    asked = len(web.asked)
    p.search(on, "google", f"comic {CACHE_MOST + 29}")       # the newest is still there
    assert len(web.asked) == asked


def test_old_answers_are_dropped(monkeypatch):
    p, on = providers(everything()), Settings(match_google=True)
    p.search(on, "google", "one")
    later = time.monotonic() + CACHE_SECONDS + 1
    monkeypatch.setattr("panelglide.match.time.monotonic", lambda: later)
    p.search(on, "google", "two")
    assert len(p._cache) == 1


def test_metrons_pause_holds_up_nobody_else():
    p = Providers(get=everything(), wait=3, google_key="g", metron_user="u", metron_password="p")
    on = Settings(match_google=True, match_metron=True)
    p.search(on, "metron", "Night Watch")
    second = threading.Thread(target=p.search, args=(on, "metron", "Another"))
    second.start()       # waits for its turn
    time.sleep(.3)
    start = time.monotonic()
    p.search(on, "google", "The Long Night")
    assert time.monotonic() - start < 1 and second.is_alive()
    second.join()


def test_a_long_error_of_comic_vine_is_cut():
    web = Web({"https://comicvine.gamespot.com/": {"status_code": 100, "error": "Very\n bad " * 5000}})
    with pytest.raises(MatchError) as e:
        providers(web, comicvine_key="v").search(Settings(match_comicvine=True), "comicvine", "x")
    assert str(e.value).startswith("Comic Vine said: Very bad Very bad") and len(str(e.value)) < 250


def vine_issue(key, name, series, number):
    return {"id": key, "name": name, "issue_number": number, "volume": {"name": series}, "cover_date": "1986-01-01", "image": None}


SAGA = {"https://comicvine.gamespot.com/api/search/?api_key=v&format=json&resources=issue": {"status_code": 1, "results": [
            vine_issue(9, None, "Saga", "9"), vine_issue(8, None, "Saga", "8")]},
        "https://comicvine.gamespot.com/api/search/?api_key=v&format=json&resources=volume": {"status_code": 1, "results": [
            {"id": 50, "name": "Saga"}, {"id": 51, "name": "Saga of the Sea"}, {"id": 52, "name": "SAGA"}]},
        "https://comicvine.gamespot.com/api/issues/": {"status_code": 1, "results": [vine_issue(3, "Beach Party", "Saga", "3")]}}


def vine(web, *asked):
    return [r["id"] for r in providers(web, comicvine_key="v").search(Settings(match_comicvine=True), "comicvine", *asked)]


@pytest.mark.parametrize("asked", [("Saga 3", "Saga", "3"), ("Saga, Vol. 3",), ("Saga #3", "Sagga", "3"), ("Beach", "Saga", "3")])
def test_comicvine_finds_an_issue_by_its_series_and_number(asked):
    """Its search goes by the issue's own name, and leaves out many whose name is not that of the series."""
    web = Web(SAGA)
    assert vine(web, *asked) == ["3", "9", "8"]
    assert "filter=volume%3A50%7C52%2Cissue_number%3A3&" in web.asked[-1][0]


def test_comicvine_is_not_asked_more_when_the_issue_was_found():
    web = Web(SAGA)
    assert vine(web, "Saga 8", "Saga", "8") == ["8", "9"]       # the right one comes first
    assert len(web.asked) == 1


@pytest.mark.parametrize("asked", [("Saga",), ("The Long Night", "", ""), ("Saga", "Saga", "x,volume:1")])
def test_comicvine_without_a_number_searches_once(asked):
    web = Web(SAGA)
    assert vine(web, *asked) == ["9", "8"] and len(web.asked) == 1


@pytest.mark.parametrize("broken", ["resources=volume", "/issues/"])
def test_what_comicvine_found_stays_when_the_closer_look_fails(broken):
    web = Web({k: FetchError("answered 500", 500) if broken in k else v for k, v in SAGA.items()})
    assert vine(web, "Saga 3", "Saga", "3") == ["9", "8"]


LIMIT = {"status_code": 107, "error": "Rate limit exceeded", "results": []}


def test_comicvines_own_limit_says_what_to_do_and_is_not_remembered():
    web = Web({"https://": LIMIT})
    match, on = providers(web, comicvine_key="v"), Settings(match_comicvine=True)
    with pytest.raises(MatchError, match="Comic Vine allows no more searches for now"):
        match.search(on, "comicvine", "Saga")
    web.answers = SAGA
    assert match.search(on, "comicvine", "Saga")


@pytest.mark.parametrize("limit", [LIMIT, FetchError("answered 420", 420)])
def test_a_limit_met_in_the_closer_look_is_said_when_there_is_nothing_else(limit):
    first, volumes, _ = SAGA
    with pytest.raises(MatchError, match="Comic Vine allows no more searches for now"):
        vine(Web({first: {"status_code": 1, "results": []}, volumes: limit}), "Saga 3", "Saga", "3")
    assert vine(Web({first: SAGA[first], volumes: limit}), "Saga 3", "Saga", "3") == ["9", "8"]


@pytest.mark.parametrize("asked, sent", [(("Night Watch #4",), "series_name=Night+Watch&number=4"), (("Night Watch",), "series_name=Night+Watch"),
                                         (("Watch 2049", "Night Watch", "1"), "series_name=Night+Watch&number=1")])
def test_metron_is_asked_for_a_series_and_a_number(asked, sent):
    web = everything()
    providers(web, metron_user="u", metron_password="p").search(Settings(match_metron=True), "metron", *asked)
    assert web.asked[0][0].endswith("/issue/?" + sent)


def test_characters_teams_arcs_language_and_isbn(store):
    web = everything()
    vine = {**VINE_ISSUE["results"], "character_credits": [{"name": "Echo"}, {"name": "Echo"}, {"name": None}], "team_credits": [{"name": "The Watch"}], "story_arc_credits": [{"name": "Dawn"}]}
    metron = {**METRON_ISSUE, "characters": [{"name": "Echo"}], "teams": [{"name": "The Watch"}], "arcs": [{"name": "Dawn"}]}
    web.answers["https://comicvine.gamespot.com/api/issue/4000-77/"] = {"status_code": 1, "results": vine}
    web.answers["https://metron.cloud/api/issue/5/"] = metron
    found = providers(web, google_key="k", comicvine_key="k", metron_user="u", metron_password="p")
    for name in ("google", "comicvine", "metron"):
        store.set(f"match_{name}", True)
    for one in (found.one(store, "comicvine", "77"), found.one(store, "metron", "5")):
        assert (one["characters"], one["teams"], one["arcs"]) == (["Echo"], ["The Watch"], ["Dawn"])
    book = {**GOOGLE["items"][0]["volumeInfo"], "language": "en", "industryIdentifiers": [{"type": "ISBN_10", "identifier": "0306406152"}, {"type": "ISBN_13", "identifier": "9780306406157"}, {"type": "OTHER", "identifier": "UOM:39015058578744"}]}
    web.answers["https://www.googleapis.com/books/v1/volumes"] = {"items": [{"id": "g1", "volumeInfo": book}]}
    one = found.search(store, "google", "night")[0]
    assert (one["language"], one["isbn"]) == ("en", "9780306406157")


def test_google_looks_for_the_isbn_first(store):
    right = {"items": [{"id": "right", "volumeInfo": {"title": "Surely"}}, {"id": "g1", "volumeInfo": {"title": "Both"}}]}
    web = Web({"https://www.googleapis.com/books/v1/volumes?q=isbn%3A9780306406157": right, "https://www.googleapis.com/books/v1/volumes": GOOGLE})
    found = providers(web, google_key="k")
    store.set("match_google", True)
    assert [f["id"] for f in found.search(store, "google", "night", code="978-0-306-40615-7")] == ["right", "g1"]
    web.asked.clear()
    found.search(store, "google", "day", code="nonsense")
    assert len(web.asked) == 1
