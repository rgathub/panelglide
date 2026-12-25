"""Reading lists: reading on in a collection, sharing it, and .cbl files."""
from pathlib import Path

import pytest

from test_covers import button
from test_reader import browser, expect, finish_reading, listening, page, row, server, sign_in  # noqa: F401

pytestmark = pytest.mark.browser
CBL = b"""<?xml version="1.0"?><ReadingList><Name>The War</Name><Books><Book Series="East" Number="1" Volume="" Year=""/>
<Book Series="West" Number="7" Volume="" Year="2012"/><Book Series="West" Number="2" Volume="" Year=""/><Book Series="Plain" Number="1" Volume="" Year=""/></Books></ReadingList>"""


def of(server, *titles):
    key = server.store.name_collection("admin", "War")
    for t in titles:
        server.store.collect(key, row(server, t)["id"], True)
    return key


def test_reading_goes_on_in_the_collection(page, server):
    key = of(server, "West 2", "East 1", "West 1")
    page.goto(f"{server.url}/#/collections/{key}")
    page.get_by_role("link", name="Start reading").click()
    expect(page).to_have_url(f"{server.url}/#/read/{row(server, 'West 2')['id']}")
    end = page.get_by_role("dialog", name="Finished")
    listening(page)
    finish_reading(page)
    expect(end.get_by_role("heading", name="Next in War: East 1")).to_be_visible()
    end.get_by_role("link", name="Read next").click()
    expect(page).to_have_url(f"{server.url}/#/read/{row(server, 'East 1')['id']}")
    page.goto(f"{server.url}/#/collections/{key}")
    page.reload()
    expect(page.get_by_role("link", name="Continue", exact=True)).to_have_attribute("href", f"#/read/{row(server, 'East 1')['id']}")


@pytest.mark.parametrize("width", [1100, 375])
def test_importing_a_list(page, server, width):
    page.set_viewport_size({"width": width, "height": 760})
    page.goto(server.url + "/#/collections")
    page.locator("input[type=file]").set_input_files({"name": "war.cbl", "mimeType": "text/xml", "buffer": CBL})
    expect(page.get_by_role("heading", name="Import a list")).to_be_visible()
    unsure = page.get_by_role("region", name="Unsure")
    expect(page.get_by_role("region", name="Found").get_by_role("listitem")).to_have_count(2)
    expect(page.get_by_role("region", name="Not in your library").get_by_role("listitem")).to_have_count(1)
    button(unsure, "Choose for Plain 1").click()
    button(unsure, "Plain").click()
    expect(unsure).to_contain_text("Is Plain")
    button(unsure, "Choose for Plain 1").click()
    unsure.get_by_role("searchbox").fill("waiting")
    expect(button(unsure, "Waiting")).to_be_visible()
    button(unsure, "Choose for Plain 1").click()
    page.screenshot(path=f"run/import-{width}.png")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    button(page, "Save the list").click()
    expect(page.get_by_role("heading", name="The War, 3 comics")).to_be_visible()
    gap = page.get_by_role("group", name="West 7 (2012)")
    expect(gap).to_be_visible()
    page.screenshot(path=f"run/list-{width}.png")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    with page.expect_download() as waiting:
        page.get_by_role("link", name="Export").click()
    assert waiting.value.suggested_filename == "The War.cbl" and b"West" in Path(waiting.value.path()).read_bytes()
    button(gap, "Remove West 7 (2012)").click()
    expect(gap).to_have_count(0)


def test_a_file_that_is_none_says_so(page, server):
    page.goto(server.url + "/#/collections")
    page.locator("input[type=file]").set_input_files({"name": "x.cbl", "mimeType": "text/xml", "buffer": b"<x/>"})
    expect(page.get_by_role("alert")).to_contain_text("This is not a reading list")
    page.problems.clear()       # the refusal


def test_sharing(page, server):
    key = of(server, "East 1", "West 2")
    page.goto(f"{server.url}/#/collections/{key}")
    button(page, "Share").click()
    expect(button(page, "Shared")).to_have_attribute("aria-pressed", "true")
    ann = server.store.save_user(name="Ann", tag_access="all")
    hers = server.store.name_collection(ann, "Hers")
    server.store.collect(hers, row(server, "West 1")["id"], True)
    server.store.share_collection(hers, True)
    page.goto(server.url + "/#/collections")
    page.reload()
    expect(page.get_by_text("Hers", exact=True)).to_have_count(0)       # she may not
    server.store.save_user(ann, share=True)
    page.reload()
    expect(page.get_by_text("Shared by Ann")).to_be_visible()
    page.goto(f"{server.url}/#/collections/{hers}")
    expect(page.get_by_role("link", name="Start reading")).to_be_visible()
    for name in ("Arrange", "Rename", "Delete", "Share"):
        expect(button(page, name)).to_have_count(0)
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    button(page, "Collections").click()
    group = page.get_by_role("group", name="Collections")
    expect(group.get_by_label("War")).to_be_visible()
    expect(group.get_by_label("Hers")).to_have_count(0)


def test_the_next_of_the_series_is_not_called_the_next_in_the_list(page, server):
    key = of(server, "West 1", "East 1")
    page.route(f"**/api/comics/{row(server, 'East 1')['id']}", lambda r: r.fulfill(status=500, body="{}"))
    page.goto(f"{server.url}/#/collections/{key}")
    page.get_by_role("link", name="Start reading").click()
    end = page.get_by_role("dialog", name="Finished")
    listening(page)
    finish_reading(page)
    expect(end.get_by_role("heading", name="Next: West 2")).to_be_visible()
    page.problems.clear()
