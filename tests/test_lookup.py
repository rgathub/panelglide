"""Looking up the details of many titles: suggestions, which a person accepts or refuses."""
import io

import pytest
from fastapi.testclient import TestClient
from helpers import person, sign_in, with_info
from PIL import Image

from panelglide.fetch import FetchError
from panelglide.lookup import Lookup, sure
from panelglide.match import MatchError, TooMany, _result
from panelglide.web import Scanner, create_app


def info(title, writer="Ann Lee", more=""):
    return f"<ComicInfo><Title>{title}</Title><Writer>{writer}</Writer>{more}</ComicInfo>"


class Known:
    """Providers whose answers are given: by title, a list of results or an error."""
    def __init__(self):
        self.answers, self.asked, self.on = {}, [], ["google"]

    def list(self, store):
        return [{"id": p, "name": p, "ready": True, "needs": [], "on": p in self.on} for p in ("google", "comicvine", "metron")]

    def search(self, store, provider, query, series="", number="", code=""):
        self.asked.append((provider, query, code))
        answer = self.answers.get(query, [])
        if isinstance(answer, list) and answer and isinstance(answer[0], Exception):
            raise answer.pop(0)
        return answer

    def one(self, store, provider, key):
        return next(r for rs in self.answers.values() for r in rs if r["id"] == key) | {"full": True, "publisher": "Whole"}


def result(key, title, authors=("Ann Lee",), **more):
    return _result("google", key, **{"title": title, "authors": list(authors), "publisher": "Tor", "year": 1999, **more})


@pytest.fixture
def known():
    return Known()


@pytest.fixture
def client(store, library, known):
    with_info(library / "L" / "one.cbz", info("One"))
    with_info(library / "L" / "two.cbz", info("Two", more="<Publisher>Mine</Publisher>"), pages=3)
    with_info(library / "L" / "three.cbz", info("Three"), pages=4)
    scanner = Scanner(store, library.parent)
    scanner.start = scanner.run
    scanner.run()
    with TestClient(create_app(store, library.parent, "secret", scanner=scanner, match=known)) as c:
        sign_in(c)
        c.lookup = c.app.state.lookup
        c.lookup.pause = 0
        yield c


def ids(c, *titles):
    all_of_them = {x["title"]: x["id"] for x in c.get("/api/comics").json()}
    return [all_of_them[t] for t in titles]


def ask(c, *titles, fields=("publisher", "year"), again=False):
    r = c.post("/api/lookup", json={"comics": ids(c, *titles), "fields": list(fields), "again": again})
    assert r.status_code == 200, r.text
    c.lookup.wait(20)
    return r.json()


def found(c):
    return {s["title"]: s for s in c.get("/api/lookup/suggestions").json()["titles"]}


def one(c, title):
    return next(x for x in c.get("/api/comics").json() if x["title"] == title)


def test_what_is_found_is_only_suggested(client, known):
    known.answers = {"One Ann Lee": [result("1", "One")]}
    assert ask(client, "One", "Three")["added"] == 2
    s = found(client)
    assert set(s) == {"One"} and s["One"]["sure"] and s["One"]["results"][0]["publisher"] == "Tor" and s["One"]["fields"] == ["publisher", "year"]
    assert one(client, "One")["publisher"] == ""        # nothing is saved
    now = client.get("/api/lookup").json()
    assert (now["waiting"], now["sure"], now["unsure"], now["none"], now["running"]) == (0, 1, 0, 1, False)


def test_accept_and_refuse(client, known):
    known.answers = {"One Ann Lee": [result("1", "One")], "Three Ann Lee": [result("3", "Three")]}
    ask(client, "One", "Three")
    a, b = ids(client, "One", "Three")
    assert client.post("/api/lookup/accept", json={"titles": [{"id": a, "result": 0, "fields": ["publisher"]}]}).json() == {"no_cover": []}
    entry = client.get("/api/activity").json()["entries"][0]
    assert (entry["action"], entry["about"], entry["count"]) == ("details", client.get(f"/api/comics/{a}").json()["title"], 1)
    assert one(client, "One")["publisher"] == "Tor" and one(client, "One")["year"] is None
    assert "publisher" in client.get(f"/api/comics/{a}/details").json()["found"]       # a correction, which can be undone
    matched = [client.get(f"/api/comics/{key}/details").json()["matched"] for key in (a, b)]
    assert matched[0]["name"] == "Google Books" and matched[1] is None
    assert client.post("/api/lookup/refuse", json={"comics": [b]}).status_code == 204
    assert found(client) == {} and one(client, "Three")["publisher"] == ""
    known.asked.clear()
    assert ask(client, "Three")["added"] == 0 and not known.asked        # it was refused
    assert ask(client, "Three", again=True)["added"] == 1 and "Three" in found(client)


