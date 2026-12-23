"""A phone on its side: wide, but not high."""
import pytest

from test_reader import browser, expect, listening, page, row, server, sign_in, tap  # noqa: F401

pytestmark = pytest.mark.browser
PLACES = ["Home", "Library", "Series", "Collections", "Authors", "Stats"]


@pytest.fixture(params=[(568, 320), (667, 320), (850, 340), (930, 400)], ids=str)
def phone(browser, server, request):
    context = browser.new_context(viewport={"width": request.param[0], "height": request.param[1]}, has_touch=True, is_mobile=True, reduced_motion="reduce")
    page = context.new_page()
    page.goto(server.url)
    sign_in(page)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    yield page
    context.close()


def whole(page, thing):
    """All of it is on the screen."""
    b, size = thing.bounding_box(), page.viewport_size
    return b["x"] >= 0 and b["y"] >= 0 and b["x"] + b["width"] <= size["width"] + .5 and b["y"] + b["height"] <= size["height"] + .5


def test_every_place_is_in_reach(phone, server):
    menu = phone.get_by_role("navigation", name="Main")
    for name in PLACES:
        assert whole(phone, menu.get_by_role("link", name=name, exact=True)), name
    assert whole(phone, phone.get_by_role("link", name="Settings"))
    menu.get_by_role("link", name="Stats", exact=True).tap()
    expect(phone.locator(".stats h1").first).to_be_visible()


def test_a_shelf_fits_and_nothing_sticks_out(phone, server):
    assert whole(phone, phone.locator(".row").first)
    assert whole(phone, phone.get_by_role("heading", name="Recently added"))
    key = row(server, "West 1")["id"]
    for name in ("", "library", "series/west", f"comic/{key}", "settings", "settings/users", "stats", "upload"):
        phone.goto(f"{server.url}/#/{name}")
        expect(phone.locator("main").locator("h1, h2").filter(visible=True).first).to_be_visible()
        assert phone.evaluate("document.documentElement.scrollWidth") <= phone.viewport_size["width"], name


def test_the_reader_leaves_room_for_the_page(phone, server):
    phone.goto(f"{server.url}/#/read/{row(server, 'West 1')['id']}")
    expect(phone.get_by_label("Page", exact=True)).to_be_visible()
    upper, lower = (phone.locator(f".controls.{n}").bounding_box()["height"] for n in ("upper", "lower"))
    assert upper + lower <= phone.viewport_size["height"] / 3
    for name in ("Back", "Next", "Full page", "More", "Right to left", "Fix panels"):
        one = phone.locator(".reader").get_by_role("button", name=name, exact=True)
        assert whole(phone, one), name
        if name == "More":
            one.tap()
    expect(phone.locator(".controls").get_by_text("Page 1 of 3, panel 1 of 4").filter(visible=True)).to_have_count(1)


def test_the_menu_of_a_cover_fits(phone, server):
    phone.get_by_role("button", name="More for Plain").first.tap()
    box = phone.get_by_role("dialog", name="More for Plain")
    for name in ("Edit details", "Select", "Mark as finished", "Match", "Collections", "Tags"):
        assert whole(phone, box.get_by_role("button", name=name, exact=True)), name


def test_turning_it_changes_the_layout(phone, server):
    size = phone.viewport_size
    phone.set_viewport_size({"width": size["height"], "height": size["width"]})
    more = phone.get_by_role("link", name="More", exact=True)
    expect(more).to_be_visible()
    phone.set_viewport_size(size)
    expect(more).to_be_hidden()
    expect(phone.get_by_role("navigation", name="Main").get_by_role("link", name="Authors")).to_be_visible()


def test_search_results_stay_on_the_screen(phone, server):
    phone.get_by_label("Search").fill("west")
    found = phone.locator("#found")
    expect(found).to_be_visible()
    b = found.bounding_box()
    assert b["x"] >= 0 and b["x"] + b["width"] <= phone.viewport_size["width"]


def test_the_reader_from_right_to_left(phone, server):
    phone.goto(f"{server.url}/#/read/{row(server, 'East 1')['id']}")
    expect(phone.get_by_label("Page", exact=True)).to_be_visible()
    for name in ("Back", "Next", "Full page", "More", "Right to left", "Fix panels"):
        one = phone.locator(".reader").get_by_role("button", name=name, exact=True)
        assert whole(phone, one), name
        if name == "More":
            one.tap()


def test_the_settings_menu_scrolls_beside_a_long_section(phone, server):
    if phone.viewport_size["width"] <= 720:
        pytest.skip("the menu is a page of its own")
    phone.goto(server.url + "/#/settings")
    menu = phone.locator(".sections > nav")
    expect(menu).to_be_visible()
    phone.evaluate("document.querySelector('.sections > div').style.minHeight = '1500px'; scrollTo(0, 300)")
    link = menu.get_by_role("link", name="Tags")
    link.evaluate("(a) => { a.closest('nav').scrollTop = 1000; }")
    assert whole(phone, link)


def test_the_save_buttons_are_at_the_bottom_of_the_window(phone, server):
    phone.get_by_role("button", name="More for Plain").first.tap()
    phone.get_by_role("button", name="Edit details", exact=True).tap()
    window = phone.locator(".edit-window")
    save, pane = window.locator(".saving"), window.locator(".pane")
    expect(save).to_be_visible()
    end = lambda thing: thing.bounding_box()["y"] + thing.bounding_box()["height"]
    assert abs(end(save) - end(pane)) <= 1.5
    window.get_by_role("textbox", name="Title", exact=True).fill("Changed")
    phone.keyboard.press("Escape")
    asked = phone.get_by_role("alertdialog")
    expect(asked).to_be_visible()
    assert whole(phone, asked)
    a, b = asked.bounding_box(), save.bounding_box()
    assert a["y"] + a["height"] <= b["y"] + 1 or a["y"] >= b["y"] + b["height"] - 1
    assert end(window) - max(end(asked), end(save)) <= 4


def test_continue_does_not_fill_the_bar(phone, server):
    phone.goto(server.url + "/#/series")
    phone.get_by_role("link", name="West").first.tap()
    bar = phone.locator(".bar")
    expect(bar.locator(".main")).to_be_visible()
    assert bar.locator(".main").bounding_box()["width"] < 250


def test_nothing_is_under_the_notch(phone, server):
    size = phone.viewport_size
    if size["width"] < 660:
        pytest.skip("phones this small have none")
    phone.context.new_cdp_session(phone).send("Emulation.setSafeAreaInsetsOverride", {"insets": {"left": 44, "right": 44, "bottom": 21}})
    def clear(thing):
        b = thing.bounding_box()
        return b["x"] >= 44 and b["x"] + b["width"] <= size["width"] - 43.5 and b["y"] + b["height"] <= size["height"] - 20.5
    phone.goto(server.url + "/#/library")
    phone.get_by_role("button", name="Select", exact=True).tap()
    phone.get_by_role("checkbox", name="Plain").check()
    for b in phone.locator(".selecting button").filter(visible=True).all():
        assert clear(b), b.text_content()
    phone.keyboard.press("Escape")
    phone.get_by_role("button", name="More for Plain").first.tap()
    assert clear(phone.locator(".cover-menu"))
    phone.get_by_role("button", name="Edit details", exact=True).tap()
    assert clear(phone.locator(".edit-window"))


def test_an_icon_says_what_it_is(phone, server):
    for name in PLACES:
        expect(phone.get_by_role("navigation", name="Main").get_by_role("link", name=name, exact=True)).to_have_attribute("title", name)
