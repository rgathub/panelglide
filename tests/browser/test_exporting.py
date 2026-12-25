"""Files to take along: highlights and notes, and the list of a library."""
import csv
import io
import zipfile
from pathlib import Path

import pytest

from test_covers import button
from test_reader import browser, expect, page, row, server  # noqa: F401

pytestmark = pytest.mark.browser


def saved(page, press):
    with page.expect_download() as waiting:
        press()
    return waiting.value.suggested_filename, Path(waiting.value.path()).read_bytes()


def test_the_list_as_it_is_shown(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_label("Show", exact=True).select_option("genre:Comics")
    button(page, "Sorted low to high").click()
    expect(page.get_by_role("heading", name="2 of 5 comics")).to_be_visible()
    button(page, "Export").click()
    name, data = saved(page, lambda: button(page, "A list for a spreadsheet").click())
    assert name == "Comics.csv" and [r["Title"] for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig")))] == ["West 2", "West 1"]


def test_details_to_take_along(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_label("Show", exact=True).select_option("genre:Comics")
    expect(page.get_by_role("heading", name="2 of 5 comics")).to_be_visible()
    button(page, "Export").click()
    name, data = saved(page, lambda: button(page, "Details for other apps").click())
    expect(page.get_by_role("dialog")).to_have_count(0)
    files = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert name == "Comics details.zip" and len(files) == 2 and all(f.endswith(".opf") for f in files)
    key = row(server, "West 1")["id"]
    page.goto(f"{server.url}/#/comic/{key}")
    name, data = saved(page, lambda: (button(page, "Download").click(), button(page, "With details").click()))
    assert name.endswith(".cbz") and b"West 1" in zipfile.ZipFile(io.BytesIO(data)).read("ComicInfo.xml")
    page.route("**/file?details=true&look=true", lambda r: r.fulfill(status=422, content_type="application/json", body='{"detail": "Cannot read this file: it is damaged"}'))
    button(page, "Download").click()
    button(page, "With details").click()
    expect(page.get_by_text("Cannot read this file: it is damaged")).to_be_visible()
    page.problems.clear()       # the refusal


def test_notes(page, server):
    key = row(server, "Plain")["id"]
    server.store.bookmark("admin", key, 1, 0, "")
    page.goto(f"{server.url}/#/comic/{key}")
    marks = page.get_by_role("region", name="Bookmarks")
    expect(marks).to_be_visible()
    expect(marks.get_by_role("link", name="Export")).to_have_count(0)       # there is no note
    server.store.bookmark("admin", key, 1, 0, "Look at this")
    page.reload()
    name, data = saved(page, lambda: marks.get_by_role("link", name="Export").click())
    assert name == "Plain.md" and "Look at this" in data.decode()
    page.goto(server.url + "/#/bookmarks")
    name, data = saved(page, lambda: page.get_by_role("link", name="Export").click())
    assert name == "Highlights and notes.md" and "# Plain" in data.decode()
