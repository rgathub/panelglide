"""Looking up the details of many titles: asking, and accepting what was found. The providers answer from canned answers."""
import json
from urllib.parse import parse_qs, urlparse

import pytest
from screen import add_comic, button, expect, row, soon

from panelglide.match import Providers
from panelglide.scan import scan

pytestmark = pytest.mark.browser


def canned(url, headers=None, **_):
    words = parse_qs(urlparse(url).query)["q"][0]
    title = words.split()[0]
    if title == "Three":
        return json.dumps({"items": []}).encode(), "application/json"
    return json.dumps({"items": [{"id": title, "volumeInfo": {"title": title if title == "One" else "Something else", "authors": ["Author"], "publisher": "Big House", "publishedDate": "2011",
                                                             "description": "It is dark.", "categories": ["Horror"]}}]}).encode(), "application/json"


MATCH = Providers(google_key="test", get=canned, wait=0)


@pytest.fixture
def mine(server):
    for title in ("One", "Two", "Three"):
        add_comic(server.uploads, title, series=title)
        opf = server.uploads / "Author" / title / "metadata.opf"
        lines = [x for x in opf.read_text("utf-8").splitlines() if "publisher" not in x and "dc:date" not in x]
        opf.write_text("\n".join(lines), "utf-8")
    scan(server.store, server.folders.mount, "uploads")
    server.store.set("match_google", True)
    return server


def saved(server, title):
    return server.store.details(row(server, title)["id"])[0]


@pytest.mark.parametrize("width", [1440, 375])
def test_select_look_up_and_accept(page, mine, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(mine.url + "/#/library")
    page.get_by_label("Library", exact=True).select_option("uploads")
    expect(page.get_by_role("heading", name="3 comics")).to_be_visible()
    button(page, "Select").click()
    bar = page.get_by_role("group", name="Selected comics")
    button(bar, "Select all 3").click()
    button(bar, "Look up").click()
    ask = bar.get_by_role("group", name="Look up")
    expect(ask.get_by_label("Publisher")).to_be_checked()
    ask.get_by_label("Description").uncheck()
    button(ask, "Look up 3 titles").click()
    expect(page.get_by_role("heading", name="Look-up")).to_be_visible()
    one = page.get_by_role("listitem").filter(has=page.get_by_role("link", name="One", exact=True))
    expect(one).to_contain_text("Sure")
    expect(one.get_by_role("checkbox", name="Publisher")).to_be_checked()
    expect(one.get_by_role("checkbox", name="Description")).not_to_be_checked()      # it was not asked for
    expect(page.get_by_text("Nothing was found for 1 title")).to_be_visible()
    two = page.get_by_role("listitem").filter(has=page.get_by_role("link", name="Two", exact=True))
    expect(two).to_contain_text("Unsure")
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)
    assert saved(mine, "One")["publisher"] == ""
    one.get_by_role("checkbox", name="Year").uncheck()
    button(one, "Accept for One").click()
    expect(one).to_have_count(0)
    assert (saved(mine, "One")["publisher"], saved(mine, "One")["year"]) == ("Big House", None)
    button(two, "Refuse for Two").click()
    expect(two).to_have_count(0)
    assert saved(mine, "Two")["publisher"] == ""


def test_from_the_check_up_and_accept_all(page, mine):
    page.goto(mine.url + "/#/settings/checkup")
    page.get_by_label("Look in").select_option("uploads")
    lacks = page.get_by_role("group", name="Missing details")
    button(lacks, "Look up what is missing in Uploads").click()
    button(lacks.get_by_role("group", name="Look up"), "Look up all titles").click()
    expect(page.get_by_role("heading", name="Look-up")).to_be_visible()
    expect(page.get_by_role("link", name="One", exact=True)).to_be_visible()       # so that it can go
    button(page, "Accept all sure ones").click()
    button(page, "Accept 1 title").click()       # it asked first
    expect(page.get_by_role("link", name="One", exact=True)).to_have_count(0)
    assert saved(mine, "One")["publisher"] == "Big House" and saved(mine, "Two")["publisher"] == ""
