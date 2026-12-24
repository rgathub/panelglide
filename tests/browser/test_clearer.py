"""Screens that say more with less: covers, search, series, the reader's controls, stats and the panel finder."""
import io
import re

import pytest
from PIL import Image
from test_covers import button, shelf
from test_editing import open_form
from test_reader import browser, expect, listening, page, read, row, server, sign_in, wait_until  # noqa: F401 (fixtures)

pytestmark = pytest.mark.browser


def picture(page, size):
    out = io.BytesIO()
    Image.new("RGB", size, (200, 80, 40)).save(out, "PNG")
    page.route("**/cover?*", lambda route: route.fulfill(body=out.getvalue(), content_type="image/png"))
    page.reload()


def inside(small, big, slack=1):
    a, b = small.bounding_box(), big.bounding_box()
    return (a["x"] >= b["x"] - slack and a["y"] >= b["y"] - slack and a["x"] + a["width"] <= b["x"] + b["width"] + slack
            and a["y"] + a["height"] <= b["y"] + b["height"] + slack)


def test_a_card_has_the_author_and_a_state_only_when_it_matters(page, server):
    page.goto(f"{server.url}/#/library")
    card = page.locator(".grid .card").and_(page.get_by_title("Waiting", exact=True))
    expect(card.locator("small").last).to_have_text("Author")
    for change, said in (("state='processing'", "Finding panels"), ("state='failed'", "Failed"), ("missing=1", "File missing")):
        with server.store.db() as db:
            db.execute(f"UPDATE comics SET {change} WHERE title='Waiting'")
        page.reload()
        expect(card.locator("small").last).to_have_text(said)


@pytest.mark.parametrize("look", ["Slate", "Wood"])
@pytest.mark.parametrize("size", [(1440, 860), (375, 812), (812, 375)], ids=str)
def test_a_wide_cover_has_more_room_and_keeps_its_buttons_inside(page, server, look, size):
    page.goto(f"{server.url}/#/settings/reading")
    button(page, look).click()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    for place, usual in (("", 150), ("library", 150)):
        page.goto(f"{server.url}/#/{place}")
        picture(page, (900, 280))
        holder = page.locator(".holder.one").filter(has=page.get_by_title("Plain", exact=True)).first
        cover = holder.locator(".cover")
        wait_until(lambda: cover.bounding_box()["width"] > (usual if size[0] > 1000 else 104) * 1.7)
        b = cover.bounding_box()
        assert abs(b["height"] - b["width"] * 280 / 900) <= 1.5
        cover.scroll_into_view_if_needed()
        page.mouse.move(2, 2)
        b = cover.bounding_box()
        page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        expect(holder.get_by_role("checkbox")).to_be_visible()
        for name in ("Read Plain", "Edit Plain", "More for Plain"):
            assert inside(holder.get_by_role("button", name=name, exact=True), cover), (place, name)
        assert inside(holder.get_by_role("checkbox"), cover)
        boxes = [holder.get_by_role("button", name=n, exact=True).bounding_box() for n in ("Edit Plain", "More for Plain")]
        assert boxes[0]["x"] + boxes[0]["width"] <= boxes[1]["x"] or boxes[0]["y"] + boxes[0]["height"] <= boxes[1]["y"]
        assert page.evaluate("document.documentElement.scrollWidth") <= size[0]


