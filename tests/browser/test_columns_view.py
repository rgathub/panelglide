"""Columns in magazines: getting the model, switching it on, how far a magazine is, and reading down the columns."""
import hashlib
import threading

import pytest
from helpers import Looker
from screen import add_comic, again_with, answered, button, expect, fact, keep, listening, read, row, wait_until, where

from panelglide.fetch import Stopped
from panelglide.layout import Source
from panelglide.scan import scan
from panelglide.worker import read_magazine

pytestmark = pytest.mark.browser
MODEL = b"a model " * 250_000       # 2 MB


@pytest.fixture
def magazine(server):
    add_comic(server.uploads, "Quarterly", pages=3)
    scan(server.store, server.uploads.parent, "uploads")
    key = row(server, "Quarterly")["id"]
    server.store.say_magazine([key], True)
    return key


@pytest.fixture
def net(server):
    """Stands in for the internet: gives 40% of the model, and the rest when `go` is set."""
    go, layout = threading.Event(), server.app.state.layout

    def download(url, to, *, size, told, stopping, **_):
        told(size * 2 // 5)
        while not go.wait(.02):
            if stopping():
                raise Stopped("stopped")
        to.write_bytes(MODEL)
    layout.source, layout.download = Source("https://example.com/model", len(MODEL), hashlib.sha256(MODEL).hexdigest()), download
    return go


def have_model(server):
    layout = server.app.state.layout
    layout.source = Source("https://example.com/model", len(MODEL), hashlib.sha256(MODEL).hexdigest())
    layout.file().write_bytes(MODEL)


def test_the_model_is_downloaded_used_and_removed(page, server, magazine, net):
    page.goto(f"{server.url}/#/settings/panels")
    part = page.get_by_role("region", name="Columns in magazines")
    expect(part).to_contain_text("The model is not downloaded.")
    switch = part.get_by_role("switch", name="Find columns in magazines of Uploads")
    expect(switch).to_be_disabled()
    button(part, "Download, 2 MB").click()
    expect(part).to_contain_text("Downloading, 40%")
    button(part, "Cancel").click()
    expect(part).to_contain_text("The model is not downloaded.")
    button(part, "Download, 2 MB").click()
    expect(part).to_contain_text("Downloading, 40%")
    net.set()
    expect(part).to_contain_text("The model is ready.")
    switch.click()
    expect(part).to_contain_text("0 of 1 magazines done.")
    wait_until(server.store.guiding)
    slider = part.get_by_role("slider", name="How sure the finder must be of comic pages in Uploads")
    slider.focus()
    page.keyboard.press("ArrowRight")
    wait_until(lambda: server.store.sureness("uploads", "own") == 65)
    button(part, "Remove the model for magazines").click()
    expect(part).to_contain_text("Those that were found stay.")
    button(part, "Remove the model").click()
    expect(part).to_contain_text("The model is not downloaded.")
    expect(switch).not_to_be_checked()
    assert not server.store.guiding()


def test_another_file_in_the_folder_is_refused_with_the_reason(page, server, magazine, net):
    server.app.state.layout.file().write_bytes(b"something else")
    page.goto(f"{server.url}/#/settings/panels")
    part = page.get_by_role("region", name="Columns in magazines")
    expect(part.get_by_role("alert")).to_contain_text("magazine-layout.onnx is not complete, or is still being copied.")
    expect(part.get_by_role("switch")).to_be_disabled()


def test_the_page_of_a_magazine_says_how_far_it_is(page, server, magazine):
    have_model(server)
    page.goto(f"{server.url}/#/comic/{magazine}")
    button(page, "Find columns").click()
    expect(page.get_by_text("Waiting to find columns.")).to_be_visible()
    comic = server.store.claim_magazine()
    server.store.columns_page_done(comic, 1, 3)
    page.reload()
    expect(page.get_by_text("Finding columns, 1 of 3 pages.")).to_be_visible()
    expect(page.get_by_role("progressbar", name="Finding columns")).to_have_js_property("value", 1)
    read_magazine(server.store, server.folders, comic, Looker(), None)
    expect(fact(page, "Columns")).to_have_text("Found.", timeout=8000)
    expect(button(page, "Find columns again")).to_be_visible()
    answered(page)


# --- the reader ---

LEFT, RIGHT = {"x": .08, "y": .1, "w": .4, "h": .8, "text": True}, {"x": .52, "y": .1, "w": .4, "h": .8, "text": True}
PANELS = [{"x": .02, "y": 0, "w": .96, "h": .5}, {"x": .02, "y": .5, "w": .96, "h": .5}]
SIZE = {"width": 900, "height": 1200, "reason": ""}
PAGES = [{"name": "0.png", **SIZE, "mode": "columns", "pieces": [LEFT, RIGHT]}, {"name": "1.png", **SIZE, "mode": "full", "reason": "many"},
         {"name": "2.png", **SIZE, "mode": "panels", "sure": .9, "panels": PANELS}]


def give_columns(server, magazine):
    """A page with two columns, one that the finder is not sure of, and a comic page."""
    server.store.ask_columns(magazine)
    server.store.finish_columns(server.store.claim_magazine(), {"schema": 1, "finder": "layout-1", "pages": PAGES})


@pytest.fixture
def found(server, magazine):
    give_columns(server, magazine)
    return magazine


def step(page):
    """What the step on the screen shows, as left and top in percent of the page, or None in page width. Once it stands still."""
    hole, before = page.locator(".hole"), None
    while (now := page.locator(".stage").bounding_box()) != before:
        page.wait_for_timeout(60)
        before = now
    return None if "off" in hole.get_attribute("class") else tuple(round(float(hole.evaluate(f"e => e.style.{side}").rstrip("%"))) for side in ("left", "top"))


def hush(page):
    page.mouse.click(page.viewport_size["width"] / 2, page.viewport_size["height"] / 2)
    expect(page.locator(".reader.hushed")).to_have_count(1)


def view(page):
    return page.get_by_role("group", name="View")


def chosen(page):
    return view(page).locator("[aria-pressed=true]")


def test_it_goes_down_each_column_and_back(page, server, found):
    read(page, server, "Quarterly")
    expect(chosen(page)).to_have_text("Columns")
    hush(page)
    way = [(where(page), step(page))]
    assert way[0] == ("Page 1 of 3", (8, 10))
    column = page.locator(".hole").bounding_box()
    assert round(column["width"]) == 700 and column["y"] >= 0
    while way[-1] != ("Page 3 of 3", (2, 50)) and len(way) < 20:
        page.keyboard.press("ArrowRight")
        way.append((where(page), step(page)))
    first = [at for name, at in way if name == "Page 1 of 3"]
    lefts, rights = [top for left, top in first if left == 8], [top for left, top in first if left == 52]
    assert len(lefts) == len(rights) == 3 and lefts == rights == sorted(lefts) and first[:3] == [(8, top) for top in lefts]
    assert [at for name, at in way if name == "Page 2 of 3"][0] is None        # page width, which goes down in steps too
    assert [at for name, at in way if name == "Page 3 of 3"] == [(2, 0), (2, 50)]


def test_back_goes_to_the_end_of_the_page_before(page, server, found):
    read(page, server, "Quarterly")
    hush(page)
    for _ in range(6):
        page.keyboard.press("ArrowRight")
        step(page)
    assert where(page) == "Page 2 of 3"
    page.keyboard.press("ArrowLeft")
    assert where(page) == "Page 1 of 3"
    left, top = step(page)
    assert left == 52 and top > 30
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    assert step(page) == (8, top)


def test_the_buttons_leave_no_line_out(page, server, found):
    """The controls stay with them, and cover some of a step."""
    page.set_viewport_size({"width": 390, "height": 844})
    read(page, server, "Quarterly")
    seen = []
    for _ in range(12):
        step(page)
        sheet, upper, lower = (page.locator(one).bounding_box() for one in (".stage", ".controls.upper", ".controls.lower"))
        hole = page.locator(".hole").bounding_box()
        if where(page) != "Page 1 of 3" or step(page)[0] != 8:
            break
        top, bottom = max(hole["y"], upper["y"] + upper["height"]), min(hole["y"] + hole["height"], lower["y"])
        seen.append(((top - sheet["y"]) / sheet["height"], (bottom - sheet["y"]) / sheet["height"]))
        page.get_by_role("button", name="Next", exact=True).click()
    assert seen[0][0] <= .101 and seen[-1][1] >= .899
    assert all(after[0] <= before[1] for before, after in zip(seen, seen[1:]))


def test_a_first_step_only_puts_the_controls_away_if_they_cover_lines(page, server, found):
    page.set_viewport_size({"width": 390, "height": 844})
    read(page, server, "Quarterly")
    first = step(page)
    page.keyboard.press("ArrowRight")
    expect(page.locator(".reader.hushed")).to_have_count(1)
    assert step(page) == first
    page.keyboard.press("ArrowRight")
    assert step(page) != first


def test_a_button_after_a_zoom_by_hand_leaves_no_line_out(page, server, found):
    read(page, server, "Quarterly")
    first = step(page)
    page.mouse.move(720, 400)
    page.mouse.wheel(0, -300)
    page.wait_for_timeout(200)
    page.get_by_role("button", name="Next", exact=True).click()
    now = step(page)
    hole, upper, lower = (page.locator(one).bounding_box() for one in (".hole", ".controls.upper", ".controls.lower"))
    assert now == first and abs(hole["y"] + hole["height"] - lower["y"]) < 3 and hole["y"] + hole["height"] * .2 > 0


def test_the_same_lines_stay_when_the_screen_is_turned(page, server, found):
    page.set_viewport_size({"width": 844, "height": 390})
    read(page, server, "Quarterly")
    hush(page)
    for _ in range(4):
        page.keyboard.press("ArrowRight")
        before = step(page)
    assert before[0] == 8 and before[1] > 40
    page.set_viewport_size({"width": 390, "height": 844})
    left, top = step(page)
    hole, size = page.locator(".hole").bounding_box(), page.locator(".stage").bounding_box()["height"]
    assert left == 8 and top - 20 < before[1] < top + 100 * hole["height"] / size
    assert hole["x"] >= 0 and hole["x"] + hole["width"] <= 390


def test_the_place_stays_however_often_the_screen_changes(page, server, found):
    page.set_viewport_size({"width": 1440, "height": 860})
    read(page, server, "Quarterly")
    hush(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    before = step(page)
    assert before[0] == 8 and before[1] > 40
    for height in range(850, 790, -10):
        page.set_viewport_size({"width": 1440, "height": height})
        assert abs(step(page)[1] - before[1]) < 8
    page.set_viewport_size({"width": 390, "height": 844})
    step(page)
    page.set_viewport_size({"width": 1440, "height": 860})
    assert step(page) == before


def test_the_place_is_the_page(page, server, found):
    read(page, server, "Quarterly")
    hush(page)
    for _ in range(2):
        page.keyboard.press("ArrowRight")
        step(page)
    page.keyboard.press("b")
    wait_until(lambda: [(m["page"], m["panel"]) for m in server.store.bookmarks("admin", found)] == [(0, 0)])
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_have_count(0)
    with server.store.db() as db:
        wait_until(lambda: [tuple(r) for r in db.execute("SELECT page, panel FROM progress WHERE comic_id=?", (found,))] == [(0, 0)])
    read(page, server, "Quarterly")
    assert step(page) == (8, 10)


def test_the_setting_and_the_view_of_a_series(page, server, found):
    page.goto(f"{server.url}/#/settings/reading")
    switch = page.get_by_role("switch", name="Go down the columns, where they were found")
    expect(switch).to_be_checked()
    switch.click()
    read(page, server, "Quarterly")
    expect(chosen(page)).to_have_text("Page width")
    assert step(page) is None
    button(view(page), "Columns").click()
    assert step(page) == (8, 10)
    page.get_by_role("button", name="More", exact=True).click()
    page.get_by_role("checkbox", name="Always this view for this comic").check()
    with server.store.db() as db:
        wait_until(lambda: [r["view"] for r in db.execute("SELECT view FROM views")] == ["columns"])
    answered(page)
    read(page, server, "Quarterly")
    page.reload()
    listening(page)
    expect(chosen(page)).to_have_text("Columns")


def test_without_columns_there_is_no_such_view(page, server, magazine):
    read(page, server, "Quarterly")
    expect(chosen(page)).to_have_text("Page width")
    expect(button(view(page), "Columns")).to_have_count(0)


def test_auto_read_goes_down_the_columns(page, server, found):
    page.clock.install()
    page.goto(server.url)
    again_with(page, speed=3)
    read(page, server, "Quarterly")
    page.get_by_role("button", name="Auto-read", exact=True).click()
    lefts = []
    while "left: 52%" not in (now := page.locator(".hole").get_attribute("style")) and len(lefts) < 20:
        lefts.append(now)
        page.clock.fast_forward(4000)       # a step takes 11.5 seconds, at this speed a third of it
        page.wait_for_timeout(100)
    assert len(set(lefts)) == 3 and where(page) == "Page 1 of 3"


def test_an_offline_copy_has_the_columns(page, server, found):
    page.goto(server.url)
    keep(page, server, "Quarterly")
    page.context.set_offline(True)
    page.goto(f"{server.url}/#/read/{found}")
    listening(page)
    expect(chosen(page)).to_have_text("Columns")
    hush(page)
    assert step(page) == (8, 10)
    page.keyboard.press("ArrowRight")
    assert step(page)[1] > 10
    page.context.set_offline(False)
    page.problems[:] = [p for p in page.problems if "ERR_INTERNET_DISCONNECTED" not in p]


def turn(page, key):
    with page.expect_response("**/place"):
        page.keyboard.press(key)
    page.wait_for_timeout(300)


def test_an_offline_copy_that_cannot_be_renewed_is_tried_again_only_later(page, server, magazine):
    page.clock.install()
    page.goto(server.url)
    keep(page, server, "Quarterly")
    give_columns(server, magazine)
    tried = []

    def refuse(route):
        if route.request.resource_type == "fetch":
            tried.append(1)
            return route.fulfill(status=500)
        route.continue_()
    page.route("**/pages/0?*", refuse)
    def again(response):       # it comes after the place was saved and the comic was asked for, which can take a while
        return "/pages/0?" in response.url and response.status == 500
    with page.expect_response(again):
        read(page, server, "Quarterly")
        button(view(page), "Full page").click()
        for key in ("ArrowRight", "ArrowRight", "ArrowLeft", "ArrowRight"):
            turn(page, key)
    answered(page)
    assert len(tried) == 1
    page.clock.fast_forward(11 * 60_000)
    with page.expect_response(again):
        turn(page, "ArrowLeft")
    answered(page)
    assert len(tried) == 2
    page.problems.clear()


def test_columns_that_are_found_while_a_copy_is_renewed_come_after_it(page, server, magazine):
    kept = "() => Object.values(localStorage).filter((v) => v.includes('cover_version')).flatMap((v) => JSON.parse(v).comics).map((c) => [c.magazine, c.columns])[0]"
    server.store.say_magazine([magazine], False)
    page.goto(server.url)
    keep(page, server, "Quarterly")
    server.store.say_magazine([magazine], True)
    held = []
    page.route("**/pages/0?*", lambda route: held.append(route) if route.request.resource_type == "fetch" and not held else route.continue_())
    read(page, server, "Quarterly")
    button(view(page), "Full page").click()
    turn(page, "ArrowRight")
    wait_until(lambda: page.wait_for_timeout(50) or held)
    give_columns(server, magazine)
    turn(page, "ArrowRight")
    held[0].continue_()
    wait_until(lambda: page.evaluate(kept)[0])
    assert page.evaluate(kept) == [True, False]
    turn(page, "ArrowLeft")
    wait_until(lambda: page.evaluate(kept) == [True, True])
