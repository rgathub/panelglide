"""Looking up a word of a book, in the browser."""
import sys
from pathlib import Path

import pytest
from epubs import epub
from test_book_reader import ADMIN
from test_book_tools import SELECT
from test_chapters import NCX
from test_reader import browser, expect, listening, page, server  # noqa: F401 (fixtures)
from test_words import dictionary, release

from panelglide import words
from panelglide.scan import scan

pytestmark = pytest.mark.browser


@pytest.fixture
def book(server, tmp_path, monkeypatch):
    dictionary.make(release(tmp_path / "w.zip"), tmp_path / "words.db")
    monkeypatch.setattr(words, "DATABASE", tmp_path / "words.db")
    for name, language in (("english", "en"), ("french", "fr")):
        text = "<h1>The start</h1><p>Two mice ran “away” to a xyzzy.</p>" + "<p>And more of it.</p>" * 5
        epub(server.uploads / f"{name}.epub", {"c0.xhtml": text, "c1.xhtml": text, "c2.xhtml": text}, {"toc.ncx": NCX},
             metadata=f"<dc:title>{name.title()}</dc:title><dc:creator>Some One</dc:creator><dc:language>{language}</dc:language>")
    scan(server.store, server.folders, "uploads")
    server.keys = {r["title"]: r["id"] for r in server.store.library(ADMIN)}
    return server


def look(page, book, word, title="English"):
    page.goto(f"{book.url}/#/read/{book.keys[title]}")
    listening(page)
    expect(page.locator(".text h1")).to_be_visible()
    page.evaluate(SELECT, word)
    page.get_by_role("button", name="Meaning").click()
    return page.get_by_role("dialog", name="Meaning")


def test_the_meaning_of_a_word(page, book):
    box = look(page, book, "mice")
    expect(box.get_by_role("heading")).to_have_text("mouse noun")
    expect(box.locator("li").first).to_contain_text("a small rodent")
    expect(box).to_contain_text("a mouse in the kitchen")
    expect(box).to_contain_text("Also: computer mouse")
    expect(box).to_contain_text("Open English WordNet")
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    expect(page.locator(".reader")).to_be_focused()
    expect(page.locator(".text h1")).to_be_visible()       # the book is still open


def test_turning_the_page_or_a_click_closes_it(page, book):
    box = look(page, book, "ran")
    expect(box.get_by_role("heading").first).to_have_text("run verb")
    page.mouse.click(720, 60 + 300)
    expect(box).to_have_count(0)


def test_only_for_a_single_word(page, book):
    page.goto(f"{book.url}/#/read/{book.keys['English']}")
    listening(page)
    expect(page.locator(".text h1")).to_be_visible()
    page.evaluate(SELECT, "mice ran")
    expect(page.get_by_role("group", name="Selected text")).to_be_visible()
    expect(page.get_by_role("button", name="Meaning")).to_have_count(0)


def test_a_word_that_is_not_there_leads_to_wiktionary(page, book):
    box = look(page, book, "xyzzy")
    expect(box).to_contain_text("This word is not in the dictionary")
    link = box.get_by_role("link", name="Wiktionary")
    assert link.get_attribute("href") == "https://en.wiktionary.org/wiki/xyzzy" and link.get_attribute("target") == "_blank"


def test_another_language_has_only_the_link(page, book):
    asked = []
    page.on("request", lambda r: "words" in r.url and asked.append(r.url))
    box = look(page, book, "mice", "French")
    expect(box).to_contain_text("knows only English")
    assert box.get_by_role("link", name="Wiktionary").get_attribute("href") == "https://fr.wiktionary.org/wiki/mice" and not asked


def test_more_meanings(page, book):
    page.route("**/api/words?*", lambda r: r.fulfill(json={"found": [{"word": "mouse", "kind": "noun", "meanings": [{"text": f"Meaning {n}", "example": "", "same": []} for n in range(40)]}]}))
    page.set_viewport_size({"width": 390, "height": 700})
    box = look(page, book, "mice")
    expect(box.locator("li")).to_have_count(3)
    box.get_by_role("button", name="More").click()
    expect(box.locator("li")).to_have_count(40)
    place = box.bounding_box()
    assert place["y"] >= 0 and place["y"] + place["height"] <= 700 and place["height"] < 500
    expect(box.get_by_role("button", name="Done")).to_be_in_viewport()


def test_without_the_api_for_highlights_a_word_can_still_be_looked_up(page, book):
    page.add_init_script("delete window.Highlight")
    page.reload()
    expect(look(page, book, "mice").get_by_role("heading")).to_have_text("mouse noun")


def test_the_bar_fits_a_phone_and_the_credit_can_be_reached(page, book):
    page.set_viewport_size({"width": 360, "height": 700})
    page.goto(f"{book.url}/#/read/{book.keys['English']}")
    listening(page)
    expect(page.locator(".text h1")).to_be_visible()
    page.evaluate(SELECT, "mice")
    right = page.get_by_role("button", name="Meaning").bounding_box()
    assert right["x"] + right["width"] <= 350
    page.set_viewport_size({"width": 780, "height": 390})
    page.evaluate(SELECT, "mice")
    page.get_by_role("button", name="Meaning").click()
    credit = page.get_by_text("From Open English WordNet")
    credit.scroll_into_view_if_needed()
    expect(credit).to_be_in_viewport(ratio=1)
    assert credit.evaluate("e => { const r = e.getBoundingClientRect(); return document.elementFromPoint(r.x + 5, r.y + r.height / 2) === e; }")
