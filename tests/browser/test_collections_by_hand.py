"""Collections made by hand: each has titles of one library."""
import pytest
from screen import button, expect, point, row

from panelglide.scan import scan

pytestmark = pytest.mark.browser
CBL = b"""<?xml version="1.0"?><ReadingList><Name>The War</Name><Books><Book Series="East" Number="1" Volume="" Year=""/></Books></ReadingList>"""


@pytest.fixture
def manga(server):
    key = server.store.name_library("Manga", folder="manga")
    scan(server.store, server.folders, key)
    return key


def mine(server):
    return {c["name"]: c for c in server.store.collections(server.store.user("admin"))}


def other(server, manga):
    return next(r for r in server.store.library(server.store.user("admin")) if r["library"] == manga)


def test_the_picker_has_those_of_its_library(page, server, manga):
    server.store.name_collection("admin", "Ours", library="main")
    server.store.name_collection("admin", "Theirs", library=manga)
    server.store.name_collection("admin", "Undecided")
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    button(page, "Collections").click()
    group = page.get_by_role("group", name="Collections")
    for name, there in (("Ours", 1), ("Undecided", 1), ("Theirs", 0)):
        expect(group.get_by_label(name)).to_have_count(there)
    page.get_by_label("New collection").fill("Fresh")
    button(page, "Create and add").click()
    expect(group.get_by_label("Fresh")).to_be_checked()
    assert mine(server)["Fresh"]["library"] == "main"


def test_the_picker_on_a_cover(page, server, manga):
    server.store.name_collection("admin", "Theirs", library=manga)
    page.goto(server.url + "/#/library")
    holder = page.locator(".holder").filter(has=page.get_by_role("link", name="West 1")).first
    point(holder)
    button(holder, "More for West 1").click()
    window = page.get_by_role("dialog", name="More for")
    button(window, "Collections").click()
    expect(window.get_by_label("New collection")).to_be_visible()
    expect(window.get_by_label("Theirs")).to_have_count(0)


def test_the_page_shows_those_of_the_library(page, server, manga):
    for name, library in (("Ours", "main"), ("Theirs", manga), ("Undecided", None)):
        server.store.name_collection("admin", name, library=library)
    page.goto(server.url + "/#/collections")
    page.reload()
    names = page.locator(".fan-card .name")
    expect(names).to_have_text(["Ours", "Undecided"])
    page.get_by_role("combobox", name="Library").select_option("Manga")
    expect(names).to_have_text(["Theirs", "Undecided"])
    button(page, "New collection").click()
    page.get_by_role("button", name="I choose the titles").click()
    page.get_by_label("Name", exact=True).fill("Ours")      # the other library's name is free here
    button(page, "Create").click()
    expect(page.get_by_role("heading", name="Ours, 0 comics")).to_be_visible()
    assert [c["library"] for c in server.store.collections(server.store.user("admin")) if c["name"] == "Ours"].count(manga) == 1


def test_importing_stays_in_the_library(page, server, manga):
    page.goto(server.url + "/#/collections")
    page.reload()
    page.get_by_role("combobox", name="Library").select_option("Manga")
    page.locator("input[type=file]").set_input_files({"name": "war.cbl", "mimeType": "text/xml", "buffer": CBL})
    expect(page.get_by_text("in the library Manga")).to_be_visible()
    expect(page.get_by_role("region", name="Not in your library").get_by_role("listitem")).to_have_count(1)
    button(page, "Save the list").click()
    expect(page.get_by_role("heading", name="The War, 0 comics")).to_be_visible()
    assert mine(server)["The War"]["library"] == manga


def test_its_address_goes_to_its_library(page, server, manga):
    key = server.store.name_collection("admin", "Theirs", library=manga)
    server.store.collect(key, other(server, manga)["id"], True)
    page.goto(server.url + "/#/library")
    page.reload()
    expect(page.get_by_role("combobox", name="Library").locator("option:checked")).to_have_text("Comics")
    page.goto(f"{server.url}/#/collections/{key}")
    expect(page.get_by_role("heading", name="Theirs, 1 comic")).to_be_visible()
    expect(page.get_by_role("combobox", name="Library").locator("option:checked")).to_have_text("Manga")