def test_accepting_what_the_title_has_already_is_no_match(client, known):
    known.answers = {"One Ann Lee": [result("1", "One")]}
    ask(client, "One")
    a, = ids(client, "One")
    first = {"publisher": "Tor", "matched": {"provider": "metron", "id": "7"}}
    assert client.put(f"/api/comics/{a}/details", json=first).status_code == 204
    assert client.post("/api/lookup/accept", json={"titles": [{"id": a, "result": 0, "fields": ["publisher"]}]}).status_code == 200
    assert client.get(f"/api/comics/{a}/details").json()["matched"]["name"] == "Metron"


def test_a_cover_counts_as_a_match_only_when_it_came(client, known, monkeypatch):
    known.answers = {f"{t} Ann Lee": [result(t, t, cover=f"https://covers.test/{t}")] for t in ("One", "Three")}
    ask(client, "One", "Three")
    a, b = ids(client, "One", "Three")
    shot = io.BytesIO()
    Image.new("RGB", (60, 90)).save(shot, "JPEG")

    def fetched(address):
        if address.endswith("Three"):
            raise FetchError("it did not come")
        return shot.getvalue()
    monkeypatch.setattr("panelglide.fetch.picture", fetched)
    taken = [{"id": key, "result": 0, "fields": ["cover"]} for key in (a, b)]
    assert client.post("/api/lookup/accept", json={"titles": taken}).json() == {"no_cover": [b]}
    matched = [client.get(f"/api/comics/{key}/details").json()["matched"] for key in (a, b)]
    assert matched[0]["name"] == "Google Books" and matched[1] is None


def test_what_is_there_is_not_asked_for(client, known):
    known.answers = {"Two Ann Lee": [result("2", "Two", publisher="Other")]}
    ask(client, "Two")
    assert found(client)["Two"]["fields"] == ["year"]
    assert ask(client, "Two", fields=("publisher",), again=True)["added"] == 0


def test_what_is_sure():
    own = {"title": "The One", "authors": ["Ann Lee"], "isbn": "", "series_index": None}
    assert sure(own, [result("1", "The one!")])
    assert not sure(own, [result("1", "The One", ["Bob"])]) and not sure(own, [result("1", "Two")])
    assert not sure({**own, "authors": []}, [result("1", "The One", [])])
    assert sure(own, [result("1", "The One"), result("2", "The One")])       # two editions that agree
    assert not sure(own, [result("1", "The One"), result("2", "The One", publisher="Ace")])
    assert sure({**own, "isbn": "9780306406157"}, [result("1", "Another name", number13="9780306406157")])
    assert not sure({**own, "series_index": 2}, [result("1", "The One", number=3)])


def test_too_many_requests_wait_and_go_on(client, known):
    known.answers = {"One Ann Lee": [TooMany("Google Books"), result("1", "One")]}
    ask(client, "One")
    assert "One" in found(client) and len(known.asked) == 2


def test_a_provider_that_fails_does_not_end_it(client, known):
    known.answers = {"One Ann Lee": [MatchError("No answer")] * 9, "Three Ann Lee": [result("3", "Three")]}
    ask(client, "One", "Three")
    assert set(found(client)) == {"Three"} and client.get("/api/lookup").json()["failed"] == 1


def test_it_goes_on_after_a_restart(client, known, store):
    known.answers = {"One Ann Lee": [result("1", "One")]}
    client.lookup.hold = True
    client.post("/api/lookup", json={"comics": ids(client, "One"), "fields": ["publisher"]})
    assert client.get("/api/lookup").json()["waiting"] == 1
    again = Lookup(store, known, pause=0)
    again.open()
    again.wait(20)
    assert "One" in found(client)


