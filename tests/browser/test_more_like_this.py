"""More like this, on a title's page."""
import pytest

from test_reader import browser, expect, page, row, server  # noqa: F401

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("width", [1440, 375])
def test_the_row(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    me = server.store.user("admin")
    server.store.edit(me, [row(server, t)["id"] for t in ("Plain", "East 1")], lambda i, now: {"authors": ["Ann"], "characters": ["Mask"]})
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    alike = page.get_by_role("region", name="More like this")
    alike.scroll_into_view_if_needed()
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    alike.get_by_role("link", name="East 1").first.click()
    expect(page.get_by_role("heading", name="East 1", level=1)).to_be_visible()


def test_no_row_without_any(page, server):
    server.store.edit(server.store.user("admin"), [row(server, "Plain")["id"]], lambda i, now: {"authors": ["Ann"]})
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    expect(page.get_by_role("heading", name="Plain", level=1)).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.get_by_role("region", name="More like this")).to_have_count(0)
