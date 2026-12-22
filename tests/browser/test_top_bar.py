"""The buttons at the top right: stats, upload, settings, and who is signed in."""
import pytest

from test_reader import browser, expect, page, row, server, sign_in  # noqa: F401
from test_users import NEW, make_kid, sign_out

pytestmark = pytest.mark.browser


def tools(page):
    return page.get_by_role("navigation", name="You and this server")


def test_each_leads_to_its_page(page, server):
    links = tools(page).get_by_role("link")
    assert links.evaluate_all("all => all.map((a) => a.getAttribute('aria-label'))") == ["Stats", "Upload", "Settings", "Account of admin"]
    expect(tools(page)).to_have_text("admin")
    for name, heading in (("Stats", "Stats"), ("Upload", "Upload to Comics"), ("Settings", "Panel finder"), ("Account of admin", "Account")):
        tools(page).get_by_role("link", name=name).click()
        expect(page.get_by_role("heading", name=heading, exact=True).first).to_be_visible()
        assert tools(page).locator("[aria-current]").evaluate_all("all => all.map((a) => a.getAttribute('aria-label'))") == [name]
    expect(page.get_by_role("navigation", name="Main").get_by_role("link", name="Stats")).to_have_count(0)       # not twice


def test_without_the_right_to_upload(page, server):
    make_kid(server, "Plain")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(tools(page)).to_have_text("Kid")
    expect(tools(page).get_by_role("link", name="Settings")).to_be_visible()
    expect(tools(page).get_by_role("link", name="Upload")).to_have_count(0)


@pytest.mark.parametrize("width,height", [(1440, 800), (1024, 700), (760, 900), (721, 900), (375, 812), (320, 640), (812, 375)])
def test_it_fits(page, server, width, height):
    with server.store.db() as db:
        db.execute("UPDATE users SET name='A user with quite a long name' WHERE id='admin'")
    page.set_viewport_size({"width": width, "height": height})
    page.reload()
    expect(page.get_by_role("combobox", name="Search")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    boxes = page.locator("header.top > *, header.top nav > *").evaluate_all(
        "all => all.filter((e) => e.offsetWidth && !e.matches('nav')).map((e) => { const b = e.getBoundingClientRect(); return [b.left, b.right]; })")
    assert all(a[1] <= b[0] + 1 for a, b in zip(boxes, boxes[1:])) and boxes[-1][1] <= width
    assert page.get_by_role("combobox", name="Search").bounding_box()["width"] >= 110
