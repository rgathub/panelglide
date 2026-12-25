"""Author pages in a real browser: photo, years and text, and looking them up. Answers are canned, never the internet's."""
import io

import pytest
from PIL import Image
from test_people import Web, article, on_commons
from test_reader import browser, page, server, wait_until  # noqa: F401 (fixtures)

from panelglide.people import People

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect
pytestmark = pytest.mark.browser
NAME = "Zoë Kravić"
WORDS = "Zoë Kravić is a writer. She lives in Zagreb."


def photo(colour="green"):
    out = io.BytesIO()
    Image.new("RGB", (500, 640), colour).save(out, "JPEG")
    return out.getvalue()


def people(store):
    return People(store, get=Web([
        article(7, NAME, born=1948, died=2015, image="A_1.jpg", more="She wrote ''West''.", text=WORDS),
        article(8, NAME + " (painter)", born=1901, index=2, text="A painter.")], [on_commons("A_1.jpg")]), picture=lambda url: photo(), wait=0, slowly=0, pause=0)


def author(page, server):  # noqa: F811
    page.goto(f"{server.url}/#/authors/Zo%C3%AB%20Kravi%C4%87")
    expect(page.get_by_role("heading", name=NAME, exact=False).first).to_be_visible()


def turn_on(server):  # noqa: F811
    server.store.set("match_authors", True)


def dialog(page):  # noqa: F811
    return page.get_by_role("dialog", name="Edit author")


def look_up(page, server):  # noqa: F811
    turn_on(server)
    page.route("**/api/pictures", lambda r: r.fulfill(status=200, content_type="image/jpeg", body=photo()))
    author(page, server)
    page.get_by_role("button", name="Edit author").click()
    dialog(page).get_by_role("button", name="Look up", exact=True).click()
    expect(dialog(page).get_by_role("listitem")).to_have_count(2)


def test_choosing_someone_and_saving(page, server):  # noqa: F811
    look_up(page, server)
    first = dialog(page).get_by_role("listitem").first
    expect(first).to_contain_text("1948–2015")
    expect(first).to_contain_text("Their article names West")
    first.get_by_role("button", name=f"Use {NAME}").click()
    expect(dialog(page).get_by_label("About the author")).to_have_value(WORDS)
    expect(dialog(page).get_by_label("Years")).to_have_value("1948–2015")
    assert not server.store.data.joinpath("authors").exists()        # nothing is saved yet
    dialog(page).get_by_role("button", name="Save").click()
    expect(dialog(page)).to_have_count(0)
    expect(page.get_by_text(WORDS)).to_be_visible()
    expect(page.get_by_role("img", name=NAME)).to_be_visible()
    expect(page.get_by_role("link", name="Wikipedia")).to_have_attribute("href", f"https://en.wikipedia.org/wiki/{NAME.replace(' ', '_')}")
    expect(page.get_by_text("Photo by Pat Lens")).to_be_visible()
    top = page.locator(".who")
    assert top.bounding_box()["width"] > 1200 and top.locator("img").bounding_box()["x"] == page.get_by_role("heading", name="Series").evaluate("h => h.getBoundingClientRect().x + parseFloat(getComputedStyle(h).paddingLeft)")
    expect(page.get_by_role("button", name="Edit author")).to_be_focused()
    # The list of authors shows the photo
    page.goto(server.url + "/#/authors")
    card = page.locator(".fan-card", has_text=NAME)
    expect(card.locator("img.portrait")).to_be_visible()
    wait_until(lambda: card.locator("img.portrait").evaluate("i => i.naturalWidth") > 0)
    assert page.problems == []


def test_ones_own_words_stay_when_someone_is_chosen(page, server):  # noqa: F811
    look_up(page, server)
    dialog(page).get_by_label("About the author").fill("My own words.")
    dialog(page).get_by_role("button", name=f"Use {NAME}", exact=True).click()
    expect(dialog(page).get_by_label("About the author")).to_have_value("My own words.")
    expect(dialog(page).get_by_text("Your words stay")).to_be_visible()
    dialog(page).get_by_role("button", name="Take the found text").click()
    expect(dialog(page).get_by_label("About the author")).to_have_value(WORDS)
    dialog(page).get_by_label("About the author").fill("")
    dialog(page).get_by_label("About the author").fill("My own words.")
    dialog(page).get_by_role("button", name="Save").click()
    expect(dialog(page)).to_have_count(0)
    expect(page.locator(".credits")).to_contain_text("Photo by Pat Lens")        # only the photo is from there
    expect(page.locator(".credits")).not_to_contain_text("From")


def test_ones_own_photo_and_taking_it_away(page, server):  # noqa: F811
    author(page, server)
    page.get_by_role("button", name="Edit author").click()
    expect(dialog(page).get_by_text("Looking up authors is off")).to_be_visible()
    dialog(page).get_by_label("Photo of the author").set_input_files({"name": "me.jpg", "mimeType": "image/jpeg", "buffer": photo("blue")})
    dialog(page).get_by_role("button", name="Save").click()
    expect(page.get_by_role("img", name=NAME)).to_be_visible()
    expect(page.get_by_text("Photo by")).to_have_count(0)
    page.get_by_role("button", name="Edit author").click()
    dialog(page).get_by_role("button", name="Remove the photo").click()
    dialog(page).get_by_role("button", name="Save").click()
    expect(dialog(page)).to_have_count(0)
    expect(page.get_by_role("img", name=NAME)).to_have_count(0)
    assert page.problems == []


def test_closing_with_changes_asks(page, server):  # noqa: F811
    author(page, server)
    page.get_by_role("button", name="Edit author").click()
    dialog(page).get_by_label("Years").fill("1900")
    page.keyboard.press("Escape")
    expect(dialog(page).get_by_text("Your changes are not saved.")).to_be_visible()
    dialog(page).get_by_role("button", name="Keep editing").click()
    expect(dialog(page).get_by_label("Years")).to_have_value("1900")
    page.keyboard.press("Escape")
    dialog(page).get_by_role("button", name="Leave without saving").click()
    expect(dialog(page)).to_have_count(0)
    assert page.problems == []


def test_all_authors_from_settings(page, server):  # noqa: F811
    page.goto(server.url + "/#/settings/match")
    part = page.get_by_role("region", name="Authors")
    expect(part.get_by_role("button", name="Look up all authors")).to_have_count(0)
    part.get_by_label("Look up authors").check()
    part.get_by_role("button", name="Look up all authors").click()
    # Two people have the name, so it is one to look at
    expect(part.get_by_role("link", name=NAME)).to_be_visible(timeout=15_000)
    expect(part.get_by_role("button", name="Stop")).to_have_count(0)
    part.get_by_role("link", name=NAME).click()
    expect(page.get_by_role("button", name="Edit author")).to_be_visible()
    assert page.problems == []


@pytest.mark.parametrize("size", [(390, 760), (780, 390)])
def test_it_fits_a_phone(page, server, size):  # noqa: F811
    page.set_viewport_size({"width": size[0], "height": size[1]})
    look_up(page, server)
    dialog(page).get_by_role("button", name=f"Use {NAME}", exact=True).click()
    save = dialog(page).get_by_role("button", name="Save")
    save.scroll_into_view_if_needed()
    expect(save).to_be_in_viewport(ratio=1)
    assert page.evaluate("document.querySelector('.author-window').scrollWidth <= document.querySelector('.author-window').clientWidth")
    save.click()
    expect(page.get_by_text(WORDS)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
