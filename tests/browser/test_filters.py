"""More details to find comics by, filters that are kept, and one's own columns of Calibre."""
import json
import re

import pytest
from screen import again_with, button, chips, edit, expect, row, row_of, shelf, show, shows, soon, sort, wait_until

pytestmark = pytest.mark.browser


def tell(server, title, **columns):
    """As a scan would have found it."""
    with server.store.db() as db:
        for name, value in columns.items():
            db.execute(f"UPDATE comics SET {name}=? WHERE title=?", (value if isinstance(value, str) else json.dumps(value), title))


def details(server):
    edit(server, "West 1", characters=["Echo", "Ronin"], teams=["The Watch"], arcs=["Dawn"], language="en", isbn="9780306406157", year=1994)
    edit(server, "West 2", characters=["Echo"], language="fr", year=1999)
    tell(server, "West 1", published="1994-03-05", more={"arc_numbers": {"Dawn": "2"}, "count": 12, "web": "https://example.com/w", "ids": {"goodreads": "4395"}})


@pytest.mark.parametrize("width", [1440, 375])
def test_the_page_of_a_comic_leads_to_others(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    details(server)
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    facts = page.locator(".told dl")
    for text in ("The Watch", "Dawn, part 2", "English", "9780306406157", "March"):
        expect(facts).to_contain_text(text)
    expect(page.locator(".item")).to_contain_text("#1 of 12")
    links = [facts.get_by_role("link", name=name, exact=True) for name in ("Goodreads", "example.com")]
    assert soon(lambda: [a.get_attribute("href") for a in links] == ["https://www.goodreads.com/book/show/4395", "https://example.com/w"])
    assert soon(lambda: all("noopener" in a.get_attribute("rel") and "noreferrer" in a.get_attribute("rel") for a in links))
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)
    facts.get_by_role("link", name="Echo").click()
    expect(chips(page).get_by_role("listitem").first).to_have_text("Echo×")
    shows(page, ["West 1", "West 2"])
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    expect(page.get_by_role("heading", name="Plain")).to_be_visible()
    for name in ("Characters", "Teams", "Story arcs", "Language", "ISBN", "Links"):
        expect(page.locator(".told dt", has_text=name)).to_have_count(0)


def test_editing_them(page, server):
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    page.get_by_role("link", name="Edit details").click()
    form = page.get_by_role("dialog")
    box = form.get_by_role("group", name="Characters").get_by_role("combobox")
    box.fill("Echo, Ronin,")
    form.get_by_role("combobox", name="Language").select_option("ja")
    number = form.get_by_role("textbox", name="ISBN")
    number.fill("123")
    button(form, "Save and close").click()
    expect(form.get_by_role("group", name="ISBN").get_by_role("alert")).to_contain_text("not an ISBN")
    page.problems.clear()
    number.fill("978-0-306-40615-7")
    button(form, "Save and close").click()
    facts = page.locator(".told dl")
    expect(facts).to_contain_text("9780306406157")
    expect(facts).to_contain_text("Echo, Ronin")
    expect(facts).to_contain_text("Japanese")


def test_more_filters(page, server):
    details(server)
    server.store.save_place("admin", row(server, "West 2")["id"], 1, 0)
    page.goto(server.url + "/#/library")
    show(page, "character:Ronin")
    shows(page, ["West 1"])
    button(page, "Clear all").or_(button(page, "Remove filter Ronin")).first.click()
    show(page, "language:fr")
    expect(chips(page)).to_contain_text("French")
    show(page, "read:week")
    shows(page, ["West 2"])
    button(page, "Clear all").click()
    button(page, "Show: All comics").click()
    page.get_by_role("menuitem", name="Year").click()
    page.get_by_label("From year").fill("1990")
    page.get_by_label("To year").fill("1995")
    page.keyboard.press("Enter")
    expect(chips(page)).to_contain_text("1990 to 1995")
    shows(page, ["West 1"])


def test_own_columns(page, server):
    tell(server, "Plain", own={"Read": True, "Shelf": ["Up"]})
    tell(server, "East 1", own={"Read": False})
    page.goto(server.url + "/#/library")
    show(page, 'own:["Read",true]')
    expect(chips(page)).to_contain_text("Read: yes")
    shows(page, ["Plain"])
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_text("Calibre columns").click()
    page.get_by_role("combobox", name="Who sees Read").select_option("Everyone")
    wait_until(lambda: server.store.get("columns:main") == ["Read"])
    button(page, "Mark 1 as finished").click()
    assert not row(server, "Plain")["finished"]        # it asks
    button(page, "Mark them").click()
    expect(page.get_by_text("1 title marked as finished")).to_be_visible()
    assert soon(lambda: row(server, "Plain")["finished"])
    assert not row(server, "East 1")["finished"]


