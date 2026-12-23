"""Marking a comic as unread leaves nothing to continue."""
import re

import pytest

from test_covers import button
from test_offline import keep
from test_reader import browser, expect, listening, page, row, server, sign_in, wait_until  # noqa: F401

pytestmark = pytest.mark.browser


def test_the_question_takes_the_place_of_the_buttons(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(f"{server.url}/#/comic/{key}")
    going_on = page.get_by_role("link", name="Continue reading")
    expect(going_on).to_be_visible()
    button(page, "Mark as unread").click()
    expect(page.get_by_text("This forgets your place.")).to_be_visible()
    expect(going_on).to_have_count(0)
    button(page, "Keep it").click()
    expect(going_on).to_be_visible()
    expect(button(page, "Mark as unread")).to_be_focused()
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    expect(going_on).to_have_count(0)
    page.goto(server.url)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    expect(page.get_by_role("heading", name="Continue reading")).to_have_count(0)


def test_a_place_still_on_its_way_does_not_come_back(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(f"{server.url}/#/read/{key}")
    listening(page)
    order = []

    def slow(route):
        order.append("place")
        page.wait_for_timeout(1500)
        route.continue_()
    page.route("**/api/comics/*/place", slow)
    page.on("request", lambda r: r.url.endswith("/finished") and order.append("unread"))
    page.on("requestfinished", lambda r: r.url.endswith("/place") and order.append("saved"))
    page.keyboard.press("ArrowRight")
    page.evaluate(f"location.hash = '#/comic/{key}'")
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible(timeout=8000)
    assert order == ["place", "saved", "unread"]
    assert row(server, "West 1")["page"] is None


def test_the_old_buttons_do_not_flash_back(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(f"{server.url}/#/comic/{key}")
    button(page, "Mark as unread").click()
    page.evaluate("""() => { window.seen = 0; new MutationObserver(() => { if (document.querySelector("main .actions")?.textContent.includes("Continue reading")) window.seen++; })
        .observe(document.body, { subtree: true, childList: true, characterData: true }); }""")
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    assert page.evaluate("window.seen") == 0


def test_nor_does_one_from_a_comic_page_seen_before(page, server):
    """Its buttons show at once then, without waiting for the place."""
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(f"{server.url}/#/comic/{key}")
    page.get_by_role("link", name="Continue reading").click()
    listening(page)
    page.route("**/api/comics/*/place", lambda route: (page.wait_for_timeout(3000), route.continue_()))
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible(timeout=8000)
    page.wait_for_timeout(300)
    assert row(server, "West 1")["page"] is None


def test_home_does_not_show_it_from_memory(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.reload()
    expect(page.get_by_role("heading", name="Continue reading")).to_be_visible()
    page.evaluate(f"location.hash = '#/comic/{key}'")
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    page.evaluate("""() => { window.seen = 0; new MutationObserver(() => { if (document.querySelector("main")?.textContent.includes("Continue reading")) window.seen++; })
        .observe(document.body, { subtree: true, childList: true }); }""")
    page.evaluate("location.hash = '#/'")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    assert page.evaluate("window.seen") == 0


def test_the_question_waits_for_the_answer(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(f"{server.url}/#/comic/{key}")
    held = []
    page.route("**/api/comics/*/finished", held.append)
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(button(page, "Keep it")).to_be_disabled()
    wait_until(lambda: page.wait_for_timeout(50) or held)
    held[0].continue_()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()


def test_a_double_click_on_keep_it_marks_nothing(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(f"{server.url}/#/comic/{key}")
    button(page, "Mark as unread").click()
    box = button(page, "Keep it").bounding_box()
    page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    page.wait_for_timeout(300)
    assert not row(server, "West 1")["finished"] and row(server, "West 1")["page"] == 1


def test_another_change_leaves_the_question(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(f"{server.url}/#/comic/{key}")
    held = []
    page.route("**/api/comics/*/direction", held.append)
    button(page, "Right to left").click()
    button(page, "Mark as unread").click()
    wait_until(lambda: page.wait_for_timeout(50) or held)
    with page.expect_response(lambda r: r.url.endswith(f"/comics/{key}")):
        held[0].continue_()
    page.wait_for_timeout(200)
    expect(page.get_by_text("This forgets your place.")).to_be_visible()


@pytest.mark.parametrize("width", [1440, 375])
def test_a_double_click_does_not_answer_the_question(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    key = row(server, "West 1")["id"]
    server.store.set_finished("admin", key, True)
    page.goto(f"{server.url}/#/comic/{key}")
    box = button(page, "Mark as unread").bounding_box()
    page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(page.get_by_text("This forgets your place.")).to_be_visible()
    page.wait_for_timeout(300)
    assert row(server, "West 1")["finished"]


def test_the_library_does_not_show_it_from_memory(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.goto(server.url + "/#/library")
    card = page.locator("main .card", has_text="West 1")
    expect(card).to_have_attribute("aria-label", re.compile("% read"))
    page.evaluate(f"location.hash = '#/comic/{key}'")
    page.route("**/api/comics?**", lambda route: None)      # only what is remembered can show
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    page.evaluate("location.hash = '#/library'")
    expect(card).to_be_visible()
    expect(card).not_to_have_attribute("aria-label", re.compile("% read"))


def test_back_to_home_where_it_was_scrolled(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    server.store.save_place("admin", row(server, "Plain")["id"], 1, 0)      # the shelf stays
    page.set_viewport_size({"width": 900, "height": 500})
    page.reload()
    expect(page.get_by_role("heading", name="Continue reading")).to_be_visible()
    page.evaluate("scrollTo(0, 120)")
    page.wait_for_timeout(300)
    page.evaluate(f"location.hash = '#/comic/{key}'")
    expect(button(page, "Mark as unread")).to_be_visible()
    page.evaluate("scrollTo(0, 40)")
    page.wait_for_timeout(200)
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    page.go_back()
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    page.wait_for_timeout(300)
    assert page.evaluate("scrollY") == 120


def test_nor_does_the_place_of_a_kept_comic(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    keep(page, server)
    page.get_by_role("link", name="Continue reading").click()
    listening(page)
    page.route("**/api/comics/*/place", lambda route: (page.wait_for_timeout(3000), route.continue_()))
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(700)
    page.keyboard.press("Escape")
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible(timeout=10_000)
    page.wait_for_timeout(1500)
    assert row(server, "West 1")["page"] is None


def test_a_finished_one_leaves_what_home_continues_at_once(page, server):
    server.store.set_finished("admin", row(server, "West 1")["id"], True)
    key = row(server, "West 2")["id"]
    page.reload()
    expect(page.get_by_role("heading", name="Continue series")).to_be_visible()
    page.evaluate(f"location.hash = '#/comic/{key}'")
    button(page, "Mark as finished").click()
    expect(page.get_by_role("link", name="Read again")).to_be_visible()
    page.route("**/api/home**", lambda route: None)      # only what is remembered can show
    page.evaluate("location.hash = '#/'")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    expect(page.get_by_role("heading", name="Continue series")).to_have_count(0)
