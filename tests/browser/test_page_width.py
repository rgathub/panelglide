"""Magazines: saying that a comic is one, and reading it in page width."""
import re

import pytest
from screen import add_comic, button, expect, read, row, show, wait_until

from panelglide.scan import scan

pytestmark = pytest.mark.browser


@pytest.fixture
def magazine(server):
    add_comic(server.uploads, "Monthly", pages=3)
    scan(server.store, server.uploads.parent, "uploads")
    key = row(server, "Monthly")["id"]
    server.store.say_magazine([key], True)
    return key


def frame(page):
    """Where the page is once it stands still: left, top and width."""
    box, before = page.locator(".stage").bounding_box(), None
    while box != before:
        page.wait_for_timeout(60)
        before, box = box, page.locator(".stage").bounding_box()
    return tuple(round(box[k]) for k in ("x", "y", "width"))


def hush(page):
    expect(page.locator(".reader.hushed")).to_be_attached(timeout=6000)


def test_edit_details_says_it_and_takes_it_back(page, server):
    add_comic(server.uploads, "Weekly")
    scan(server.store, server.uploads.parent, "uploads")
    key = row(server, "Weekly")["id"]
    page.goto(f"{server.url}/#/edit/{key}")
    kind = page.get_by_role("group", name="Kind")
    expect(kind).to_contain_text("A comic, whose panels are found.")
    kind.get_by_role("button", name="This is a magazine").click()
    expect(kind).to_contain_text("A magazine, which opens in page width.")
    assert server.store.comic(key)["magazine"] == 1
    page.goto(f"{server.url}/#/comic/{key}")
    expect(page.locator("dl")).to_contain_text("Magazine")
    expect(button(page, "Find panels")).to_have_count(0)
    page.goto(f"{server.url}/#/edit/{key}")
    kind.get_by_role("button", name="This is a comic").click()
    expect(kind).to_contain_text("A comic, whose panels are found.")
    assert server.store.comic(key)["magazine"] == 0


def test_steps_go_down_the_page_and_back_up(page, server, magazine):
    read(page, server, "Monthly")
    hush(page)
    left, top, width = frame(page)
    assert (left, top, width) == (170, 0, 1100)       # of 1440 by 860; the page is 1467 high
    page.keyboard.press("ArrowRight")
    assert frame(page) == (170, -607, 1100)
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Page 2 of 3")
    assert frame(page)[1] == 0
    wait_until(lambda: row(server, "Monthly")["page"] == 1)
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
    assert frame(page)[1] == -607
    page.keyboard.press("ArrowUp")
    assert frame(page)[1] == -521
    page.mouse.move(700, 400)
    page.mouse.wheel(0, 50)
    assert frame(page) == (170, -571, 1100)
    page.mouse.wheel(0, 3000)
    assert frame(page) == (170, -607, 1100)     # no further than its end
    page.mouse.wheel(0, -3000)
    assert frame(page) == (170, 0, 1100)


def test_a_zoom_by_hand_stays_on_a_phone(page, server, magazine):
    page.set_viewport_size({"width": 390, "height": 844})
    read(page, server, "Monthly")
    hush(page)
    assert frame(page)[2] == 390
    page.keyboard.press("ArrowRight")       # a page that fits is one step
    expect(page.locator(".where")).to_have_text("Page 2 of 3")
    page.mouse.move(100, 400)
    page.keyboard.down("Control")
    page.mouse.wheel(0, -200)
    page.mouse.wheel(0, -200)
    page.keyboard.up("Control")
    left, _, width = frame(page)
    assert width > 900 and left < 0
    while "2 of" in page.locator(".where").text_content():
        page.keyboard.press("ArrowRight")
        frame(page)
    expect(page.locator(".where")).to_have_text("Page 3 of 3")
    now = frame(page)
    assert now[2] == width and abs(now[0] - left) <= 2 and now[1] == 0


