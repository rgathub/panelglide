"""Author pages: photo, years and text, and looking them up. No request leaves the computer: answers are canned."""
import io
import json
import threading
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_app import library, make_comic, rows  # noqa: F401 (fixtures)
from test_uploads import NEW, folders, person, sign_in, store  # noqa: F401

from panelglide.fetch import FetchError
from panelglide.people import People, named_in, short
from panelglide.scan import scan
from panelglide.web import create_app

NAME = "An Author"
WHO = {"provider": "wikipedia", "id": "7"}


def article(key, title, *, born=1948, died=None, index=1, also=(), image=None, more="", text="An author is a writer."):
    years = [f"Category:{born} births"] if born else []
    years += [f"Category:{died} deaths"] if died else []
    return {"pageid": key, "title": title, "index": index, "description": "Writer of comics", "extract": text,
            "fullurl": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}", "redirects": [{"title": t} for t in also],
            "categories": [{"title": c} for c in years], **({"pageimage": image} if image else {}), "wikitext": more}


def on_commons(name, by='<a href="//x">Pat Lens</a>'):
    return {"title": "File:" + name.replace("_", " "), "imageinfo": [{
        "thumburl": "https://thumb.wikimedia.org/t/500px-a.jpg?utm_source=x", "descriptionurl": "https://commons.wikimedia.org/wiki/File:" + name,
        "extmetadata": {"Artist": {"value": by}, "LicenseShortName": {"value": "CC BY-SA 3.0"},
                        "LicenseUrl": {"value": "http://creativecommons.org/licenses/by-sa/3.0"}}}]}


class Web:
    """Stands in for fetch.get: Wikipedia with these articles, Wikimedia Commons and Open Library."""

    def __init__(self, articles=(), commons=(), library=(), busy=0):
        self.articles, self.commons, self.library, self.busy, self.asked = list(articles), list(commons), dict(library), busy, []

    def __call__(self, url, **_):
        self.asked.append(url)
        if self.busy:
            self.busy -= 1
            raise FetchError("en.wikipedia.org answered 429", 429)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if parts.hostname == "en.wikipedia.org":
            pages = self.articles
            if "pageids" in q:
                pages = [a for a in pages if str(a["pageid"]) in q["pageids"].split("|")]
            if "revisions" in q["prop"]:
                pages = [{"pageid": a["pageid"], "revisions": [{"slots": {"main": {"content": a["wikitext"]}}}]} for a in pages]
            answer = {"query": {"pages": pages}} if pages else {"batchcomplete": True}
        elif parts.hostname == "commons.wikimedia.org":
            known = {c["title"]: c for c in self.commons}
            answer = {"query": {"pages": [known.get(t.replace("_", " "), {"title": t, "missing": True}) for t in q["titles"].split("|")]}}
        else:
            answer = self.library.get(parts.path, {"docs": []})
        return json.dumps(answer).encode(), "application/json"


def jpeg(size=(900, 1200), colour="red"):
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


ONE = article(7, NAME, born=1948, died=2015, image="A_1.jpg", more="He wrote ''[[Good]]'' in 1990.")


@pytest.fixture
def open_app(store, library, folders):  # noqa: F811
    apps = []

    def start(web=None, picture=None):
        scan(store, folders)
        people = People(store, get=web or Web(), picture=picture or (lambda url: jpeg()), wait=0, slowly=0, pause=0)
        app = create_app(store, folders, NEW, people=people)
        client = TestClient(app)
        assert sign_in(client, NEW) == 200
        client.people = people
        apps.append(client)
        return client

    yield start
    for client in apps:
        client.people.stop()


def on(client):
    assert client.put("/api/authors/lookup", json={"on": True}).status_code == 204
    return client


def of(client, name=NAME):
    return client.get("/api/author", params={"name": name}).json()


def finish(client):
    end = time.monotonic() + 20
    while client.get("/api/authors/lookup").json()["running"]:
        assert time.monotonic() < end
        time.sleep(.02)
    return client.get("/api/authors/lookup").json()


def test_an_author_starts_with_nothing(open_app):
    client = open_app()
    assert of(client) == {"text": "", "years": "", "photo": "", "source": "", "link": "", "credit": None, "edited": False, "lookup": False}
    assert client.get("/api/authors").json() == {}
    assert client.get("/api/author", params={"name": "Nobody"}).status_code == 404


def test_it_is_off_until_the_admin_turns_it_on(open_app):
    web = Web([ONE])
    client = open_app(web)
    assert client.get("/api/author/search", params={"name": NAME}).status_code == 409
    assert client.post("/api/authors/lookup").status_code == 409
    assert not web.asked


