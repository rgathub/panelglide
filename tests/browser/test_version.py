"""The version at the bottom of the menu, and the update beside it."""
import pytest
from test_reader import browser, expect, page, server  # noqa: F401 (fixtures)

from panelglide import __version__

pytestmark = pytest.mark.browser
NEW = "https://github.com/rgathub/panelglide/releases/tag/v99.0.0"


def update(page, there=True):
    def answer(route):
        got = route.fetch()
        route.fulfill(response=got, json={**got.json(), **({"update": {"version": "99.0.0", "url": NEW}} if there else {})})
    page.route("**/api/me", answer)


@pytest.mark.parametrize("size, address", [((1440, 860), "#/"), ((1440, 520), "#/"), ((390, 844), "#/more"), ((844, 390), "#/settings"), ((667, 375), "#/settings")], ids=str)
def test_the_version_and_an_update(page, server, size, address):
    update(page)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{server.url}/{address}")
    page.reload()      # the address may be the one it was at
    version, newer = page.get_by_role("link", name=f"Version {__version__}, on GitHub"), page.get_by_role("link", name="Update: version 99.0.0 is out, on GitHub")
    expect(version).to_have_count(1)
    newer.scroll_into_view_if_needed()
    expect(newer).to_be_in_viewport()
    assert newer.get_attribute("href") == NEW and version.get_attribute("href").endswith(f"/v{__version__}")
    assert newer.evaluate("e => getComputedStyle(e, '::after').content") == "none", "an arrow, as if it led to a settings page"
    others = page.locator(".rail > a, .sections > nav li a, .more a")
    box = version.bounding_box()
    for other in (o.bounding_box() for o in others.all() if o.is_visible()):
        assert other["y"] + other["height"] <= box["y"] + 1 or other["y"] >= box["y"] + box["height"] - 1 or other["x"] + other["width"] <= box["x"] + 1, other
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_without_an_update_only_the_version(page, server):
    page.goto(f"{server.url}/#/")
    expect(page.get_by_text(f"v{__version__}", exact=True)).to_be_visible()
    expect(page.get_by_text("Update", exact=True)).to_have_count(0)
