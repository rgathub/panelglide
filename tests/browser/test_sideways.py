"""A phone on its side: wide, but not high."""
import pytest

from test_reader import browser, expect, listening, page, row, server, sign_in, tap  # noqa: F401

pytestmark = pytest.mark.browser
PLACES = ["Home", "Library", "Series", "Collections", "Authors", "Stats"]


@pytest.fixture(params=[(667, 320), (850, 340), (930, 400)], ids=str)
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
        phone.wait_for_timeout(250)
        assert phone.evaluate("document.documentElement.scrollWidth") <= phone.viewport_size["width"], name


def test_the_reader_leaves_room_for_the_page(phone, server):
    phone.goto(f"{server.url}/#/read/{row(server, 'West 1')['id']}")
    expect(phone.get_by_label("Page", exact=True)).to_be_visible()
    upper, lower = (phone.locator(f".controls.{n}").bounding_box()["height"] for n in ("upper", "lower"))
    assert upper + lower <= phone.viewport_size["height"] / 3
    for name in ("Back", "Next", "Full page", "Right to left", "Fix panels"):
        assert whole(phone, phone.locator(".reader").get_by_role("button", name=name, exact=True)), name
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