def test_a_series_has_two_buttons_and_a_menu(page, server):
    page.goto(f"{server.url}/#/series/west")
    bar = page.locator(".bar")
    expect(bar.get_by_role("link", name="Read #1")).to_be_visible()
    expect(bar.get_by_role("button")).to_have_count(2)
    more = bar.get_by_role("button", name="More for West")
    more.click()
    box = page.get_by_role("dialog", name="More for West")
    for name in ("Left to right", "Tags", "Age rating", "Mark all as finished", "Mark all as unread"):
        expect(box.get_by_role("button", name=name)).to_be_visible()
    box.get_by_role("button", name="Right to left").click()
    expect(box.get_by_role("button", name="Right to left")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    expect(more).to_be_focused()


def test_the_cover_tab_shows_the_cover(page, server):
    key = open_form(page, server, "West 1")
    page.get_by_role("tab", name="Cover").click()
    now = page.get_by_alt_text("The cover now")
    expect(now).to_have_attribute("src", re.compile(f"^/api/comics/{key}/cover"))
    wait_until(lambda: now.evaluate("e => e.naturalWidth") > 0)
    button(page, "Choose a page").click()
    page.get_by_label("Page 2").check()
    expect(page.get_by_alt_text("The new cover")).to_have_attribute("src", re.compile(f"^/api/comics/{key}/pages/1"))
    page.get_by_label("Found", exact=True).check()
    expect(now).to_be_visible()


def test_suggestions_have_a_cover_and_say_whose_they_are(page, server):
    search = page.get_by_role("combobox", name="Search")
    search.fill("west")
    comic, series = page.get_by_role("option", name="West 1"), page.get_by_role("group", name="Series").get_by_role("option")
    expect(comic.locator("small")).to_have_text("Zoë Kravić")
    expect(series.locator("small")).to_have_text("2 volumes")
    for one in (comic, series):
        wait_until(lambda: one.locator("img").evaluate("e => e.naturalWidth") > 0)
    search.fill("zoe")
    expect(page.get_by_role("group", name="Authors").get_by_role("option").locator("small")).to_have_text("3 comics")


def test_a_phone_has_room_for_results_a_long_series_name_and_a_link(page, server):
    with server.store.db() as db:
        db.execute("UPDATE comics SET series='West of a very long name' WHERE series='West'")
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(f"{server.url}/#/series/west%20of%20a%20very%20long%20name")
    bar = page.locator(".bar")
    tops = [bar.get_by_role(r, name=n).bounding_box()["y"] for r, n in (("link", "Read #1"), ("button", "Edit details"), ("button", "More for"))]
    assert max(tops) - min(tops) <= 1
    page.get_by_role("combobox", name="Search").fill("west")
    found = page.locator("#found").bounding_box()
    assert found["x"] >= 0 and found["x"] + found["width"] <= 375
    open_form(page, server, "West 1")
    page.get_by_role("tab", name="Cover").click()
    assert page.get_by_label("Picture from a link").bounding_box()["width"] >= 180


def test_a_single_cover_is_centred_and_a_phone_has_two_in_a_row(page, server):
    page.goto(f"{server.url}/#/series")
    fan = page.locator(".fan-card").filter(has_text="East").locator(".fan")
    a, b = fan.bounding_box(), fan.locator(".slice").bounding_box()
    assert abs((a["x"] + a["width"] / 2) - (b["x"] + b["width"] / 2)) <= 1
    page.set_viewport_size({"width": 375, "height": 812})
    first, second = (page.locator(".fan-card").nth(n).bounding_box() for n in (0, 1))
    assert first["y"] == second["y"] and second["x"] > first["x"]
    a, b = fan.bounding_box(), fan.locator(".slice").bounding_box()
    assert b["x"] >= a["x"] and b["x"] + b["width"] <= a["x"] + a["width"]


def test_the_reader_says_when_there_are_no_panels_yet(page, server):
    page.goto(f"{server.url}/#/read/{row(server, 'Waiting')['id']}")
    listening(page)
    controls = page.locator(".controls.lower")
    expect(controls.get_by_text("Panels not found yet")).to_be_visible()
    expect(controls.get_by_role("button", name="Panels", exact=True)).to_have_count(0)
    read(page, server, "West 1")
    expect(controls.get_by_role("button", name="Panels", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(controls.get_by_text("Panels not found yet")).to_have_count(0)


def test_the_menu_of_the_reader(page, server):
    read(page, server, "West 1")
    more, turn = button(page, "More"), button(page, "Right to left")
    expect(turn).to_have_count(0)
    more.click()
    expect(turn).to_be_visible()
    page.keyboard.press("Escape")       # closes only the menu
    expect(turn).to_have_count(0)
    expect(page.locator(".reader")).to_be_visible()
    more.click()
    page.keyboard.press("ArrowRight")
    expect(turn).to_have_count(0)
    page.keyboard.press("m")
    expect(turn).to_have_count(0)       # it does not come back with the controls


@pytest.mark.parametrize("width", [360, 375, 430])
def test_the_reader_on_a_phone_leaves_the_page_in_view(page, server, width):
    page.set_viewport_size({"width": width, "height": 812})
    read(page, server, "West 1")
    upper, lower = (page.locator(f".controls.{n}").bounding_box()["height"] for n in ("upper", "lower"))
    assert upper + lower <= 812 * .22
    assert inside(button(page, "Fix panels"), page.locator(".reader"))
    button(page, "More").click()
    for name in ("Left to right", "Right to left"):
        assert inside(button(page, name), page.locator(".reader")), name


def test_short_fields_share_a_row_on_a_computer(page, server):
    open_form(page, server, "West 1")
    at = lambda name: page.get_by_role("group", name=name, exact=True).bounding_box()
    assert at("Series")["y"] == at("Number in the series")["y"] and at("Publisher")["y"] == at("Year")["y"]
    page.set_viewport_size({"width": 375, "height": 812})
    assert at("Series")["y"] < at("Number in the series")["y"] < at("Publisher")["y"] < at("Year")["y"]


def test_a_little_reading_is_a_low_bar_and_uncounted_pages_are_not_zero(page, server):
    server.store.add_reading("admin", row(server, "West 1")["id"], 6, 1)
    page.goto(f"{server.url}/#/stats")
    for bars in (page.locator(".week:not(.months) i"), page.locator(".months i")):
        tall = lambda: max(bars.evaluate_all("all => all.map((e) => e.getBoundingClientRect().height)"))
        expect(bars.first).to_be_attached()
        assert 0 < tall() <= 13
    library = page.locator("section").filter(has=page.get_by_role("heading", name="Library", exact=True))
    expect(library).to_contain_text("Pages of 4 of the 5 comics. The others are counted when their panels are found.")
    with server.store.db() as db:
        db.execute("UPDATE comics SET page_count=0")
    page.reload()
    expect(library).to_contain_text("Pages are counted when panels are found.")
    expect(library.locator("dt", has_text="Pages")).to_have_count(0)


def test_discover_is_left_out_when_all_of_it_is_on_recently_added(page, server):
    expect(shelf(page)).to_be_visible()
    expect(shelf(page, "Discover")).to_have_count(0)


@pytest.mark.parametrize("width", [320, 360, 375, 430])
@pytest.mark.parametrize("title", ["West 1", "East 1", "Waiting"])
def test_the_menu_of_the_reader_is_on_the_screen(page, server, title, width):
    page.set_viewport_size({"width": width, "height": 700})
    page.goto(f"{server.url}/#/read/{row(server, title)['id']}")
    listening(page)
    fix = button(page, "Fix panels")
    if title == "Waiting":
        expect(fix).to_have_count(0)
    else:       # at the top right, for a comic from right to left too
        assert inside(fix, page.locator(".reader"), 0)
        b = fix.bounding_box()
        assert b["y"] < 60 and b["x"] + b["width"] > width - 30
    button(page, "More").click()
    for name in ("Left to right", "Right to left"):
        assert inside(button(page, name), page.locator(".reader"), 0), name


@pytest.mark.parametrize("size", [(375, 812), (667, 320), (1440, 860)], ids=str)
def test_a_wide_cover_among_series_keeps_its_buttons_inside(page, server, size):
    page.goto(f"{server.url}/#/library")
    button(page, "Group series").click()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    picture(page, (1200, 300))
    holder = page.locator(".holder.one").filter(has=page.get_by_title("Plain", exact=True))
    cover = holder.locator(".cover")
    wait_until(lambda: cover.get_attribute("class") == "cover broad")
    holder.scroll_into_view_if_needed()
    holder.hover(force=True)
    more = holder.get_by_role("button", name="More for Plain")
    expect(more).to_be_visible()
    a, b = cover.bounding_box(), holder.bounding_box()
    assert abs(a["width"] - b["width"]) <= 1
    m = more.bounding_box()
    assert m["x"] >= a["x"] and m["x"] + m["width"] <= a["x"] + a["width"]


def test_a_refused_change_to_a_series_is_said_after_its_menu_is_closed(page, server):
    page.goto(f"{server.url}/#/series/west")
    held = []
    page.route("**/api/series/direction", held.append)
    button(page, "More for West").click()
    button(page, "Right to left").click()
    wait_until(lambda: page.wait_for_timeout(50) or held)
    page.keyboard.press("Escape")
    held[0].fulfill(status=400, json={"detail": "Not now"})
    expect(page.get_by_role("alert")).to_have_text("Not now")
    button(page, "More for West").click()
    expect(page.get_by_role("alert")).to_have_count(0)      # an old problem
    page.problems.clear()       # the browser logs the refusal


def test_the_buttons_of_a_series_are_reached_in_the_order_they_are_seen(page, server):
    page.goto(f"{server.url}/#/series/west")
    for size in ((1440, 860), (375, 812)):
        page.set_viewport_size({"width": size[0], "height": size[1]})
        expect(button(page, "More for West")).to_be_visible()
        seen = page.locator(".bar a, .bar button").evaluate_all("all => all.map((e) => e.getBoundingClientRect().x)")
        assert len(seen) == 3 and seen == sorted(seen)
