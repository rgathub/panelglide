"""Small things found by using every part of the app."""
import re

import pytest
from screen import box, button, cover, edit, expect, fact, finish_reading, listening, open_form, point, read_first as read, row, shelf, sign_in, soon

pytestmark = pytest.mark.browser


def test_the_key_for_a_bookmark_is_not_typed_in_its_note(page, server):
    read(page, server)
    page.keyboard.press("b")
    note = page.get_by_label("Note", exact=True)
    expect(note).to_be_focused()
    page.wait_for_timeout(200)
    expect(note).to_have_value("")


def next_volume(page):
    finish_reading(page)
    page.get_by_role("link", name="Read next").click()
    expect(page.locator(".reader")).to_have_attribute("aria-label", "West 2")
    listening(page)
    page.keyboard.press("Escape")


def test_closing_the_next_volume_shows_that_volume(page, server):
    page.goto(f"{server.url}/#/library")
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    page.get_by_role("link", name="Read", exact=True).click()
    listening(page)
    next_volume(page)
    expect(page.get_by_role("heading", name="West 2", exact=True)).to_be_visible()
    page.go_back()
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()


def test_closing_the_next_volume_returns_to_a_shelf(page, server):
    spot = cover(shelf(page), "West 1")
    point(spot)
    button(page, "Read West 1").first.click()
    listening(page)
    next_volume(page)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()


def test_the_reader_cannot_be_scrolled_out_of_place(page, server):
    read(page, server)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(600)
    assert page.locator(".reader").evaluate("e => { e.scrollTop = 200; e.scrollLeft = 200; return [e.scrollTop, e.scrollLeft]; }") == [0, 0]


def select(page, server, *titles):
    page.goto(f"{server.url}/#/library")
    button(page, "Select").click()
    for title in titles:
        page.get_by_role("checkbox", name=title).check()
    return page.get_by_role("group", name="Selected comics")


@pytest.mark.parametrize("name", ["Tags", "Age rating", "Collections"])
def test_a_picker_opens_above_the_buttons_for_selected_comics(page, server, name):
    page.set_viewport_size({"width": 1440, "height": 860})
    bar = select(page, server, "Plain")
    places = lambda: [round(b.bounding_box()["x"]) for b in bar.locator("> .button, > .collect > .button").all()]
    tops = lambda: {round(b.bounding_box()["y"]) for b in bar.locator("> .button, > .collect > .button").all()}
    before = places()
    assert len(tops()) == 1
    bar.get_by_role("button", name=name).click()
    panel = bar.get_by_role("group", name=name)
    expect(panel).to_be_visible()
    assert places() == before and len(tops()) == 1
    b = panel.bounding_box()
    assert b["y"] + b["height"] <= tops().pop()


