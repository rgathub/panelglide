"""Moving titles to the trash, and putting them back."""
import re
import time

import pytest
from screen import add_comic, button, expect, row, soon

from panelglide.scan import scan

pytestmark = pytest.mark.browser


@pytest.fixture
def mine(server):
    """Titles in the other library, whose files the tests may lose."""
    for title in ("One", "Two", "Three"):
        add_comic(server.uploads, title, series=title)
    scan(server.store, server.folders.mount, "uploads")
    return server


def there(server):
    return sorted(p.stem for p in server.uploads.glob("Author/*/*.cbz"))


def open_library(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_label("Library", exact=True).select_option("uploads")
    expect(page.get_by_role("heading", name="3 comics")).to_be_visible()


@pytest.mark.parametrize("width", [1440, 375])
def test_one_title_and_undo(page, mine, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(f"{mine.url}/#/comic/{row(mine, 'One')['id']}")
    button(page, "Delete").click()
    ask = page.get_by_role("group", name="Delete One")
    expect(ask).to_contain_text("One.cbz")
    expect(ask).to_contain_text("cover.jpg")
    expect(ask).to_contain_text("30 days")
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)
    button(ask, "Cancel").click()
    expect(button(page, "Delete")).to_be_focused()
    assert there(mine) == ["One", "Three", "Two"]
    button(page, "Delete").click()
    button(ask, "Move to the trash").click()
    expect(page.get_by_role("heading", name="2 comics")).to_be_visible()
    assert there(mine) == ["Three", "Two"]
    told = page.get_by_role("status").filter(has_text="One is in the trash")
    button(told, "Undo").click()
    expect(page.get_by_role("heading", name="3 comics")).to_be_visible()
    assert there(mine) == ["One", "Three", "Two"]
    expect(told).to_have_count(0)


def test_nothing_is_asked_of_a_title_that_is_gone(page, mine):
    """It waits for its panels, so its page asks every 5 seconds how far it is, also while a slow server deletes it."""
    open_library(page, mine)
    page.goto(f"{mine.url}/#/comic/{row(mine, 'One')['id']}")
    button(page, "Delete").click()
    ask = page.get_by_role("group", name="Delete One")
    expect(ask).to_contain_text("One.cbz")
    page.route("**/api/trash", lambda r: (time.sleep(5.5), r.continue_()))
    page.route("**/api/comics?**", lambda r: (time.sleep(.5), r.continue_()))        # meanwhile the library shows what it had before
    button(ask, "Move to the trash").click()
    expect(page.get_by_role("heading", name="2 comics")).to_be_visible(timeout=15_000)
    page.wait_for_load_state("networkidle")     # the fixture looks for errors


def test_several(page, mine):
    open_library(page, mine)
    button(page, "Select").click()
    bar = page.get_by_role("group", name="Selected comics")
    expect(button(bar, "Delete")).to_be_disabled()
    button(bar, "Select all 3").click()
    button(bar, "Delete").click()
    ask = page.get_by_role("group", name="Delete 3 comics")
    expect(ask).to_contain_text(re.compile(r"9 files, [\d.]+ KB"))
    page.keyboard.press("Escape")
    expect(ask).to_have_count(0)
    expect(bar).to_be_visible()
    button(bar, "Delete").click()
    # One of them cannot go when it comes to it
    expect(ask).to_contain_text("9 files")
    file = next(mine.uploads.glob("Author/Two/*.cbz"))
    file.write_bytes(file.read_bytes() + b"more")
    button(ask, "Move to the trash").click()
    expect(page.get_by_role("heading", name="1 comic")).to_be_visible()
    expect(bar).to_contain_text("Two: This file has changed")
    assert there(mine) == ["Two"]
    button(page.get_by_role("status").filter(has_text="2 titles are in the trash"), "Undo").click()
    expect(page.get_by_role("heading", name="3 comics")).to_be_visible()


@pytest.mark.parametrize("width", [1440, 375])
def test_the_trash_in_settings(page, mine, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(mine.url + "/#/settings/trash")
    expect(page.get_by_text("The trash is empty")).to_be_visible()
    trash = page.request.post(mine.url + "/api/trash", data={"comics": [row(mine, t)["id"] for t in ("One", "Two", "Three")]})
    assert len(trash.json()["moved"]) == 3
    page.reload()
    listed = page.get_by_role("list", name="In the trash")
    one = listed.get_by_role("listitem").filter(has_text="One")
    expect(one).to_contain_text("30 days left")
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)
    page.get_by_role("button", name="Put One back").click()
    expect(one).to_have_count(0)
    assert there(mine) == ["One"]
    page.get_by_role("button", name="Delete Two for good").click()
    expect(listed).to_contain_text("cannot be undone")
    button(listed, "Delete for good").click()
    expect(listed.get_by_role("listitem")).to_have_count(1)
    button(page, "Empty the trash").click()
    button(page, "Delete 1 title for good").click()
    expect(page.get_by_text("The trash is empty")).to_be_visible()
    assert there(mine) == ["One"] and not (mine.uploads / ".panelglide-trash").exists()


def test_why_one_cannot_be_deleted(page, mine):
    file = next(mine.uploads.glob("Author/Two/*.cbz"))
    file.write_bytes(file.read_bytes() + b"more")
    page.goto(f"{mine.url}/#/comic/{row(mine, 'Two')['id']}")
    button(page, "Delete").click()
    expect(page.get_by_role("group", name="Delete Two")).to_contain_text("This file has changed")
    expect(button(page, "Move to the trash")).to_be_disabled()