def test_people_to_choose_from(open_app):
    web = Web([article(9, "An Author (cricketer)", born=1980, index=2), ONE, article(11, "An Author bibliography", born=None, index=3)],
              [on_commons("A_1.jpg")])
    client = on(open_app(web))
    found = client.get("/api/author/search", params={"name": NAME}).json()
    assert [(f["name"], f["years"], f["names"]) for f in found] == [(NAME, "1948–2015", "Good"), ("An Author (cricketer)", "born 1980", None)]
    assert found[0]["photo"] == {"url": "https://thumb.wikimedia.org/t/500px-a.jpg?utm_source=x", "by": "Pat Lens", "license": "CC BY-SA 3.0",
                                 "license_link": "https://creativecommons.org/licenses/by-sa/3.0", "link": "https://commons.wikimedia.org/wiki/File:A_1.jpg"}
    assert found[1]["photo"] is None
    # Only the name is sent, never a title
    assert not any("Good" in url for url in web.asked)
    assert of(client)["text"] == ""       # nothing is saved


def test_a_photo_that_is_not_on_commons_is_left_out(open_app):
    client = on(open_app(Web([ONE])))
    assert client.get("/api/author/search", params={"name": NAME}).json()[0]["photo"] is None


def test_a_photo_from_elsewhere_is_left_out(open_app):
    other = on_commons("A_1.jpg")
    other["imageinfo"][0]["thumburl"] = "https://wikimedia.org.example.com/a.jpg"
    client = on(open_app(Web([ONE], [other])))
    assert client.get("/api/author/search", params={"name": NAME}).json()[0]["photo"] is None


def test_all_of_them_go_slowly_and_one_does_not_wait_for_them(open_app):
    web = Web([ONE])
    client = on(open_app(web))
    client.people._slowly = 30
    client.post("/api/authors/lookup")
    end = time.monotonic() + 10
    while not web.asked and time.monotonic() < end:
        time.sleep(.01)
    start = time.monotonic()
    assert client.get("/api/author/search", params={"name": NAME}).json()
    client.delete("/api/authors/lookup")
    finish(client)
    assert time.monotonic() - start < 5


def test_choosing_one(open_app, store):  # noqa: F811
    client = on(open_app(Web([ONE], [on_commons("A_1.jpg")])))
    chosen = {"text": "An author is a writer.", "years": "1948–2015", "words": WHO, "found": WHO, "photo": "found"}
    assert client.put("/api/author", params={"name": NAME}, json=chosen).status_code == 204
    now = of(client)
    assert (now["text"], now["years"], now["source"], now["link"], now["edited"]) == (
        "An author is a writer.", "1948–2015", "Wikipedia", "https://en.wikipedia.org/wiki/An_Author", False)
    assert now["credit"]["by"] == "Pat Lens" and "url" not in now["credit"]
    assert client.get("/api/authors").json() == {NAME: now["photo"]}
    shown = client.get("/api/author/photo", params={"name": NAME})
    with Image.open(io.BytesIO(shown.content)) as im:
        assert im.format == "JPEG" and max(im.size) <= 700
    assert len(list((store.data / "authors").iterdir())) == 1
    # Changing the words keeps where they are from, and says that they were changed
    assert client.put("/api/author", params={"name": NAME}, json={"text": "Mine.", "years": "", "found": None, "photo": "keep"}).status_code == 204
    now = of(client)
    assert (now["text"], now["source"], now["edited"]) == ("Mine.", "Wikipedia", True) and now["photo"]
    # Without words and photo nothing is from there
    client.put("/api/author", params={"name": NAME}, json={"text": "", "years": "", "found": None, "photo": "none"})
    now = of(client)
    assert (now["source"], now["link"], now["photo"], now["credit"], now["edited"]) == ("", "", "", None, False)
    assert not list((store.data / "authors").iterdir()) and client.get("/api/author/photo", params={"name": NAME}).status_code == 404


def test_ones_own_words_are_never_credited_to_a_site(open_app):
    client = on(open_app(Web([ONE], [on_commons("A_1.jpg")])))
    mine = {"text": "My own words.", "years": "1948–2015", "found": WHO, "photo": "found"}
    assert client.put("/api/author", params={"name": NAME}, json=mine).status_code == 204
    now = of(client)
    assert (now["text"], now["source"], now["link"], now["edited"]) == ("My own words.", "", "", False)
    assert now["credit"]["by"] == "Pat Lens"        # the photo still is
    # Found words with a change are from there, and changed. Taking them away and writing one's own later are not
    client.put("/api/author", params={"name": NAME}, json={"text": "An author is a writer. True.", "years": "", "words": WHO, "photo": "keep"})
    now = of(client)
    assert (now["source"], now["edited"]) == ("Wikipedia", True) and now["photo"]
    client.put("/api/author", params={"name": NAME}, json={"text": "", "years": "", "photo": "keep"})
    client.put("/api/author", params={"name": NAME}, json={"text": "Mine.", "years": "", "photo": "keep"})
    now = of(client)
    assert (now["text"], now["source"], now["edited"]) == ("Mine.", "", False) and now["credit"]