def test_one_picker_at_a_time_and_escape_closes_it_first(page, server):
    bar = select(page, server, "Plain")
    bar.get_by_role("button", name="Tags").click()
    bar.get_by_role("button", name="Age rating").click()
    expect(bar.get_by_role("group", name="Age rating")).to_be_visible()
    expect(bar.get_by_role("group", name="Tags")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(bar.get_by_role("group", name="Age rating")).to_have_count(0)
    expect(bar).to_contain_text("1 selected")
    expect(bar.get_by_role("button", name="Age rating")).to_be_focused()
    page.keyboard.press("Escape")
    expect(bar).to_have_count(0)


def test_escape_still_ends_selecting_after_a_picker_lost_its_comics(page, server):
    bar = select(page, server, "Plain")
    bar.get_by_role("button", name="Collections").click()
    page.get_by_role("checkbox", name="Plain").uncheck()
    expect(bar.get_by_role("button", name="Collections")).to_have_attribute("aria-expanded", "false")
    page.keyboard.press("Escape")
    expect(bar).to_have_count(0)


def test_a_picker_leaves_the_covers_in_view_on_a_phone(page, server):
    page.set_viewport_size({"width": 375, "height": 812})
    bar = select(page, server, "Plain")
    bar.get_by_role("button", name="Age rating").click()
    expect(bar.get_by_role("group", name="Age rating")).to_be_visible()
    assert soon(lambda: bar.bounding_box()["height"] < 290)
    expect(button(page, "Done")).to_be_in_viewport()
    expect(bar.get_by_role("button", name="Edit details")).to_be_hidden()
    bar.get_by_role("button", name="Age rating").first.click()
    expect(bar.get_by_role("button", name="Edit details")).to_be_visible()


@pytest.mark.parametrize("size", [(1440, 900), (812, 375), (375, 812)], ids=str)
def test_the_edit_window_keeps_its_size_between_tabs(page, server, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    open_form(page, server, "West 1")
    window = page.get_by_role("dialog", name="Edit details")
    save = window.get_by_role("button", name="Save", exact=True)
    first, low = window.bounding_box(), save.bounding_box()["y"]
    for name in ("Cover", "Match"):
        window.get_by_role("tab", name=name).click()
        assert window.bounding_box() == first, name
        assert abs(save.bounding_box()["y"] - low) <= 1, name


def test_the_fields_use_the_width_of_the_window(page, server):
    page.set_viewport_size({"width": 1440, "height": 900})
    open_form(page, server, "West 1")
    pane = page.locator("#edit-tab").bounding_box()["width"]
    assert soon(lambda: box(page, "Title").bounding_box()["width"] > pane * .9)
    assert soon(lambda: page.get_by_role("textbox", name="Description").bounding_box()["width"] > pane * .9)
    assert soon(lambda: box(page, "Year").bounding_box()["width"] < 200)


def test_the_question_before_leaving_is_in_line_with_the_form(page, server):
    page.set_viewport_size({"width": 1440, "height": 900})
    open_form(page, server, "West 1")
    title = box(page, "Title")
    title.fill("Changed")
    page.keyboard.press("Escape")
    text = page.get_by_role("alertdialog").get_by_text("Your changes are not saved.")
    assert soon(lambda: abs(text.bounding_box()["x"] - title.bounding_box()["x"]) <= 1)


def test_genres_and_tags_are_shown_apart(page, server):
    west = row(server, "West 1")["id"]
    page.goto(f"{server.url}/#/comic/{west}")
    expect(fact(page, "Tags")).to_have_text("Comics")
    expect(page.locator("dt", has_text=re.compile("^Genres$"))).to_have_count(0)
    server.store.tag(server.store.save_tag("Kid"), [west], True)
    edit(server, "West 1", genres=["War"])
    page.reload()
    expect(fact(page, "Tags")).to_have_text("Kid, Comics")
    expect(fact(page, "Genres")).to_have_text("War")


def test_the_first_visit(page, server):
    """Nothing goes wrong unseen before anyone signed in, which `page` watches for."""
    page.context.clear_cookies()
    page.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
    page.reload()
    sign_in(page)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()


def test_a_wrong_password_is_replaced_by_typing(browser, server):
    context = browser.new_context()
    page = context.new_page()
    page.goto(server.url)
    sign_in(page, "wrong")
    form = page.get_by_role("dialog", name="Sign in")
    expect(form.get_by_role("alert")).not_to_be_empty()
    expect(form.get_by_label("Password")).to_be_focused()
    page.keyboard.type("secret")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    context.close()


def test_the_parts_of_an_authors_page_have_their_heading_above_them(page, server):
    page.goto(f"{server.url}/#/authors/Zo%C3%AB%20Kravi%C4%87")
    head = page.get_by_role("region", name="Series").get_by_role("heading", name="Series", exact=True)
    bar, b, grid = page.locator(".bar").bounding_box(), head.bounding_box(), page.locator(".grid").first.bounding_box()
    assert bar["y"] + bar["height"] <= b["y"] and b["y"] + b["height"] <= grid["y"] + 1


@pytest.mark.parametrize("size", [(1280, 900), (390, 844), (844, 390)])
def test_the_bar_for_selected_comics_is_at_the_bottom(page, server, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{server.url}/#/library")
    button(page, "Select").click()
    page.evaluate("() => scrollTo(0, document.body.scrollHeight)")
    bar = page.locator(".selecting").bounding_box()
    foot = page.locator(".rail").bounding_box()["y"] if size[0] == 390 else size[1]
    assert abs(bar["y"] + bar["height"] - foot) <= 4


@pytest.mark.parametrize("width", [360, 390])
def test_the_library_toolbar_of_a_phone_has_two_rows(page, server, width):
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{server.url}/#/library")
    expect(page.get_by_role("button", name="Group series")).to_be_visible()
    rows = page.locator(".bar > *").evaluate_all("(all) => [...new Set(all.filter((e) => e.offsetParent).map((e) => Math.round((e.getBoundingClientRect().top + e.getBoundingClientRect().bottom) / 20)))].length")
    assert rows == 2


def test_the_past_year_names_months_and_weekdays(page, server):
    page.goto(f"{server.url}/#/stats")
    grid = page.locator(".past .year")
    expect(grid.locator("i")).to_have_count(365)
    assert soon(lambda: 11 <= grid.locator("span").count() <= 13)
    assert soon(lambda: sorted(page.locator(".weekdays span").all_text_contents()) == ["Fri", "Mon", "Wed"])
    tops = grid.locator("i").evaluate_all("(all) => new Set(all.map((e) => e.offsetTop)).size")
    assert tops == 7


def test_adding_a_user_says_so_at_the_top_of_their_page(page, server):
    page.goto(f"{server.url}/#/settings/users/new")
    page.get_by_label("Name", exact=True).fill("Robin")
    page.get_by_label("Password", exact=True).fill("robins-own-one")
    page.get_by_role("button", name="Add user").click()
    expect(page.get_by_text("Added. Robin can sign in now")).to_be_in_viewport()
    page.reload()
    expect(page.get_by_role("heading", name="Robin")).to_be_visible()
    expect(page.get_by_text("Added. Robin")).to_have_count(0)


@pytest.mark.parametrize("width, height", [(1200, 800), (403, 860), (320, 640), (860, 390)])
def test_the_arrow_of_the_library_box_is_as_far_in_as_its_icon(page, server, width, height):
    """The browser puts its own arrow at the edge, whatever the space beside it."""
    page.set_viewport_size({"width": width, "height": height})
    page.goto(server.url + "/#/")
    box = page.locator(".shelf-pick")
    expect(box.locator("svg")).to_have_count(2)
    whole, choice, (icon, arrow) = box.bounding_box(), box.locator("select").bounding_box(), [one.bounding_box() for one in box.locator("svg").all()]
    assert choice["x"] >= whole["x"] and choice["x"] + choice["width"] <= whole["x"] + whole["width"]
    left, right = icon["x"] - whole["x"], whole["x"] + whole["width"] - arrow["x"] - arrow["width"]
    assert abs(left - right) <= 1
    assert abs(arrow["y"] + arrow["height"] / 2 - whole["y"] - whole["height"] / 2) <= 1
    # A press on the arrow opens the choice
    assert soon(lambda: page.evaluate("([x, y]) => document.elementFromPoint(x, y).tagName", [arrow["x"] + arrow["width"] / 2, arrow["y"] + arrow["height"] / 2]) == "SELECT")


def test_the_arrow_of_the_library_box_in_high_contrast(page, server):
    page.emulate_media(forced_colors="active", color_scheme="light")
    page.goto(server.url + "/#/")
    arrow = page.locator(".shelf-pick .arrow")
    expect(arrow).to_be_visible()
    assert soon(lambda: arrow.evaluate("(a) => getComputedStyle(a).stroke === getComputedStyle(a.parentElement.querySelector('select')).color"))
