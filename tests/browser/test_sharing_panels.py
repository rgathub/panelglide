"""Panels as files for another PanelGlide, on the screen."""
import json

import pytest
from screen import button, expect, open_form, row, soon, window

pytestmark = pytest.mark.browser


def exported(page, server, title):
    answer = page.request.get(f"{server.url}/api/comics/{row(server, title)['id']}/panels/file")
    assert answer.ok
    return answer.json()


def apart(place, one, other):
    """Whether these two do not lie over each other."""
    a, b = (place.locator(which).first.bounding_box() for which in (one, other))
    return a["x"] + a["width"] <= b["x"] or a["y"] + a["height"] <= b["y"] + 1


def choose(place, data):
    place.locator("input[type=file][accept='.json,.zip']").set_input_files({"name": "x.json", "mimeType": "application/json", "buffer": json.dumps(data).encode()})


@pytest.mark.parametrize("width", [1100, 375])
def test_importing_panels(page, server, width):
    page.set_viewport_size({"width": width, "height": 760})
    data = exported(page, server, "Plain")
    data["pages"][0].update(mode="panels", corrected=True, panels=[{"x": 0, "y": 0, "w": 1, "h": .5}, {"x": 0, "y": .5, "w": 1, "h": .5}])
    page.goto(server.url + "/#/settings/libraries")
    expect(page.get_by_role("link", name="Export the panels of", exact=False).first).to_have_attribute("href", "/api/libraries/main/panels/file")
    part = page.locator(".from-another")
    choose(part, data)
    ready = part.get_by_role("region", name="Ready to import")
    expect(ready).to_contain_text("1 page corrected by hand")
    page.screenshot(path=f"run/panels-{width}.png", full_page=True)
    assert soon(lambda: apart(part, "li b", "li small") and apart(part, ".actions .button.main", ".actions .button:not(.main)"))
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)
    button(part, "Import 1 comic").click()
    expect(part.get_by_role("status")).to_have_text("Imported the panels of 1 comic.")
    assert server.store.pages(row(server, "Plain")["id"])[0]["corrected"]
    choose(part, data)
    expect(part.get_by_role("region", name="Nothing new")).to_be_visible()
    expect(button(part, "Import")).to_have_count(0)
    button(part, "Cancel").click()
    expect(button(part, "Import panels")).to_be_visible()


def test_another_scan_is_ticked_first(page, server):
    data = exported(page, server, "Plain")
    for i, one in enumerate(data["pages"]):
        one["checksum"] = f"{i:08x}-1"
        one["panels"], one["mode"] = [], "full"
    page.goto(server.url + "/#/settings/libraries")
    part = page.locator(".from-another")
    choose(part, data)
    expect(part.get_by_role("region", name="To check")).to_be_visible()
    page.screenshot(path="run/panels-check.png", full_page=True)
    expect(button(part, "Import 0 comics")).to_be_disabled()
    part.get_by_label("Use for Plain").check()
    button(part, "Import 1 comic").click()
    expect(part.get_by_role("status")).to_have_text("Imported the panels of 1 comic.")
    assert server.store.pages(row(server, "Plain")["id"])[0]["mode"] == "full"


@pytest.mark.parametrize("width", [1100, 375])
def test_the_reading_direction(page, server, width):
    page.set_viewport_size({"width": width, "height": 760})
    data = exported(page, server, "Plain")
    data["direction"] = "rtl"
    page.goto(server.url + "/#/settings/libraries")
    part = page.locator(".from-another")
    choose(part, data)
    ready, box = part.get_by_role("region", name="Ready to import"), part.get_by_label("Read from right to left")
    expect(ready).to_contain_text("The panels are the same")
    expect(box).to_be_checked()
    page.screenshot(path=f"run/panels-direction-{width}.png", full_page=True)
    assert soon(lambda: apart(part, "li small", "li label") and page.evaluate("document.documentElement.scrollWidth") <= width)
    assert soon(lambda: box.bounding_box()["y"] < part.locator("li label span").bounding_box()["y"] + 24)      # the text is beside the box
    box.uncheck()
    expect(button(part, "Import 0 comics")).to_be_disabled()
    box.check()
    button(part, "Import 1 comic").click()
    expect(part.get_by_role("status")).to_have_text("Imported the panels of 1 comic.")
    assert server.store.comic(row(server, "Plain")["id"])["direction"] == "rtl"
    choose(part, {**data, "direction": "ltr"})
    expect(ready).to_contain_text("Here it has another direction than its own files say.")
    expect(part.get_by_label("Read from left to right")).not_to_be_checked()


def test_a_wrong_file_says_so(page, server):
    page.goto(server.url + "/#/settings/libraries")
    part = page.locator(".from-another")
    choose(part, {"no": "panels"})
    expect(part.get_by_role("alert")).to_contain_text("This is not a file with panels from PanelGlide")
    page.problems.clear()       # the browser says that the file was refused


def test_the_panels_of_one_comic(page, server):
    open_form(page, server, "Plain")
    window(page).get_by_role("tab", name="Files").click()
    part = window(page).get_by_role("group", name="Panels", exact=True)
    with page.expect_download() as kept:
        part.get_by_role("link", name="Export panels").click()
    assert kept.value.suggested_filename == "Plain.panels.json"
    choose(part, json.loads(open(kept.value.path(), encoding="utf-8").read()))
    expect(part.get_by_role("region", name="Nothing new")).to_be_visible()
    page.screenshot(path="run/panels-comic.png")