def test_a_photo_that_does_not_come_saves_nothing(open_app):
    def broken(url):
        raise FetchError("upload.wikimedia.org took too long")
    client = on(open_app(Web([ONE], [on_commons("A_1.jpg")]), broken))
    chosen = {"text": "x", "years": "", "found": {"provider": "wikipedia", "id": "7"}, "photo": "found"}
    assert client.put("/api/author", params={"name": NAME}, json=chosen).status_code == 502
    assert of(client)["text"] == ""


def test_ones_own_photo_and_text(open_app, store):  # noqa: F811
    client = open_app()
    assert client.put("/api/author/photo", params={"name": NAME}, content=b"no picture").status_code == 422
    assert client.put("/api/author/photo", params={"name": NAME}, content=jpeg()).status_code == 204
    first = of(client)
    assert first["photo"] and first["credit"] is None
    client.put("/api/author/photo", params={"name": NAME}, content=jpeg(colour="blue"))
    assert of(client)["photo"] != first["photo"] and len(list((store.data / "authors").iterdir())) == 1
    client.put("/api/author", params={"name": NAME}, json={"text": " Hello. ", "years": "1900–1980", "found": None, "photo": "keep"})
    now = of(client)
    assert (now["text"], now["years"], now["source"], now["edited"]) == ("Hello.", "1900–1980", "", False)


def test_all_authors_only_sure_ones(open_app):
    client = on(open_app(Web([ONE], [on_commons("A_1.jpg")])))
    assert client.post("/api/authors/lookup").status_code == 204
    now = finish(client)
    assert of(client)["source"] == "Wikipedia" and of(client)["photo"]
    # "B", the other author of the library, is not the one the article is about
    assert (now["looked"], now["of"], now["found"], now["none"], now["check"]) == (2, 2, 1, 1, [])


@pytest.mark.parametrize("web", [
    Web([ONE, article(9, "An Author (artist)", born=1980, index=2)]),                       # two people
    Web([article(7, NAME, more="He wrote ''Something else''.")]),                           # none of the titles
])
def test_the_unsure_ones_are_listed(open_app, web):
    client = on(open_app(web))
    client.post("/api/authors/lookup")
    assert finish(client)["check"] == [NAME] and of(client)["text"] == ""


def test_what_a_person_wrote_stays(open_app):
    client = on(open_app(Web([ONE], [on_commons("A_1.jpg")])))
    client.put("/api/author", params={"name": NAME}, json={"text": "Mine.", "years": "", "found": None, "photo": "none"})
    client.post("/api/authors/lookup")
    finish(client)
    now = of(client)
    assert (now["text"], now["photo"], now["source"]) == ("Mine.", "", "")
    # Also when a person took all of it away
    client.put("/api/author", params={"name": NAME}, json={"text": "", "years": "", "found": None, "photo": "none"})
    client.post("/api/authors/lookup")
    finish(client)
    assert of(client)["text"] == ""


def test_it_goes_on_where_it_stopped(open_app):
    web = Web([ONE])
    client = on(open_app(web))
    client.post("/api/authors/lookup")
    finish(client)
    before = len(web.asked)
    client.people._known.clear()
    client.post("/api/authors/lookup")
    finish(client)
    assert len(web.asked) > before        # all were looked up, so those not found are tried again
    asked = "".join(web.asked[before:])
    assert "An+Author" not in asked and "An%20Author" not in asked


def test_it_waits_when_the_site_asks(open_app):
    web = Web([ONE], busy=2)
    client = on(open_app(web))
    client.post("/api/authors/lookup")
    assert finish(client)["found"] == 1


@pytest.mark.parametrize("answer", ["refused", "error"])
def test_an_author_that_always_fails_does_not_hold_up_the_others(open_app, answer):
    web = Web([ONE])

    def failing(url, **more):
        if "intitle%3A%22B%22" in url:
            web.asked.append(url)
            if answer == "error":
                raise FetchError("en.wikipedia.org answered 500", 500)
            return b'{"error": {"code": "search-title-disallowed"}}', "application/json"
        return web(url, **more)
    client = on(open_app(failing))
    # B comes first
    client.people._left = lambda left=client.people._left: sorted(left(), key=lambda r: r["name"] != "B")
    client.post("/api/authors/lookup")
    now = finish(client)
    assert now["found"] == 1 and now["check"] == ["B"] and now["looked"] == 2
    assert sum("intitle%3A%22B%22" in u for u in web.asked) == 3


