"""The reading history: on the page of a title, and day by day."""
import time
from datetime import date, timedelta

import pytest

from test_covers import button
from test_reader import browser, expect, page, row, server, sign_in, wait_until  # noqa: F401

pytestmark = pytest.mark.browser


def ago(days):
    return (date.today() - timedelta(days=days)).isoformat()


def read(server, title, days, minutes, pages):
    server.store.add_reading("admin", row(server, title)["id"], minutes * 60, pages, ago(days))


@pytest.mark.parametrize("width", [1440, 375])
def test_on_the_page_of_a_title(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    key = row(server, "West 1")["id"]
    page.goto(f"{server.url}/#/comic/{key}")
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    part = page.get_by_role("region", name="Reading history")
    expect(part).to_have_count(0)
    read(server, "West 1", 9, 40, 12)
    read(server, "West 1", 2, 30, 8)
    button(page, "Mark as finished").click()
    expect(part).to_contain_text("1 h 10 min on 2 days, 20 pages")
    expect(part.locator("dt")).to_have_text(["Started", "Finished", "Time"])
    part.get_by_text("Show each day").click()
    expect(part.locator("tbody tr")).to_have_count(2)
    expect(part.locator("tbody tr").first).to_contain_text("30 min")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    button(page, "Mark as unread").click()
    button(page, "Mark as unread").click()
    expect(part.locator("dt")).to_have_text(["Started", "Time"])


@pytest.mark.parametrize("width", [1440, 375])
def test_day_by_day(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(server.url + "/#/stats/history")
    expect(page.get_by_role("heading", name="Nothing read yet")).to_be_visible()
    for n in range(40):
        read(server, "West 1", n, 5, 2)
    read(server, "Plain", 1, 20, 9)
    server.store.set_finished("admin", row(server, "Plain")["id"], True)
    page.goto(server.url + "/#/stats")
    page.get_by_role("link", name="Reading history").click()
    expect(page.get_by_role("heading", name="Reading history")).to_be_visible()
    days = page.locator(".history section")
    expect(days).to_have_count(30)
    expect(days.nth(0).get_by_role("heading")).to_have_text("Today")
    expect(days.nth(0)).to_contain_text("Finished")
    expect(days.nth(1).get_by_role("heading")).to_have_text("Yesterday")
    expect(days.nth(1).get_by_role("listitem").first).to_contain_text("Plain")
    expect(days.nth(1).get_by_role("listitem").first).to_contain_text("20 min, 9 pages")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    button(page, "Show older days").click()
    expect(days).to_have_count(40)
    expect(button(page, "Show older days")).to_have_count(0)
    days.nth(35).get_by_role("link", name="West 1").click()
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    page.go_back()
    expect(days).to_have_count(40)


def test_a_deleted_title_has_no_link(page, server):
    page.wait_for_load_state("networkidle")       # Home still fetches its cover
    read(server, "Plain", 0, 5, 1)
    with server.store.db() as db:
        db.execute("UPDATE comics SET missing=2 WHERE title='Plain'")
    page.goto(server.url + "/#/stats/history")
    item = page.locator(".history li")
    expect(item).to_contain_text("Plain")
    expect(item).to_contain_text("deleted")
    expect(item.get_by_role("link")).to_have_count(0)
