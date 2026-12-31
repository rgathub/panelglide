"""Match in the edit window, in a real browser. The providers answer from canned answers, never the internet."""
import io
import json

import pytest
from PIL import Image
from screen import box, details, expect, open_form, soon, window

from panelglide.fetch import FetchError
from panelglide.match import Providers

pytestmark = pytest.mark.browser

GOOGLE = {"items": [{"id": "g1", "volumeInfo": {
    "title": "The Long Night", "authors": ["Ann One"], "publisher": "Big House", "publishedDate": "2011-03-01",
    "description": "It is dark.", "imageLinks": {"thumbnail": "https://books.google.com/books/content?id=g1"}}}]}


def canned(url, headers=None, **_):
    if "broken" in url:
        raise FetchError("the provider did not answer")
    if "q=many" in url:
        return json.dumps({"items": [{"id": f"m{i}", "volumeInfo": {"title": f"Book {i}", "imageLinks": {
            "thumbnail": f"https://books.google.com/books/content?id=m{i}"}}} for i in range(10)]}).encode(), "application/json"
    if url.startswith("https://www.googleapis.com/books/v1/volumes"):
        return json.dumps(GOOGLE).encode(), "application/json"
    raise FetchError("nothing canned for " + url)


MATCH = Providers(google_key="test", get=canned, wait=0)


def blue():
    shot = io.BytesIO()
    Image.new("RGB", (300, 450), (0, 0, 250)).save(shot, "JPEG")
    return shot.getvalue()


def turn_google_on(page, server):
    page.goto(server.url + "/#/settings/match")
    match = page.get_by_role("heading", name="Match").locator("..")
    expect(match.get_by_text("Needs PANELGLIDE_COMICVINE_KEY")).to_be_visible()
    match.get_by_label("Use Google Books").click()      # not `check`, which looks at once whether it is ticked
    expect(match.get_by_text("On", exact=True)).to_be_visible()        # the server has it
    assert server.store.get("match_google") is True


def test_a_match_fills_the_form_and_saves_nothing_by_itself(page, server):
    page.route("**/api/pictures", lambda r: r.fulfill(status=200, content_type="image/jpeg", body=blue()))
    turn_google_on(page, server)
    key = open_form(page, server, "West 1")
    edit = window(page)
    edit.get_by_role("tab", name="Match").click()
    expect(edit.get_by_label("Search for")).to_have_value("West 1")
    edit.get_by_role("button", name="Search").click()
    edit.get_by_role("button", name="Pick The Long Night, 2011").click()
    for name in ("Title", "Authors", "Description", "Cover"):
        edit.get_by_role("checkbox", name=name).uncheck()
    expect(edit.get_by_role("checkbox", name="Publisher")).to_be_checked()
    edit.get_by_role("button", name="Apply").click()
    expect(edit.get_by_role("tab", name="Details")).to_have_attribute("aria-selected", "true")
    expect(box(page, "Publisher")).to_have_value("Big House")
    expect(box(page, "Year")).to_have_value("2011")
    expect(box(page, "Title")).to_have_value("West 1")
    assert details(server, "West 1")["publisher"] == "Press"         # not saved yet
    edit.get_by_role("button", name="Save and close").click()
    expect(window(page)).to_have_count(0)
    saved = server.store.details(key)[0]
    assert (saved["publisher"], saved["year"], saved["title"]) == ("Big House", 2011, "West 1")
    assert server.store.matched(key)["provider"] == "google"
    open_form(page, server, "West 1")
    window(page).get_by_role("tab", name="Match").click()
    expect(window(page).get_by_text("Matched with Google Books on")).to_be_visible()


def test_a_match_that_was_not_kept_is_not_remembered(page, server):
    page.route("**/api/pictures", lambda r: r.fulfill(status=200, content_type="image/jpeg", body=blue()))
    turn_google_on(page, server)
    key = open_form(page, server, "West 1")
    edit = window(page)
    edit.get_by_role("tab", name="Match").click()
    edit.get_by_role("button", name="Search").click()
    edit.get_by_role("button", name="Pick The Long Night, 2011").click()
    for name in ("Title", "Authors", "Description", "Cover", "Year"):
        edit.get_by_role("checkbox", name=name).uncheck()
    edit.get_by_role("button", name="Apply").click()
    box(page, "Publisher").fill("Other")
    box(page, "Year").fill("1987")
    edit.get_by_role("button", name="Save", exact=True).click()
    expect(edit.get_by_text("Saved", exact=True)).to_be_visible()
    assert server.store.details(key)[0]["year"] == 1987 and server.store.matched(key) is None


