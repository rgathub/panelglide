"""Your year in Stats."""
import time

import pytest
from test_reader import browser, expect, page, row, server  # noqa: F401 (fixtures)

pytestmark = pytest.mark.browser


def test_a_year_and_its_picture(page, server):
    west, plain = row(server, "West 1")["id"], row(server, "Plain")["id"]
    with server.store.db() as db:
        db.executemany("INSERT INTO reading VALUES ('admin',?,?,?,?)", [(west, "2024-03-01", 3600, 30), (plain, "2024-07-01", 600, 5)])
        db.execute("INSERT INTO finishes VALUES ('admin',?,?)", (west, time.mktime((2024, 3, 1, 12, 0, 0, 0, 0, -1))))
    page.goto(f"{server.url}/#/stats")
    year = page.get_by_role("region", name="Your year")
    expect(year).to_contain_text("No reading in")
    expect(year.get_by_role("button", name="Save as picture")).to_have_count(0)
    year.get_by_label("Year").select_option("2024")
    expect(year.get_by_text("1 h 10 min")).to_be_visible()
    expect(year.locator(".figures")).to_contain_text("March")
    expect(year.locator(".tops")).to_contain_text("West")
    expect(year.get_by_role("link", name="West 1")).to_be_visible()
    with page.expect_download() as download:
        year.get_by_role("button", name="Save as picture").click()
    assert download.value.suggested_filename == "panelglide-2024.png"
    with open(download.value.path(), "rb") as f:
        data = f.read()
    assert data[:4] == b"\x89PNG" and len(data) > 20_000