def test_other_views_and_the_setting(page, server, magazine):
    read(page, server, "Monthly")
    view = page.get_by_role("group", name="View")
    assert view.get_by_role("button").all_inner_texts() == ["Page width", "Full page", "Two pages", "Scroll"]
    view.get_by_role("button", name="Full page").click()
    expect(view.get_by_role("button", name="Full page")).to_have_attribute("aria-pressed", "true")
    assert frame(page)[2] < 700
    page.goto(f"{server.url}/#/settings/reading")
    page.get_by_role("group", name="Open magazines in").get_by_role("button", name="Two pages").click()
    read(page, server, "Monthly")
    expect(view.get_by_role("button", name="Two pages")).to_have_attribute("aria-pressed", "true")
    read(page, server, "West 1")
    expect(view.get_by_role("button", name="Page width")).to_have_count(0)


def test_several_at_once_and_the_filter(page, server):
    page.goto(f"{server.url}/#/library")
    button(page, "Select").click()
    page.get_by_role("checkbox", name="Plain").check()
    bar = page.get_by_role("group", name="Selected comics")
    bar.get_by_role("button", name="Kind").click()
    bar.get_by_role("button", name="Magazines").click()
    wait_until(lambda: server.store.comic(row(server, "Plain")["id"])["magazine"] == 1)
    bar.get_by_role("button", name="Done").click()
    show(page, "kind:magazine")
    expect(page.get_by_role("heading", name=re.compile(r"^1 of \d+ titles$"))).to_be_visible()


def test_a_first_step_with_the_controls_shown_reaches_the_end(page, server, magazine):
    read(page, server, "Monthly")
    expect(page.locator(".reader.hushed")).to_have_count(0)
    page.keyboard.press("ArrowRight")
    hush(page)
    while frame(page)[1] > -607:
        page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Page 2 of 3")


def test_a_page_that_is_not_there_yet_is_not_passed(page, server, magazine):
    waiting, there = [], []
    page.route("**/pages/1?*", lambda route: route.continue_() if there else waiting.append(route))
    read(page, server, "Monthly")
    hush(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Page 2 of 3")
    wait_until(lambda: waiting)
    there.append(True)
    for route in waiting:
        route.continue_()
    expect(page.locator(".stage")).to_be_visible()
    expect(page.locator(".where")).to_have_text("Page 2 of 3")


def test_what_is_behind_the_controls_is_shown_first(page, server, magazine):
    """A page that fits on the screen, but not between the controls while these stay."""
    page.set_viewport_size({"width": 1100, "height": 1500})       # the page is 1467 high
    read(page, server, "Monthly")
    page.get_by_role("button", name="Next", exact=True).focus()
    page.keyboard.press("Enter")
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
    lower = page.locator(".controls.lower").bounding_box()
    left, top, width = frame(page)
    assert abs(top + 1467 - lower["y"]) <= 2
    page.keyboard.press("Enter")
    expect(page.locator(".where")).to_have_text("Page 2 of 3")


def test_the_buttons_leave_nothing_out(page, server, magazine):
    """The controls stay with them, so less of the page is seen at a time."""
    page.set_viewport_size({"width": 844, "height": 390})
    read(page, server, "Monthly")
    seen, high = [], 844 * 1200 / 900
    for _ in range(12):
        _, top, _ = frame(page)
        upper, lower = (page.locator(f".controls.{one}").bounding_box() for one in ("upper", "lower"))
        seen.append((upper["y"] + upper["height"] - top, lower["y"] - top))
        page.get_by_role("button", name="Next", exact=True).click()
        if page.locator(".where").inner_text() == "Page 2 of 3":
            break
    assert seen[0][0] <= 2 and seen[-1][1] >= high - 2
    assert all(after[0] <= before[1] for before, after in zip(seen, seen[1:]))


def test_the_place_on_the_page_stays_when_the_screen_changes(page, server, magazine):
    read(page, server, "Monthly")
    hush(page)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    assert frame(page) == (170, -172, 1100)
    page.set_viewport_size({"width": 1440, "height": 700})
    assert frame(page) == (170, -172, 1100)
    page.set_viewport_size({"width": 550, "height": 500})
    assert frame(page) == (0, -86, 550)
    page.keyboard.press("Home")
    assert frame(page) == (0, 0, 550)


def test_one_can_go_back_while_a_page_loads(page, server, magazine):
    page.route("**/pages/1?*", lambda route: None)
    read(page, server, "Monthly")
    hush(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Page 2 of 3")
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
