"""Bookmarks in the reader, on a comic's page and on their own screen."""
import pytest
from test_reader import browser, expect, listening, page, row, server, wait_until  # noqa: F401 (fixtures)

pytestmark = pytest.mark.browser


def read(page, server, title="West 1"):
    comic = row(server, title)["id"]
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.get_by_role("region", name=title).get_by_text("Page 1 of 3, panel 1 of 4").first).to_be_attached()
    listening(page)
    return comic


def stored(server):
    return [(m["page"], m["panel"], m["note"]) for m in reversed(server.store.bookmarks("admin"))]


def test_mark_with_a_note_and_open_it_again(page, server):
    comic = read(page, server)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("b")
    note = page.get_by_label("Note", exact=True)
    expect(note).to_be_focused()
    wait_until(lambda: stored(server) == [(0, 1, "")])
    note.fill("bam the bm")          # letters that are keys of the reader
    page.keyboard.type(" m")
    page.get_by_role("button", name="Save note").click()
    wait_until(lambda: stored(server) == [(0, 1, "bam the bm m")])
    expect(page.get_by_role("button", name="Bookmark", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".slide i")).to_have_count(1)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("m")
    expect(page.get_by_role("button", name="Bookmark", exact=True)).to_have_attribute("aria-pressed", "false")
    wait_until(lambda: row(server, "West 1")["panel"] == 2)

    page.goto(f"{server.url}/#/comic/{comic}")
    marks = page.get_by_role("region", name="Bookmarks")
    expect(marks).to_contain_text("bam the bm m")
    marks.get_by_role("link", name="Open page 1").click()
    expect(page.get_by_role("status").filter(has_text="Page 1 of 3, panel 2 of 4")).to_be_attached()
    page.wait_for_timeout(900)
    assert row(server, "West 1")["panel"] == 2          # looking does not move the place
    page.keyboard.press("ArrowLeft")
    wait_until(lambda: row(server, "West 1")["panel"] == 0)


def test_pressing_again_removes_and_escape_only_closes_the_note(page, server):
    read(page, server)
    button = page.get_by_role("button", name="Bookmark", exact=True)
    button.click()
    expect(page.get_by_label("Note", exact=True)).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_label("Note", exact=True)).to_have_count(0)
    expect(button).to_have_attribute("aria-pressed", "true")
    button.click()
    expect(button).to_have_attribute("aria-pressed", "false")
    wait_until(lambda: stored(server) == [])


def test_all_bookmarks(page, server):
    for title, at, note in (("West 1", 1, "First"), ("Plain", 2, "Second")):
        server.store.bookmark("admin", row(server, title)["id"], at, 0, note)
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Bookmarks").click()
    expect(page.get_by_role("heading", name="2 bookmarks")).to_be_visible()
    items = page.locator(".marks li")
    expect(items.nth(0)).to_contain_text("Plain")
    expect(items.nth(1)).to_contain_text("West 1")
    page.get_by_role("button", name="Change the note of Plain, page 3").click()
    page.get_by_label("Note", exact=True).fill("Changed")
    page.get_by_role("button", name="Save note").click()
    expect(items.nth(0)).to_contain_text("Changed")
    page.get_by_role("button", name="Remove the bookmark of West 1, page 2").click()
    expect(page.get_by_role("heading", name="1 bookmark", exact=True)).to_be_visible()
    assert stored(server) == [(2, 0, "Changed")]


@pytest.mark.parametrize("size", [(375, 812), (812, 375)])
def test_the_note_fits_a_phone(page, server, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    read(page, server)
    page.keyboard.press("b")
    for part in (page.get_by_label("Note", exact=True), page.get_by_role("button", name="Save note"), page.get_by_role("button", name="Next"), page.get_by_role("button", name="Bookmark", exact=True)):
        box = part.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= size[0] and box["y"] >= 0 and box["y"] + box["height"] <= size[1]
    lower, note = page.locator(".controls.lower").bounding_box(), page.locator(".note").bounding_box()
    assert note["y"] + note["height"] <= lower["y"]
