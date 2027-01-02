"""Every view with covers has the same buttons on them, also where a cover stands for several titles."""
import re

import pytest
from screen import button, details, expect, let_in, menu, more, point, row, soon, wait_until

pytestmark = pytest.mark.browser


def go(page, server, where):
    page.goto(server.url + "/#/stats")
    page.evaluate("where => { location.hash = where; }", where)
    page.mouse.move(2, 400)


def author(page, server):
    go(page, server, f"#/authors/{details(server, 'East 1')['authors'][0]}")
    return page.get_by_role("region", name="Series")


def stack(page, name):
    return page.locator("main .holder").filter(has=page.get_by_title(name, exact=True)).first


def collection(server):
    key = server.store.name_collection("admin", "Best")
    for title in ("West 1", "East 1"):
        server.store.collect(key, row(server, title)["id"], True)


def grouped(page, server):
    go(page, server, "#/library")
    button(page, "Group series").click()


WHERE = {"series": lambda page, server: go(page, server, "#/series"), "author": author, "library": grouped}


@pytest.mark.parametrize("where", WHERE)
def test_a_series_with_one_title_has_the_buttons_of_that_title(page, server, where):
    WHERE[where](page, server)
    expect(button(page, "Read East 1")).to_have_count(0)
    east = stack(page, "East")
    point(east)
    for name in ("Read East 1", "Edit East 1", "More for East 1"):
        expect(button(page, name)).to_be_visible()
    expect(page.get_by_role("checkbox", name="East")).to_be_visible()
    # On the cover, and not on the text below it
    cover, low = east.locator(".fan").bounding_box(), button(page, "More for East 1").bounding_box()
    assert cover["y"] < low["y"] and low["y"] + low["height"] <= cover["y"] + cover["height"]
    button(page, "Read East 1").click()
    assert soon(lambda: page.url.endswith(f"/#/read/{row(server, 'East 1')['id']}"))


def test_a_series_with_several_goes_on_where_one_is(page, server):
    server.store.set_finished("admin", row(server, "West 1")["id"], True)
    go(page, server, "#/series")
    point(stack(page, "West"))
    button(page, "Read West 2").click()
    assert soon(lambda: page.url.endswith(f"/#/read/{row(server, 'West 2')['id']}"))


def test_the_menu_of_several_is_for_all_of_them(page, server):
    author(page, server)
    point(stack(page, "West"))
    button(page, "More for West").click()
    button(page, "Mark all as finished").click()
    menu(page).locator(".asking").get_by_role("button", name="Mark as finished").click()
    expect(menu(page)).to_have_count(0)
    wait_until(lambda: row(server, "West 1")["finished"] and row(server, "West 2")["finished"])
    assert not row(server, "East 1")["finished"]
    expect(button(page, "More for West")).to_be_focused()


def test_edit_several(page, server):
    go(page, server, "#/series")
    point(stack(page, "West"))
    button(page, "Edit West").click()
    expect(page.get_by_role("heading", name="Edit details of 2 comics")).to_be_visible()


def test_the_tick_selects_all_of_a_stack(page, server):
    go(page, server, "#/series")
    west = stack(page, "West")
    point(west)
    page.get_by_role("checkbox", name="West").click()
    expect(page.locator(".selecting [role=status]")).to_have_text("2 selected")
    button(page, "Done").click()
    west.get_by_role("link").click(position={"x": 30, "y": 260})
    expect(page.get_by_role("heading", name=re.compile("West, 2 volumes"))).to_be_visible()


def test_authors_and_collections(page, server):
    collection(server)
    name = details(server, "East 1")["authors"][0]
    for where, what in (("#/authors", name), ("#/collections", "Best")):
        go(page, server, where)
        point(stack(page, what))
        for action in ("Edit", "More for"):
            expect(button(page, f"{action} {what}")).to_be_visible()
        expect(page.locator(".cover-buttons .read")).to_be_visible()


def test_an_empty_collection_has_none(page, server):
    server.store.name_collection("admin", "Nothing")
    go(page, server, "#/collections")
    page.get_by_title("Nothing", exact=True).hover()
    page.wait_for_timeout(200)
    expect(page.locator(".cover-buttons")).to_have_count(0)


def test_titles_beside_the_series_of_an_author(page, server):
    server.store.edit(server.store.user("admin"), [row(server, "Plain")["id"]], lambda i, now: {"authors": details(server, "East 1")["authors"]})
    author(page, server)
    more(page, "Plain", page.get_by_role("region", name="Titles"))


def test_more_like_this(page, server):
    server.store.edit(server.store.user("admin"), [row(server, t)["id"] for t in ("Plain", "East 1")], lambda i, now: {"authors": ["Ann"], "characters": ["Mask"]})
    go(page, server, f"#/comic/{row(server, 'Plain')['id']}")
    more(page, "East 1", page.get_by_role("region", name="More like this"))
    button(menu(page), "Mark as finished").click()
    wait_until(lambda: row(server, "East 1")["finished"])


def test_the_edit_window_steps_through_all_of_an_author(page, server):
    author(page, server)
    point(stack(page, "East"))
    button(page, "Edit East 1").click()
    window = page.get_by_role("dialog", name="Edit details")
    expect(window.get_by_role("textbox", name="Title")).to_have_value("East 1")
    window.get_by_role("button", name="Next comic").click()
    expect(window.get_by_role("textbox", name="Title")).to_have_value("West 1")


def test_on_a_phone_the_menu_button_always_shows(browser, server):
    context = browser.new_context(viewport={"width": 375, "height": 667}, has_touch=True, is_mobile=True)
    page = context.new_page()
    let_in(context, server)
    page.goto(server.url + "/#/series")
    button(page, "More for West").tap()
    expect(menu(page).get_by_role("link", name="Read West 1")).to_be_visible()
    button(menu(page), "Select").tap()
    expect(page.locator(".selecting [role=status]")).to_have_text("2 selected")
    context.close()


def test_only_the_stack_whose_menu_is_open_shows_its_buttons(page, server):
    server.store.edit(server.store.user("admin"), [row(server, "Plain")["id"]], lambda i, now: {"authors": ["Ann", "Bob"]})
    go(page, server, "#/authors")
    point(stack(page, "Ann"))
    button(page, "More for Plain").click()
    expect(menu(page)).to_be_visible()
    page.mouse.move(2, 400)
    expect(page.locator(".cover-buttons")).to_have_count(1)