def test_stop(client):
    client.lookup.hold = True
    client.post("/api/lookup", json={"comics": ids(client, "One", "Three"), "fields": ["publisher"]})
    assert client.delete("/api/lookup").status_code == 204
    assert client.get("/api/lookup").json()["waiting"] == 0


def test_no_provider(client, known):
    known.on = []
    r = client.post("/api/lookup", json={"comics": ids(client, "One"), "fields": ["publisher"]})
    assert r.status_code == 409


def test_comics_ask_those_that_are_on_and_the_whole_result_counts(client, known):
    known.on = ["comicvine", "google"]
    known.answers = {"One Ann Lee": [], "One": [result("7", "One", full=False)]}
    ask(client, "One")
    assert [a[0] for a in known.asked][0] == "comicvine" and found(client)["One"]["results"][0]["publisher"] == "Whole"


def test_each_editor_sees_only_their_titles(client, known):
    known.answers = {"One Ann Lee": [result("1", "One")], "Three Ann Lee": [result("3", "Three")]}
    ask(client, "One", "Three")
    a, b = ids(client, "One", "Three")
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    assert client.put(f"/api/tags/{tag}/comics", json={"comics": [a], "tagged": True}).status_code == 204
    kid = person(client, edit=True, tag_access="only", tags=[tag])
    assert set(found(kid)) == {"One"} and kid.get("/api/lookup").json()["sure"] == 1
    assert kid.post("/api/lookup/accept", json={"titles": [{"id": b, "result": 0, "fields": ["year"]}]}).status_code == 404
    assert kid.post("/api/lookup/refuse", json={"comics": [b]}).status_code == 404
    assert kid.post("/api/lookup", json={"comics": [b], "fields": ["year"]}).status_code == 404


def test_stop_is_for_the_titles_one_sees(client, known):
    client.lookup.hold = True
    client.post("/api/lookup", json={"comics": ids(client, "One", "Three"), "fields": ["publisher"]})
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": ids(client, "One"), "tagged": True})
    kid = person(client, edit=True, tag_access="only", tags=[tag])
    assert kid.delete("/api/lookup").status_code == 204
    assert kid.get("/api/lookup").json()["waiting"] == 0 and client.get("/api/lookup").json()["waiting"] == 1


def test_more_right_after_a_stop(client, known):
    known.answers = {"One Ann Lee": [TooMany("Google Books")] * 50, "Three Ann Lee": [result("3", "Three")]}
    client.lookup.pause = 60
    client.post("/api/lookup", json={"comics": ids(client, "One"), "fields": ["publisher"]})
    for _ in range(100):
        if client.get("/api/lookup").json()["until"]:
            break
        __import__("time").sleep(.05)
    assert "Google Books" in client.get("/api/lookup").json()["problem"]
    client.delete("/api/lookup")
    client.post("/api/lookup", json={"comics": ids(client, "Three"), "fields": ["publisher"]})
    client.lookup.wait(10)
    assert "Three" in found(client)


def test_a_whole_library(client, known):
    known.answers = {"One Ann Lee": [result("1", "One")]}
    library = one(client, "One")["library"]
    assert client.post("/api/lookup", json={"library": library, "fields": ["publisher"]}).json()["added"] >= 2
    client.lookup.wait(20)
    assert "One" in found(client)
    assert client.post("/api/lookup", json={"library": "none", "fields": ["publisher"]}).status_code == 404
    assert client.post("/api/lookup", json={"fields": ["publisher"]}).status_code == 422


def test_accept_all_sure(client, known):
    known.answers = {"One Ann Lee": [result("1", "One")], "Three Ann Lee": [result("3", "Other")]}
    ask(client, "One", "Three")
    assert client.post("/api/lookup/accept", json={"sure": True}).status_code == 200
    assert one(client, "One")["publisher"] == "Tor" and one(client, "Three")["publisher"] == "" and set(found(client)) == {"Three"}


def test_a_title_whose_file_is_gone_is_not_counted(client, known, store):
    known.answers = {"One Ann Lee": [result("1", "One")]}
    ask(client, "One")
    assert client.get("/api/lookup").json()["sure"] == 1
    with store.db() as db:
        db.execute("UPDATE comics SET missing=1 WHERE title='One'")
    assert client.get("/api/lookup").json()["sure"] == 0 and found(client) == {}