def test_a_cover_alone_is_a_match_too(page, server):
    page.route("**/api/pictures", lambda r: r.fulfill(status=200, content_type="image/jpeg", body=blue()))
    turn_google_on(page, server)
    key = open_form(page, server, "West 1")
    edit = window(page)
    edit.get_by_role("tab", name="Match").click()
    edit.get_by_role("button", name="Search").click()
    edit.get_by_role("button", name="Pick The Long Night, 2011").click()
    expect(edit.get_by_role("checkbox", name="Cover")).to_be_checked()
    for name in ("Title", "Authors", "Description", "Publisher", "Year"):
        edit.get_by_role("checkbox", name=name).uncheck()
    edit.get_by_role("button", name="Apply").click()
    edit.get_by_role("button", name="Save", exact=True).click()
    expect(edit.get_by_text("Saved", exact=True)).to_be_visible()
    assert server.store.matched(key)["id"] == "g1" and server.store.comic(key)["own_cover"]


def test_saving_before_apply_does_not_lose_what_is_ticked(page, server):
    page.route("**/api/pictures", lambda r: r.fulfill(status=200, content_type="image/jpeg", body=blue()))
    turn_google_on(page, server)
    key = open_form(page, server, "West 1")
    edit = window(page)
    edit.get_by_role("tab", name="Match").click()
    edit.get_by_role("button", name="Search").click()
    edit.get_by_role("button", name="Pick The Long Night, 2011").click()
    expect(edit.get_by_role("img", name="The cover now")).to_be_visible()
    edit.get_by_role("tab", name="Details").click()
    edit.get_by_role("button", name="Save", exact=True).click()
    expect(edit.get_by_role("alert")).to_contain_text("Apply")
    expect(edit.get_by_role("tab", name="Match")).to_have_attribute("aria-selected", "true")
    assert server.store.details(key)[0]["publisher"] == "Press"
    edit.get_by_role("button", name="Back to the results").click()
    expect(edit.get_by_role("alert")).to_have_count(0)
    edit.get_by_role("button", name="Pick The Long Night, 2011").click()
    expect(edit.get_by_role("img", name="The cover now")).to_be_visible()
    edit.get_by_role("button", name="Close the window").click()
    edit.get_by_role("button", name="Keep editing").click()        # it asked first
    edit.get_by_role("button", name="Apply").click()
    edit.get_by_role("button", name="Save", exact=True).click()
    expect(edit.get_by_text("Saved", exact=True)).to_be_visible()
    assert server.store.details(key)[0]["publisher"] == "Big House"
    box(page, "Publisher").fill("Other")
    expect(edit.get_by_text("Saved", exact=True)).to_have_count(0)


def test_a_provider_error_is_said_and_the_details_still_save(page, server):
    turn_google_on(page, server)
    open_form(page, server, "West 1")
    edit = window(page)
    edit.get_by_role("tab", name="Match").click()
    edit.get_by_label("Search for").fill("broken")
    edit.get_by_role("button", name="Search").click()
    expect(edit.get_by_role("alert")).to_contain_text("did not answer")
    edit.get_by_role("tab", name="Details").click()
    box(page, "Publisher").fill("Mine")
    edit.get_by_role("button", name="Save and close").click()
    expect(window(page)).to_have_count(0)
    assert soon(lambda: details(server, "West 1")["publisher"] == "Mine")
    page.problems.clear()       # the browser logs the 502


def test_with_no_provider_on_it_says_how(page, server):
    open_form(page, server, "West 1")
    window(page).get_by_role("tab", name="Match").click()
    expect(window(page).get_by_role("link", name="Turn one on in Settings")).to_be_visible()


def test_a_provider_that_is_on_but_has_no_key_says_which(page, server, monkeypatch):
    monkeypatch.setitem(MATCH._keys, "google", None)
    server.store.set("match_google", True)       # turned on before it needed one
    open_form(page, server, "West 1")
    window(page).get_by_role("tab", name="Match").click()
    expect(window(page).get_by_text("Google Books needs PANELGLIDE_GOOGLE_KEY in the container")).to_be_visible()


