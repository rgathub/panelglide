"""Files to take along: highlights and notes, and the list of a library."""
import csv
import io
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
    name, data = saved(page, lambda: button(page, "Export list").click())
    assert name == "Comics.csv" and [r["Title"] for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig")))] == ["West 2", "West 1"]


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
