"""What each user leaves out of Home, and how far they are in a series."""
import pytest

from test_covers import button, cover, menu, more, shelf
from test_reader import browser, expect, page, row, server, sign_in, wait_until  # noqa: F401

pytestmark = pytest.mark.browser


def reading(server, title, page=1):
    server.store.save_place("admin", row(server, title)["id"], page, 0)


def finish(server, title):
    server.store.set_finished("admin", row(server, title)["id"], True)


def test_hide_a_comic_undo_and_show_it_again(page, server):
    reading(server, "Plain")
    page.reload()
    more(page, "Plain", shelf(page, "Continue reading"))
    menu(page).get_by_role("button", name="Hide from Continue reading").click()
    note = page.get_by_role("group", name="Hidden from Home")
    expect(note).to_contain_text("Plain")
    expect(shelf(page, "Continue reading")).to_have_count(0)
    expect(shelf(page).get_by_role("link", name="Plain")).to_be_visible()       # still on other shelves
    expect(menu(page)).to_have_count(0)
    expect(note.get_by_role("button", name="Undo")).to_be_focused()
    page.keyboard.press("Enter")
    expect(shelf(page, "Continue reading")).to_be_visible()
    expect(note).to_have_count(0)
    title = page.get_by_role("heading", name="Home", exact=True)
    expect(title).to_be_focused()
    # Hidden again, and shown from its own page
    more(page, "Plain", shelf(page, "Continue reading"))
    menu(page).get_by_role("button", name="Hide from Continue reading").click()
    expect(shelf(page, "Continue reading")).to_have_count(0)
    note.get_by_role("button", name="Close").click()
    expect(note).to_have_count(0)
    expect(title).to_be_focused()
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    button(page, "Show on Home").click()
    expect(button(page, "Show on Home")).to_have_count(0)
    page.goto(f"{server.url}/#/")
    expect(shelf(page, "Continue reading")).to_be_visible()


def test_the_note_makes_room_for_selecting(page, server):
    reading(server, "Plain")
    page.reload()
    more(page, "Plain", shelf(page, "Continue reading"))
    menu(page).get_by_role("button", name="Hide from Continue reading").click()
    note = page.get_by_role("group", name="Hidden from Home")
    expect(note).to_be_visible()
    cover(shelf(page), "Plain").hover()
    shelf(page).get_by_role("checkbox", name="Plain").click()
    expect(page.get_by_role("group", name="Selected comics")).to_be_visible()
    expect(note).to_have_count(0)
    button(page, "Done").click()
    expect(note.get_by_role("button", name="Undo")).to_be_visible()


def test_only_what_home_continues_can_be_hidden(page, server):
    more(page, "Plain")
    expect(menu(page).get_by_role("button", name="Hide")).to_have_count(0)


def test_hide_a_series_and_show_it_from_its_page(page, server):
    finish(server, "West 1")
    page.reload()
    more(page, "West 2", shelf(page, "Continue series"))
    menu(page).get_by_role("button", name="Hide this series from Home").click()
    expect(page.get_by_role("group", name="Hidden from Home")).to_contain_text("West")
    expect(shelf(page, "Continue series")).to_have_count(0)
    page.goto(f"{server.url}/#/series/west")
    button(page, "More for West").click()
    button(page, "Show on Home").click()
    expect(menu(page)).to_have_count(0)
    button(page, "More for West").click()
    expect(button(page, "Show on Home")).to_have_count(0)
    page.goto(f"{server.url}/#/")
    expect(shelf(page, "Continue series")).to_be_visible()


def test_a_comic_hidden_on_a_phone(browser, server):
    reading(server, "Plain")
    context = browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
    page = context.new_page()
    page.goto(server.url)
    sign_in(page)
    button(page, "More for Plain").first.tap()
    menu(page).get_by_role("button", name="Hide from Continue reading").tap()
    note = page.get_by_role("group", name="Hidden from Home")
    expect(note).to_be_visible()
    box, nav = note.bounding_box(), page.locator("nav.rail").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and box["y"] + box["height"] <= nav["y"] + 1
    note.get_by_role("button", name="Undo").tap()
    expect(shelf(page, "Continue reading")).to_be_visible()
    context.close()


def test_series_show_how_far_they_are_and_can_be_sorted_and_filtered(page, server):
    finish(server, "West 1")
    page.goto(f"{server.url}/#/series")
    fans = page.locator("main .fan-card")
    expect(fans).to_have_count(2)
    expect(fans.filter(has_text="West")).to_contain_text("1 of 2 read")
    expect(fans.filter(has_text="East")).to_contain_text("0 of 1 read")
    note, author = (fans.first.locator("small").nth(n).bounding_box() for n in (1, 0))
    assert note["y"] >= author["y"] + author["height"] - 1       # on its own line
    expect(fans.first).to_contain_text("East")
    page.get_by_label("Sort by").select_option("progress")
    expect(fans.first).to_contain_text("West")
    page.get_by_role("button", name="Sorted high to low").click()
    expect(fans.first).to_contain_text("East")
    page.get_by_label("Show").select_option("in progress")
    expect(fans).to_have_count(1)
    expect(page.get_by_role("heading", name="1 of 2 series")).to_be_visible()
    fans.first.click()
    expect(page.get_by_role("heading", name="West, 2 volumes")).to_be_visible()
    page.go_back()
    expect(page.get_by_role("heading", name="1 of 2 series")).to_be_visible()        # as it was left
    page.get_by_label("Show").select_option("finished")
    page.get_by_role("button", name="Show all series").click()
    expect(fans).to_have_count(2)


def test_a_grouped_series_counts_its_volumes_that_are_filtered_out(page, server):
    finish(server, "West 1")
    page.goto(f"{server.url}/#/library")
    page.get_by_role("button", name="Group series").click()
    page.get_by_label("Show").select_option("show:finished")
    expect(page.locator(".fan-card")).to_have_count(1)
    expect(page.locator(".fan-card")).to_contain_text("1 of 2 read")


def test_mark_a_whole_series(page, server):
    finish(server, "West 1")
    before = row(server, "West 1")["finished"]
    page.goto(f"{server.url}/#/series/west")
    button(page, "More for West").click()
    button(page, "Mark all as finished").click()
    asking = page.locator(".asking")
    expect(asking).to_contain_text("1 comic")
    asking.get_by_role("button", name="Cancel").click()
    expect(button(page, "Mark all as finished")).to_be_focused()
    assert not row(server, "West 2")["finished"]
    button(page, "Mark all as finished").click()
    asking.get_by_role("button", name="Mark as finished").click()
    expect(menu(page)).to_have_count(0)
    expect(button(page, "More for West")).to_be_focused()
    button(page, "More for West").click()
    expect(button(page, "Mark all as finished")).to_be_disabled()
    wait_until(lambda: row(server, "West 2")["finished"])
    assert row(server, "West 1")["finished"] == before
    page.goto(f"{server.url}/#/series")
    expect(page.locator(".fan-card").filter(has_text="West")).to_contain_text("Finished")
    page.goto(f"{server.url}/#/series/west")
    button(page, "More for West").click()
    button(page, "Mark all as unread").click()
    asking.get_by_role("button", name="Mark as unread").click()
    wait_until(lambda: not row(server, "West 1")["finished"] and not row(server, "West 2")["finished"])