def test_few_covers_load_at_once_and_none_after_leaving(page, server):
    held, seen = [], []
    page.route("**/api/pictures", lambda r: (held.append(r), seen.append(r.request.post_data_json["url"])))
    turn_google_on(page, server)
    open_form(page, server, "West 1")
    edit = window(page)
    edit.get_by_role("tab", name="Match").click()
    edit.get_by_label("Search for").fill("many")
    edit.get_by_role("button", name="Search").click()
    expect(edit.locator(".results li")).to_have_count(10)
    page.wait_for_timeout(500)
    assert len(seen) == 3
    held.pop(0).fulfill(status=200, content_type="image/jpeg", body=blue())
    expect(edit.locator(".results img")).to_have_count(1)
    page.wait_for_timeout(300)
    assert len(seen) == 4
    # A picked one does not wait behind the others, which are given up
    edit.get_by_role("button", name="Pick Book 9").click()
    expect(edit.get_by_text("Fetching")).to_be_visible()
    page.wait_for_timeout(500)
    assert len(seen) == 5 and seen[-1].endswith("m9")


def test_a_provider_without_its_key_is_shown_as_off(page, server):
    server.store.set("match_google", True)       # turned on while there was a key
    page.goto(server.url + "/#/settings/match")
    row_ = page.locator(".rows li").filter(has_text="Google Books")
    page.route("**/api/match/providers", lambda route: route.fulfill(json=[
        {"id": "google", "name": "Google Books", "ready": False, "needs": ["PANELGLIDE_GOOGLE_KEY"], "on": True}]))
    page.reload()
    expect(row_.get_by_text("Needs PANELGLIDE_GOOGLE_KEY")).to_be_visible()
    expect(row_.get_by_role("checkbox")).not_to_be_checked()
    expect(row_.get_by_text("Off", exact=True)).to_be_visible()


def test_a_result_that_is_only_called_tpb_does_not_rename_the_comic(page, server):
    server.store.set("match_google", True)
    asked = []

    def answer(route):
        asked.append(route.request.url)
        route.fulfill(json=[{"provider": "google", "id": "t", "title": "TPB", "series": "West", "series_index": 1, "year": 1999, "publisher": "",
                             "description": "", "authors": [], "roles": [], "genres": [], "cover": None, "full": True}])
    page.route("**/match?**", answer)
    open_form(page, server, "West 1")
    box(page, "Title").fill("v01")
    box(page, "Series").fill("Far West")
    edit = window(page)
    edit.get_by_role("tab", name="Match").click()
    expect(edit.get_by_label("Search for")).to_have_value("Far West v01")
    edit.get_by_role("button", name="Search").click()
    # The place of a missing cover is inside its result, not over the page's corner
    result, gap = edit.locator(".results button").bounding_box(), edit.locator(".results .no-cover").bounding_box()
    assert result["x"] <= gap["x"] and result["y"] <= gap["y"] and gap["y"] + gap["height"] <= result["y"] + result["height"]
    edit.get_by_role("button", name="Pick TPB, 1999").click()
    expect(edit.get_by_role("checkbox", name="Title")).not_to_be_checked()
    expect(edit.get_by_role("checkbox", name="Year")).to_be_checked()
    assert "q=Far+West+v01&series=Far+West&number=" in asked[0]
    # Something else that is typed is what is searched, without the form's series and number
    edit.get_by_label("Search for").fill("Batman")
    edit.get_by_role("button", name="Search").click()
    expect(edit.get_by_role("button", name="Pick TPB, 1999")).to_be_visible()
    assert asked[1].endswith("q=Batman&series=&number=")


def test_the_isbn_goes_with_the_search(page, server):
    turn_google_on(page, server)
    open_form(page, server, "Plain")
    edit = window(page)
    edit.get_by_role("textbox", name="ISBN").fill("978-0-306-40615-7")
    edit.get_by_role("tab", name="Match").click()
    with page.expect_request(lambda r: "/match?" in r.url) as sent:
        edit.get_by_role("button", name="Search").click()
    assert sent.value.url.endswith("isbn=978-0-306-40615-7")