def test_starting_right_after_stopping(open_app):
    web, held, go = Web([ONE], [on_commons("A_1.jpg")]), threading.Event(), threading.Event()

    def slow(url, **more):
        if not held.is_set():
            held.set()
            assert go.wait(10)
        return web(url, **more)
    client = on(open_app(slow))
    client.post("/api/authors/lookup")
    assert held.wait(10)
    client.delete("/api/authors/lookup")
    assert not client.get("/api/authors/lookup").json()["running"]
    client.post("/api/authors/lookup")
    assert client.get("/api/authors/lookup").json()["running"]
    go.set()
    now = finish(client)
    assert now["looked"] == 2 and now["found"] == 1


def test_turning_it_off_stops_it(open_app):
    web = Web([ONE], busy=10 ** 6)
    client = on(open_app(web))
    client.people._pause = 30
    client.post("/api/authors/lookup")
    assert client.get("/api/authors/lookup").json()["running"]
    client.put("/api/authors/lookup", json={"on": False})
    now = finish(client)
    assert not now["on"] and now["looked"] == 0
    client.put("/api/authors/lookup", json={"on": True})
    client.post("/api/authors/lookup")
    assert client.delete("/api/authors/lookup").status_code == 204
    finish(client)


def test_open_library_second(open_app):
    shelf = {"/search/authors.json": {"docs": [{"key": "OL1A", "name": NAME, "birth_date": "28 April 1948", "top_work": "Good"},
                                               {"key": "OL2A", "name": "An Author Jr", "top_work": "Bad"}]},
             "/authors/OL1A.json": {"key": "/authors/OL1A", "name": NAME, "birth_date": "28 April 1948",
                                    "bio": {"value": "Writes books.\r\n([Source][1])\r\n\r\n[1]: http://x"}, "photos": [5]},
             "/authors/OL1A/works.json": {"entries": [{"title": "Good"}]}}
    client = on(open_app(Web(library=shelf)))
    found = client.get("/api/author/search", params={"name": NAME}).json()
    assert [(f["provider"], f["id"], f["text"], f["years"], f["names"], f["photo"], f["link"]) for f in found] == [
        ("openlibrary", "OL1A", "Writes books.", "born 1948", "Good", None, "https://openlibrary.org/authors/OL1A")]
    client.post("/api/authors/lookup")
    assert finish(client)["found"] == 1 and of(client)["source"] == "Open Library"


def test_only_who_sees_a_title_sees_its_author(open_app, store):  # noqa: F811
    client = open_app()
    client.put("/api/author/photo", params={"name": NAME}, content=jpeg())
    client.put("/api/author", params={"name": NAME}, json={"text": "Hello.", "years": "", "found": None, "photo": "keep"})
    kid = person(client, all_libraries=False, libraries=[])
    assert kid.get("/api/authors").json() == {}
    assert kid.get("/api/author", params={"name": NAME}).status_code == 404
    assert kid.get("/api/author/photo", params={"name": NAME}).status_code == 404


def test_titles_in_an_article():
    text = "She drew ''[[Saga (comics)|Saga]]'' and ''The Long Night''. It was a good year, [[Paper Girls]] too."
    assert named_in(text, ["Saga, Vol. 3"]) == "Saga, Vol. 3"
    assert named_in(text, ["Paper Girls: Deluxe"]) == "Paper Girls: Deluxe"
    assert named_in(text, ["The long night"]) == "The long night"
    assert named_in(text, ["Good", "Year", "She", "Night"]) is None        # words of the text, not works
    assert named_in(text, ["", "3"]) is None


def test_a_short_text_ends_with_a_sentence():
    assert short("A writer ( ; ) of books.") == "A writer of books."
    long = short("One sentence that goes on for a while. " * 100)
    assert len(long) <= 1200 and long.endswith("while.")


def test_the_upgrade_keeps_a_copy(store, tmp_path):  # noqa: F811
    from panelglide.store import Store
    with store.db() as db:
        db.execute("DROP TABLE authors")
        db.execute("ALTER TABLE users DROP COLUMN share")
        db.execute("ALTER TABLE collections DROP COLUMN shared")
        db.execute("PRAGMA user_version=28")
    again = Store(store.data)
    with again.db() as db:
        assert db.execute("SELECT count(*) FROM authors").fetchone()[0] == 0
    assert (store.data / "panelglide-before-v31.db").is_file()
