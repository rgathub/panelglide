"""Settings, Activity: who changed what, for admins."""
import pytest
from screen import NEW, button, expect, make_kid, sign_in, sign_out

from panelglide import audit

pytestmark = pytest.mark.browser


def test_who_changed_what(page, server):
    for n in range(120):
        audit.record(server.store, "details", who="admin", about=f"Title {n}")
    audit.record(server.store, "trash", who="admin", key="Agent", about="West 1", count=3)
    audit.record(server.store, "library-change", who="admin", about="Manga")
    page.goto(f"{server.url}/#/settings/activity")
    rows = page.get_by_role("list", name="Activity", exact=True).get_by_role("listitem")
    expect(rows).to_have_count(100)
    expect(rows.nth(0)).to_contain_text("Changed a library Manga")
    expect(rows.nth(1)).to_contain_text("Moved to the trash West 1 and 2 more")
    expect(rows.nth(1)).to_contain_text("admin, with the key Agent")
    button(page, "Show older activity").click()
    older = page.get_by_role("list", name="Older activity").get_by_role("listitem")
    expect(older.filter(has_text="Title 0")).to_have_count(1)
    button(page, "Settings").click()
    expect(rows).to_have_count(1)
    expect(older).to_have_count(0)


def test_only_admins_have_the_page(page, server):
    make_kid(server)
    page.goto(f"{server.url}/#/settings")
    expect(page.get_by_role("link", name="Activity")).to_be_visible()
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("link", name="Account of Kid")).to_be_visible()
    page.goto(f"{server.url}/#/settings/activity")
    expect(page.get_by_role("link", name="Reading", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Activity")).to_have_count(0)
