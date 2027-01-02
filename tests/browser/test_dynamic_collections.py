"""Collections that fill themselves by rules."""
import json

import pytest
from screen import again_with, button, chips, cover, edit, expect, finish_reading, listening, quiet, row, shelf, show, shows, soon, sort, wait_until

from panelglide.scan import scan

pytestmark = pytest.mark.browser
WIDTHS = pytest.mark.parametrize("width", [1440, 375])


def rules(server, name, *filters, library="main", home=False, **view):
    return server.store.save_filter("admin", name=name, library=library, home=home, view={
        "filters": [dict(zip(("kind", "value"), f.split(":", 1))) for f in filters], "sort": "title", "descending": False, "grouped": False, **view})


def fits(page, width):
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)


def horror(server, *titles):
    for title in titles:
        edit(server, title, genres=["Horror"])


def begin(page, server):
    page.goto(server.url + "/#/collections")
    button(page, "New collection").click()
    page.get_by_role("link", name="It fills itself").click()
    expect(page.get_by_role("heading", name="New collection that fills itself")).to_be_visible()


@WIDTHS
def test_make_one_that_fills_itself(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    edit(server, "West 1", publisher="Image")
    edit(server, "East 1", publisher="Image")
    begin(page, server)
    page.get_by_label("Name", exact=True).fill("All of Image")
    expect(button(page, "Create")).to_be_disabled()       # without a rule it would be the library
    show(page, "publisher:Image")
    expect(page.get_by_role("status").filter(has_text="2 comics")).to_be_visible()
    shows(page, ["East 1", "West 1"])
    fits(page, width)
    button(page, "Create").click()
    expect(page.get_by_role("heading", name="All of Image, 2 comics")).to_be_visible()
    shows(page, ["East 1", "West 1"])
    expect(chips(page)).to_have_text("Image")
    fits(page, width)
    edit(server, "Plain", publisher="Image")
    page.reload()
    shows(page, ["East 1", "Plain", "West 1"])
    page.goto(server.url + "/#/collections")
    one = page.locator(".stand").filter(has_text="All of Image")
    expect(one).to_contain_text("Fills itself")
    fits(page, width)
    button(page, "New collection").click()
    page.get_by_role("button", name="I choose the titles").click()
    page.get_by_label("Name", exact=True).fill("all of image")
    button(page, "Create").click()
    expect(page.get_by_role("alert")).to_contain_text("already a collection with that name")
    page.problems.clear()


def test_the_library_keeps_its_own_filters(page, server):
    horror(server, "West 1")
    page.goto(server.url + "/#/library")
    show(page, "show:not started")
    sort(page, "year")
    begin(page, server)
    expect(chips(page)).to_have_count(0)
    expect(button(page, "Sort by: Title")).to_be_visible()
    show(page, "genre:Horror")
    button(page, "Group series").click()
    page.goto(server.url + "/#/library")
    expect(chips(page).get_by_role("listitem")).to_have_text(["Not started×"])
    expect(button(page, "Sort by: Year")).to_be_visible()
    expect(button(page, "Group series")).to_have_attribute("aria-pressed", "false")


@WIDTHS
def test_an_offer(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    horror(server, "Plain")
    edit(server, "Plain", genres=["Horror", "Crime"])
    with server.store.db() as db:       # ten more, whose files nobody asks for
        names = ", ".join(r["name"] for r in db.execute("PRAGMA table_info(comics)") if r["name"] not in ("id", "path", "title"))
        for i in range(10):
            db.execute(f"INSERT INTO comics (id, path, title, {names}) SELECT 'night{i}', 'Night {i}.cbz', 'Night {i}', {names} FROM comics WHERE title='Plain'")
            db.executemany("INSERT INTO comic_tags (comic_id, tag) VALUES (?,?)", [(f"night{i}", g) for g in ("Horror", "Crime")[:1 if i == 9 else 2]])
    page.goto(server.url + "/#/collections")
    offers = page.get_by_role("group", name="Made with one click")
    expect(offers.get_by_role("button")).to_have_text(["HorrorGenre, 11 comics", "CrimeGenre, 10 comics"])
    fits(page, width)
    offers.get_by_role("button").first.dblclick()
    expect(page.get_by_role("heading", name="Horror, 11 comics")).to_be_visible()
    assert [f["name"] for f in server.store.filters("admin")] == ["Horror"]
    page.goto(server.url + "/#/collections")
    expect(page.get_by_text("Fills itself")).to_be_visible()
    expect(offers.get_by_role("button")).to_have_text(["CrimeGenre, 10 comics"])        # the others stay, below
    assert offers.bounding_box()["y"] > page.locator(".stand").bounding_box()["y"]
    fits(page, width)
    offers.get_by_role("button").click()
    expect(page.get_by_role("heading", name="Crime, 10 comics")).to_be_visible()
    page.goto(server.url + "/#/collections")
    expect(page.get_by_text("Fills itself")).to_have_count(2)
    expect(offers).to_have_count(0)
    quiet(page, "422")


@WIDTHS
def test_save_as_collection_from_the_library(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    horror(server, "West 1", "West 2")
    page.goto(server.url + "/#/library")
    expect(button(page, "Save as collection")).to_have_count(0)
    show(page, "genre:Horror")
    button(page, "Save as collection").click()
    page.get_by_label("Name", exact=True).fill("Scary")
    page.get_by_role("checkbox", name="Show on Home").check()
    fits(page, width)
    button(page, "Save").click()
    expect(page.get_by_role("heading", name="Scary, 2 comics")).to_be_visible()
    assert server.store.filters("admin")[0]["home"] is True
    page.goto(server.url + "/#/library")
    expect(button(page, "Save as collection")).to_be_visible()
    for gone in ("Save changes", "Rename", "Delete"):
        expect(button(page, gone)).to_have_count(0)
    page.goto(server.url + "/#/library/search/West")
    expect(page.get_by_text("for “West”")).to_be_visible()
    expect(button(page, "Save as collection")).to_have_count(0)


@WIDTHS
def test_change_its_rules(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    horror(server, "West 1", "West 2")
    key = rules(server, "Scary", "genre:Horror", "show:finished")
    page.goto(f"{server.url}/#/collections/{key}")
    expect(page.get_by_text("Nothing fits the rules of this collection yet")).to_be_visible()
    page.get_by_role("link", name="Change rules").first.click()
    expect(page.get_by_label("Name", exact=True)).to_have_value("Scary")
    button(page, "Remove filter Finished").click()
    button(page, "Sorted low to high").click()
    shows(page, ["West 2", "West 1"])
    page.get_by_label("Name", exact=True).fill("Horror")
    page.get_by_role("checkbox", name="Show on Home").check()
    fits(page, width)
    button(page, "Save").click()
    expect(page.get_by_role("heading", name="Horror, 2 comics")).to_be_visible()
    shows(page, ["West 2", "West 1"])
    page.reload()
    shows(page, ["West 2", "West 1"])
    one = server.store.filters("admin")[0]
    assert (one["name"], one["home"], one["view"]["descending"], len(one["view"]["filters"])) == ("Horror", True, True, 1)
    button(page, "Delete").click()
    expect(page.get_by_text("This deletes the collection, not its comics.")).to_be_visible()
    button(page, "Delete collection").click()
    expect(page.get_by_role("heading", name="0 collections")).to_be_visible()
    assert server.store.filters("admin") == [] and len(server.store.library(server.store.user("admin"))) >= 5


def test_reading_on_when_finishing_takes_a_title_out(page, server):
    horror(server, "West 1", "West 2", "Plain")
    key = rules(server, "To read", "genre:Horror", "show:not started")
    page.goto(f"{server.url}/#/collections/{key}")
    shows(page, ["Plain", "West 1", "West 2"])
    page.get_by_role("link", name="Start reading").click()
    listening(page)
    finish_reading(page)
    end = page.get_by_role("dialog", name="Finished")
    expect(end.get_by_role("heading", name="Next in To read: West 1")).to_be_visible()
    wait_until(lambda: row(server, "Plain")["finished"])
    page.goto(f"{server.url}/#/collections/{key}")
    shows(page, ["West 1", "West 2"])
    expect(page.get_by_role("link", name="Start reading")).to_have_attribute("href", f"#/read/{row(server, 'West 1')['id']}")


def test_a_value_that_is_gone(page, server):
    key = rules(server, "Gone", "genre:Romance")
    page.goto(f"{server.url}/#/collections/{key}")
    expect(page.get_by_text("Nothing fits the rules of this collection yet")).to_be_visible()
    page.get_by_role("link", name="Change rules").first.click()
    expect(button(page, "Remove filter Romance")).to_be_visible()


def test_a_rule_that_cannot_be_used(page, server):
    key = rules(server, "Odd", "genre:Horror", "smell:sweet", home=True)
    horror(server, "West 1")
    page.goto(server.url + "/#/")
    expect(shelf(page)).to_be_visible()
    expect(shelf(page, "Odd")).to_have_count(0)
    page.goto(f"{server.url}/#/collections/{key}")
    expect(page.get_by_text("One of its rules cannot be used")).to_be_visible()
    expect(page.locator("main .card")).to_have_count(0)
    page.get_by_role("link", name="Change rules").first.click()
    button(page, "Save").click()
    shows(page, ["West 1"])


def test_old_addresses_and_the_shelf_on_home(page, server):
    horror(server, "West 1", "West 2")
    key = rules(server, "Scary", "genre:Horror", home=True, descending=True)
    page.goto(f"{server.url}/#/library/saved/{key}")
    expect(page).to_have_url(f"{server.url}/#/collections/{key}")
    expect(page.get_by_role("heading", name="Scary, 2 comics")).to_be_visible()
    page.goto(server.url + "/#/")
    assert soon(lambda: shelf(page, "Scary").locator(".card").evaluate_all("all => all.map((c) => c.title)") == ["West 2", "West 1"])
    shelf(page, "Scary").get_by_role("link", name="Scary", exact=True).click()
    expect(page).to_have_url(f"{server.url}/#/collections/{key}")
    page.goto(server.url + "/#/collections/none")
    expect(page.get_by_text("There is no such collection")).to_be_visible()


def test_the_page_changes_with_the_library(page, server):
    manga = server.store.name_library("Manga", folder="manga")
    scan(server.store, server.folders, manga)
    horror(server, "West 1")
    here, there = rules(server, "Here", "genre:Horror"), rules(server, "There", "show:not started", library=manga)
    page.goto(server.url + "/#/collections")
    page.reload()
    names = page.locator(".fan-card .name")
    expect(names).to_have_text(["Here"])
    switch = page.get_by_role("combobox", name="Library")
    switch.select_option("Manga")
    expect(names).to_have_text(["There"])
    page.goto(f"{server.url}/#/collections/{here}")       # goes to its library
    expect(page.get_by_role("heading", name="Here, 1 comic")).to_be_visible()
    expect(switch.locator("option:checked")).to_have_text("Comics")
    page.goto(f"{server.url}/#/collections/{there}/rules")
    expect(page.get_by_label("Name", exact=True)).to_have_value("There")
    expect(switch.locator("option:checked")).to_have_text("Manga")
    switch.select_option("Comics")
    expect(page).to_have_url(server.url + "/#/collections")
    expect(names).to_have_text(["Here"])


def test_a_stack_opens_the_series(page, server):
    horror(server, "West 2", "Plain")
    key = rules(server, "Scary", "genre:Horror", grouped=True)
    page.goto(f"{server.url}/#/collections/{key}")
    page.locator(".fan-card").filter(has_text="West").click()
    expect(page.get_by_role("link", name="West 1").first).to_be_visible()


def test_its_covers_have_the_options(page, server):
    horror(server, "West 1")
    page.goto(f"{server.url}/#/collections/{rules(server, 'Scary', 'genre:Horror')}")
    one = cover(page.locator("main"), "West 1")
    one.hover()
    button(one, "More for West 1").click()
    page.get_by_role("dialog", name="More for").get_by_role("button", name="Mark as finished").click()
    wait_until(lambda: row(server, "West 1")["finished"])


def test_another_version_kept_an_order(page, server):
    horror(server, "West 1")
    key = rules(server, "Scary", "genre:Horror")
    page.goto(server.url + "/#/")
    page.evaluate("(s) => sessionStorage.setItem('panelglide-order', s)", json.dumps({"id": key}))
    again_with(page, sort="title")
    page.goto(f"{server.url}/#/collections/{key}")
    shows(page, ["West 1"])


def test_rules_that_were_changed_elsewhere(page, server):
    horror(server, "West 1")
    edit(server, "East 1", publisher="Image")
    key = rules(server, "Scary", "genre:Horror")
    page.goto(f"{server.url}/#/collections/{key}")
    shows(page, ["West 1"])
    server.store.save_filter("admin", key, name="Image", view={"filters": [{"kind": "publisher", "value": "Image"}], "sort": "title", "descending": True, "grouped": False})
    page.get_by_role("link", name="Change rules").click()
    expect(page.get_by_label("Name", exact=True)).to_have_value("Image")
    expect(chips(page).get_by_role("listitem")).to_have_text(["Image×"])
    button(page, "Save").click()
    shows(page, ["East 1"])
    assert server.store.filters("admin")[0]["view"]["descending"] is True


def test_another_library_keeps_what_was_typed(page, server):
    scan(server.store, server.folders, server.store.name_library("Manga", folder="manga"))
    page.goto(server.url + "/#/collections/new")
    page.reload()
    page.get_by_label("Name", exact=True).fill("Typed")
    page.get_by_role("checkbox", name="Show on Home").check()
    page.get_by_role("combobox", name="Library").select_option("Manga")
    show(page, "show:not started")
    expect(page.get_by_role("status").filter(has_text="1 comic")).to_be_visible()
    expect(page.get_by_label("Name", exact=True)).to_have_value("Typed")
    expect(page.get_by_role("checkbox", name="Show on Home")).to_be_checked()