@pytest.mark.parametrize("width", [1440, 375])
def test_a_column_that_nobody_sees(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    tell(server, "Plain", own={"Read": True, "Shelf": ["Up"]})
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_text("Calibre columns").click()
    expect(button(page, "Mark 1 as finished")).to_be_visible()
    page.get_by_role("combobox", name="Who sees Read").select_option("Nobody")
    expect(button(page, "Mark 1 as finished")).to_have_count(0)
    expect(page.get_by_role("combobox", name="Who sees Read")).to_have_value("nobody")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name=re.compile("^Show: ")).click()
    expect(row_of(page, "own Shelf")).to_be_visible()
    expect(row_of(page, "own Read")).to_have_count(0)


@pytest.mark.parametrize("width", [1440, 375])
def test_a_saved_filter(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    details(server)
    page.goto(server.url + "/#/library")
    expect(button(page, "Save filter")).to_have_count(0)
    show(page, "character:Echo")
    sort(page, "year")
    button(page, "Save filter").click()
    page.get_by_label("Name of the filter").fill("With Echo")
    page.get_by_role("checkbox", name="Show on Home").check()
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)
    button(page, "Save").click()
    expect(button(page, "Rename")).to_be_visible()
    # On Home, in its order, and its name opens it
    page.goto(server.url + "/#/")
    mine = shelf(page, "With Echo")
    expect(mine.locator(".card")).to_have_count(2)
    assert mine.locator(".card").evaluate_all("all => all.map((c) => c.title)") == ["West 2", "West 1"]
    again_with(page, filters=[], sort="title", descending=False)
    shelf(page, "With Echo").get_by_role("link", name="With Echo", exact=True).click()
    expect(chips(page)).to_contain_text("Echo")
    expect(button(page, "Sort by: Year")).to_be_visible()
    shows(page, ["West 2", "West 1"])
    # Changed, and saved again
    expect(button(page, "Save changes")).to_have_count(0)
    show(page, "team:The Watch")
    button(page, "Save changes").click()
    expect(button(page, "Save changes")).to_have_count(0)
    assert len(server.store.filters("admin")[0]["view"]["filters"]) == 2
    button(page, "Rename").click()
    page.get_by_label("Name of the filter").fill("The two")
    button(page, "Save").click()
    expect(page.locator(".kept").get_by_text("The two", exact=True)).to_be_visible()
    # From the menu, after another list
    button(page, "Clear all").click()
    expect(button(page, "Rename")).to_have_count(0)
    show(page, f"saved:{server.store.filters('admin')[0]['id']}")
    shows(page, ["West 1"])
    button(page, "Delete").click()
    button(page, "Delete the filter").click()
    expect(button(page, "Rename")).to_have_count(0)
    assert server.store.filters("admin") == []
    shows(page, ["West 1"])        # the list stays


def test_a_name_that_is_taken_and_an_empty_shelf(page, server):
    for name in ("One", "Nothing"):
        server.store.save_filter("admin", name=name, library="main", home=True, view={"filters": [{"kind": "genre", "value": "None such"}], "sort": "title", "descending": False, "grouped": False})
    page.goto(server.url + "/#/")
    page.reload()
    expect(shelf(page)).to_be_visible()
    expect(shelf(page, "Nothing")).to_have_count(0)
    page.goto(server.url + "/#/library")
    show(page, "show:not started")
    button(page, "Save filter").click()
    page.get_by_label("Name of the filter").fill("ONE")
    button(page, "Save").click()
    expect(page.get_by_role("alert")).to_contain_text("already have a filter with that name")
    page.problems.clear()


def test_authors_by_last_name(page, server):
    edit(server, "West 1", authors=["Zed Adams"])
    edit(server, "West 2", authors=["Ann Young"])
    page.goto(server.url + "/#/authors")
    page.get_by_label("Sort by").select_option("surname")
    names = page.locator(".fan-card .name").all_inner_texts()
    assert names.index("Zed Adams") < names.index("Ann Young")
