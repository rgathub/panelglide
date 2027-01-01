"""Small pictures, outside the shelves of covers, come by themselves when the server was too busy."""
import time

import pytest
from screen import expect, row

pytestmark = pytest.mark.browser


def found(page, server):
    page.get_by_role("combobox", name="Search").fill("West 1")
    return page.locator("#found img").first


def past(page, server):
    server.store.add_reading("admin", row(server, "West 1")["id"], 300, 5)
    page.goto(server.url + "/#/stats/history")
    return page.locator(".history .thumb img")


def year(page, server):
    with server.store.db() as db:
        db.execute("INSERT INTO finishes VALUES ('admin',?,?)", (row(server, "West 1")["id"], time.time()))
    page.goto(server.url + "/#/stats")
    return page.get_by_role("region", name="Your year").get_by_role("link", name="West 1").locator("img")


def marked(page, server):
    server.store.bookmark("admin", row(server, "West 1")["id"], 1, 0, "")
    page.goto(server.url + "/#/bookmarks")
    return page.locator(".marks .piece img")


def stopped(page, server):
    server.store.save_place("admin", row(server, "West 1")["id"], 1, 1)
    page.goto(server.url + "/#/")
    page.reload()
    return page.locator(".card.stop > img").first


def busy(page, key, times):
    """The server is too busy for the pictures of this title, so many times."""
    asked = []

    def answer(route):
        asked.append(1)
        return route.fulfill(status=429, body="{}") if len(asked) <= times else route.fallback()
    page.route(lambda url: f"/{key}/cover?" in url or f"/{key}/pages/" in url, answer)
    return asked


@pytest.mark.parametrize("where", [found, past, year, marked, stopped], ids=lambda f: f.__name__)
def test_it_comes_when_the_server_is_less_busy(page, server, where):
    page.goto(server.url + "/#/about-nothing")
    page.reload()
    page.wait_for_load_state("networkidle")
    asked = busy(page, row(server, "West 1")["id"], 3)
    picture = where(page, server)
    expect(picture).not_to_have_js_property("naturalWidth", 0, timeout=20_000)
    expect(picture).to_be_visible()
    assert len(asked) > 3
    page.problems.clear()


def test_of_a_book(page, books):
    books.store.bookmark("admin", books.key, 0, 0, "")
    page.goto(f"{books.url}/#/comic/{books.key}")       # for its library
    expect(page.get_by_role("heading", name="A novel")).to_be_visible()
    asked = busy(page, books.key, 3)
    page.goto(f"{books.url}/#/bookmarks")
    picture = page.locator(".marks .piece img")
    expect(picture).not_to_have_js_property("naturalWidth", 0, timeout=20_000)
    expect(picture).to_be_visible()
    assert len(asked) > 3
    page.problems.clear()
