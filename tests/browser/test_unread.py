"""Marking a comic as unread leaves nothing to continue."""
import pytest

from test_covers import button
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
