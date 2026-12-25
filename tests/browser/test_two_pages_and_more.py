"""Two pages side by side, finishing near the end, downloads, signed-in devices, and the size of covers."""
import io
import re
import time
import zipfile

import pytest
from PIL import Image
from test_covers import button
from test_offline import keep
from test_reader import (BLUE, GREEN, RED, YELLOW, add_comic, browser, expect, fixer, further, listening, middle, page, read, row,  # noqa: F401 (fixtures)
                         server, sign_in, wait_until, where)

from panelglide.scan import scan

pytestmark = pytest.mark.browser


@pytest.fixture
def long(server):
    """A comic of 20 pages, without panels. It is in the folder that may change."""
    add_comic(server.uploads, "Long", pages=20)
    scan(server.store, server.uploads.parent, "uploads")
    with server.store.db() as db:
        db.execute("UPDATE comics SET state='queued' WHERE title='Long'")
    return row(server, "Long")["id"]


def shown(page):
    return page.locator(".stage img").evaluate_all("all => all.map((i) => i.alt)")


def two(page):
    if "hushed" in page.locator(".reader").get_attribute("class"):
        page.keyboard.press("m")
    button(page, "Two pages").click()


@pytest.mark.parametrize("known", [True, False])
def test_two_pages_side_by_side(page, server, known):
    title = "West 1" if known else "Waiting"
    read(page, server, title)
    two(page)
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Pages 2–3 of 3")
    expect(page.locator(".message")).to_have_count(0)
    assert shown(page) == ["Page 2", "Page 3"]
    a, b = (i.bounding_box() for i in page.locator(".stage img").all())
    assert abs(a["x"] + a["width"] - b["x"]) < 1 and abs(a["height"] - 860) < 2 and abs(a["x"] - (1440 - b["x"] - b["width"])) < 1
    assert abs(a["width"] / a["height"] - 900 / 1200) < .01
    wait_until(lambda: row(server, title)["page"] == 1)
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Finished")).to_be_visible()
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".where")).to_have_text("Pages 2–3 of 3")
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".where")).to_have_text("Page 1 of 3")


def test_right_to_left_pairs(page, server):
    read(page, server, "East 1")
    two(page)
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".where")).to_have_text("Pages 2–3 of 3")
    assert shown(page) == ["Page 3", "Page 2"]


def test_changing_the_direction_moves_the_pictures(page, server):
    read(page, server, "West 1")
    two(page)
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Pages 2–3 of 3")
    page.keyboard.press("m")
    further(page, "Right to left").click()
    wait_until(lambda: shown(page) == ["Page 3", "Page 2"])
    assert page.locator(".stage img").evaluate_all("all => all.map((i) => i.src.match(/pages.(\\d)/)[1])") == ["2", "1"]


def test_shifting_pages_is_remembered(page, server):
    read(page, server, "West 1")
    two(page)
    further(page, "Shift pages by one").click()
    expect(page.locator(".where")).to_have_text("Pages 1–2 of 3")
    page.keyboard.press("Escape")       # the menu
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_have_count(0)
    read(page, server, "West 1")
    two(page)
    expect(page.locator(".where")).to_have_text("Pages 1–2 of 3")
    further(page, "Shift pages by one").click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3")


def test_an_upright_screen_shows_one_page(page, server):
    page.goto(f"{server.url}/#/settings/reading")
    button(page, "Two pages").click()
    read(page, server, "West 1")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Pages 2–3 of 3")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator(".where")).to_have_text("Page 2 of 3")
    page.keyboard.press("m")
    expect(button(page, "Two pages")).to_have_count(0)
    expect(button(page, "Full page")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Page 3 of 3")
    page.set_viewport_size({"width": 844, "height": 390})
    expect(page.locator(".unseen[role=status]")).to_have_text("Pages 2–3 of 3")


def test_zoom_the_slider_and_a_bookmark_on_two_pages(page, server):
    read(page, server, "West 1")
    two(page)
    page.get_by_label("Page", exact=True).fill("2")
    expect(page.locator(".where")).to_have_text("Pages 2–3 of 3")
    wait_until(lambda: row(server, "West 1")["page"] == 1)
    page.locator(".reader").focus()
    page.keyboard.press("b")
    expect(page.locator(".ribbon")).to_have_count(1)
    with server.store.db() as db:
        wait_until(lambda: [r[0] for r in db.execute("SELECT page FROM bookmarks")] == [1])
    page.mouse.move(300, 400)
    page.mouse.wheel(0, -400)
    wait_until(lambda: page.locator(".stage").bounding_box()["height"] > 900)
    page.reload()
    further(page, "Left to right")
    two(page)
    page.keyboard.press("Escape")       # the menu


def test_fixing_either_of_two_pages(page, server):
    read(page, server, "West 1")
    two(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("m")
    fixer(page, "Fix panels on page 3").click()
    expect(page.locator(".editor")).to_be_visible()
    page.get_by_role("button", name="Panel 4").click()
    page.get_by_role("button", name="Delete panel").click()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    pages = page.request.get(f"{server.url}/api/comics/{row(server, 'West 1')['id']}").json()["pages"]
    assert [len(p["panels"]) for p in pages] == [4, 4, 3]


def test_one_page_of_two_that_does_not_load(page, server):
    page.route("**/pages/2?*", lambda r: r.fulfill(status=422, json={"detail": "bad"}))
    page.goto(f"{server.url}/#/settings/reading")
    button(page, "Two pages").click()
    page.goto(f"{server.url}/#/read/{row(server, 'West 1')['id']}")
    listening(page)
    page.keyboard.press("ArrowRight")
    expect(page.get_by_text("Page 3 did not load")).to_be_visible()
    page.unroute("**/pages/2?*")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".message")).to_have_count(0)
    assert shown(page) == ["Page 2", "Page 3"]
    page.problems.clear()


def to_page(page, number):
    page.get_by_label("Page", exact=True).fill(str(number - 2))
    page.locator(".reader").focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text(f"Page {number} of 20")


def test_closing_near_the_end_finishes(page, server, long):
    page.goto(f"{server.url}/#/comic/{long}")
    page.get_by_role("link", name="Read", exact=True).click()
    listening(page)
    to_page(page, 19)
    page.keyboard.press("Escape")
    expect(page.get_by_text("Marked as finished, 1 page left.")).to_be_visible()
    assert row(server, "Long")["finished"]
    page.get_by_role("button", name="Keep my place").click()
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    expect(page.get_by_text("Marked as finished")).to_have_count(0)
    assert (row(server, "Long")["finished"], row(server, "Long")["page"]) == (None, 18)
    # Looking again without reading on changes nothing
    page.get_by_role("link", name="Continue reading").click()
    expect(page.locator(".where")).to_have_text("Page 19 of 20")
    listening(page)
    page.keyboard.press("Escape")
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    time.sleep(.7)
    assert not row(server, "Long")["finished"]


def test_closing_earlier_or_with_the_slider_or_switched_off_keeps_the_place(page, server, long):
    def closed():
        page.keyboard.press("Escape")
        expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
        time.sleep(.7)
        assert not row(server, "Long")["finished"]

    page.goto(f"{server.url}/#/comic/{long}")
    page.get_by_role("link", name="Read", exact=True).click()
    listening(page)
    to_page(page, 18)
    closed()
    page.get_by_role("link", name="Continue reading").click()
    listening(page)
    page.get_by_label("Page", exact=True).fill("19")
    closed()
    page.goto(f"{server.url}/#/settings/reading")
    page.get_by_label("Finish a comic when I close it near the end").uncheck()
    wait_until(lambda: not server.store.user("admin")["near_end"])
    page.goto(f"{server.url}/#/comic/{long}")
    page.get_by_role("link", name="Read from beginning").click()
    listening(page)
    to_page(page, 20)
    closed()


def test_turning_to_one_page_counts_what_is_shown(page, server, long):
    """The pair 18–19 of 20 has one page left, its first page alone has two, which is not near the end."""
    page.goto(f"{server.url}/#/comic/{long}")
    page.get_by_role("link", name="Read", exact=True).click()
    listening(page)
    two(page)
    page.get_by_label("Page", exact=True).fill("16")
    page.locator(".reader").focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Pages 18–19 of 20")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator(".where")).to_have_text("Page 18 of 20")
    page.keyboard.press("Escape")
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    time.sleep(.7)
    assert not row(server, "Long")["finished"]


def test_no_finishing_while_the_server_is_away(page, server, long):
    page.goto(f"{server.url}/#/comic/{long}")
    page.get_by_role("link", name="Read", exact=True).click()
    listening(page)
    refused = []
    page.route("**/api/**", lambda r: (refused.append(r.request.url), r.abort()))
    to_page(page, 19)
    expect(page.get_by_text("Place not saved yet")).to_be_visible()
    page.keyboard.press("Escape")
    page.unroute("**/api/**")
    wait_until(lambda: row(server, "Long")["page"] == 18)
    assert not row(server, "Long")["finished"]
    said = lambda: [p for p in page.problems if "ERR_FAILED" in p]       # noqa: E731
    for _ in range(250):        # one for each, and on a busy computer some come late
        if len(said()) >= len(refused):
            break
        page.wait_for_timeout(20)
    page.problems[:] = [p for p in page.problems if p not in said()]


def test_no_finishing_while_the_server_hangs(page, server, long):
    page.goto(f"{server.url}/#/comic/{long}")
    page.get_by_role("link", name="Read", exact=True).click()
    listening(page)
    held = []
    page.route("**/place", lambda r: held.append(r))
    to_page(page, 19)
    page.wait_for_timeout(4000)
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_have_count(0)
    for r in held:
        r.continue_()
    wait_until(lambda: page.evaluate("1") and row(server, "Long")["page"] == 18)
    page.wait_for_timeout(500)
    assert not row(server, "Long")["finished"]


def test_the_end_forgets_an_earlier_closing(page, server, long):
    page.goto(f"{server.url}/#/read/{long}")
    listening(page)
    to_page(page, 19)
    page.evaluate("location.hash = '#/'")
    expect(page.locator(".reader")).to_have_count(0)
    page.evaluate("id => { location.hash = `#/read/${id}`; }", long)
    listening(page)
    page.get_by_label("Page", exact=True).fill("19")
    page.locator(".reader").focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Finished")).to_be_visible()
    page.evaluate("id => { location.hash = `#/comic/${id}`; }", long)
    expect(page.get_by_role("link", name="Read again")).to_be_visible()
    expect(page.get_by_role("button", name="Keep my place")).to_have_count(0)


def test_keeping_the_place_works_once_the_server_is_back(page, server, long):
    page.goto(f"{server.url}/#/comic/{long}")
    page.get_by_role("link", name="Read", exact=True).click()
    listening(page)
    to_page(page, 19)
    page.keyboard.press("Escape")
    keep_it = page.get_by_role("button", name="Keep my place")
    expect(keep_it).to_be_visible()
    wait_until(lambda: row(server, "Long")["finished"])
    gone = []
    page.route("**/place", lambda r: r.continue_() if gone else (gone.append(1), r.abort()))
    keep_it.click()
    wait_until(lambda: page.evaluate("1") and row(server, "Long")["page"] == 18 and not row(server, "Long")["finished"])
    with server.store.db() as db:
        assert not db.execute("SELECT 1 FROM finishes WHERE comic_id=?", (long,)).fetchone(), "it still counts as finished"
    wait_until(lambda: page.evaluate("1") and page.problems)      # which also lets it arrive
    page.problems.clear()


def test_reopening_from_home_can_still_keep_the_place(page, server, long):
    page.goto(f"{server.url}/#/")
    page.get_by_label("Library", exact=True).first.select_option(label="Uploads")
    server.store.save_place(server.store.user("admin")["id"], long, 5, 0)
    page.reload()
    page.get_by_role("link", name="Continue reading Long").focus()
    page.keyboard.press("Enter")
    listening(page)
    to_page(page, 19)
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_have_count(0)
    page.evaluate("id => { location.hash = `#/read/${id}`; }", long)
    listening(page)
    expect(page.locator(".where")).to_have_text("Page 1 of 20")
    page.evaluate("id => { location.hash = `#/comic/${id}`; }", long)
    page.get_by_role("button", name="Keep my place").click()
    wait_until(lambda: row(server, "Long")["page"] == 18 and not row(server, "Long")["finished"])


def test_leaving_the_app_does_not_finish(page, server, long):
    page.goto(f"{server.url}/#/read/{long}")
    listening(page)
    to_page(page, 20)
    page.evaluate("dispatchEvent(new Event('pagehide'))")
    wait_until(lambda: row(server, "Long")["page"] == 19)
    page.goto("about:blank")
    time.sleep(.5)
    assert not row(server, "Long")["finished"]


def test_download(page, server):
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    with page.expect_download() as got:
        page.get_by_role("button", name="Download", exact=True).click()
        page.get_by_role("link", name="The file as it is").click()
    assert got.value.suggested_filename == "West 1.cbz"
    assert open(got.value.path(), "rb").read() == next(server.library.rglob("West 1.cbz")).read_bytes()
    server.store.save_user(name="Kid", password="a longer one", tag_access="all")
    page.goto(f"{server.url}/#/settings/users")
    page.get_by_role("link", name="Kid", exact=True).click()
    page.get_by_label("May download comics they see, as files").check()
    button(page, "Save").click()
    wait_until(lambda: server.store.user_named("Kid")["download"] == 1)


def test_no_download_without_the_right(page, server):
    server.store.save_user(name="Kid", password="a longer one", tag_access="all")
    page.goto(f"{server.url}/#/settings/account")
    button(page, "Sign out").click()
    sign_in(page, "a longer one", "Kid")
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Download", exact=True)).to_have_count(0)


def test_signing_out_another_device_removes_its_kept_comics(page, browser, server):
    keep(page, server)
    lost = page.context
    other = browser.new_context(viewport={"width": 1440, "height": 860}, user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) Version/19.1 Safari/604.1")
    phone = other.new_page()
    phone.goto(f"{server.url}/#/settings/account")
    sign_in(phone)
    expect(phone.get_by_text("This device", exact=True)).to_be_visible()
    expect(phone.locator(".devices li")).to_have_count(2)
    expect(phone.locator(".devices li").first).to_contain_text("Safari on iPhone")
    phone.locator(".devices").get_by_role("button", name=re.compile("Sign out")).click()
    expect(phone.locator(".devices li")).to_have_count(1)
    other.close()
    page.reload()
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()
    wait_until(lambda: not page.evaluate("caches.has('kept')") and page.evaluate("localStorage.getItem('panelglide-kept')") is None)
    sign_in(page)
    page.goto(f"{server.url}/#/settings/reading")
    expect(page.get_by_text("Nothing is kept yet")).to_be_visible()
    assert lost.pages


@pytest.mark.parametrize("size", [(1440, 860), (390, 844), (844, 390)], ids=str)
def test_the_size_of_covers(page, server, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{server.url}/#/library")
    cover = page.locator(".grid .card .cover").first
    expect(cover).to_be_visible()
    smaller, larger = button(page, "Smaller covers"), button(page, "Larger covers")
    widths = [cover.bounding_box()["width"]]
    for _ in range(2):
        larger.click()
        widths.append(cover.bounding_box()["width"])
    expect(larger).to_be_disabled()
    for _ in range(4):
        smaller.click()
        widths.append(cover.bounding_box()["width"])
    expect(smaller).to_be_disabled()
    assert widths[0] < widths[1] < widths[2] and widths[2] > widths[3] > widths[4] > widths[5] > widths[6] and abs(widths[0] - widths[4]) < 1
    page.goto(f"{server.url}/#/")
    page.reload()
    shelf = page.locator(".row .card .cover").first
    expect(shelf).to_be_visible()
    assert shelf.bounding_box()["width"] < 100
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


LONG = "Long title " * 6 + "end"


def strip(server):
    """A comic with a cover much wider than high, first in the library."""
    folder = server.uploads / "Author" / "A strip"
    folder.mkdir(parents=True)
    out = io.BytesIO()
    Image.new("RGB", (1500, 500), "navy").save(out, "PNG")
    with zipfile.ZipFile(folder / "A strip.cbz", "w") as z:
        z.writestr("0.png", out.getvalue())
    add_comic(server.uploads, LONG)
    add_comic(server.uploads, "Next to it")
    scan(server.store, server.uploads.parent, "uploads")


@pytest.mark.parametrize("size", range(5))
def test_covers_of_any_size_fit_a_phone(page, server, size):
    strip(server)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{server.url}/#/")
    page.evaluate("n => localStorage.setItem('panelglide', JSON.stringify({...JSON.parse(localStorage.panelglide || '{}'), covers: n}))", size)
    page.reload()
    page.get_by_label("Library", exact=True).first.select_option(label="Uploads")
    page.goto(f"{server.url}/#/library")
    covers = page.locator(".grid .card .cover")
    expect(covers).to_have_count(3)
    wait_until(lambda: page.evaluate("[...document.querySelectorAll('.grid .cover img')].every(i => i.complete && i.naturalWidth)"))
    for box in (c.bounding_box() for c in covers.all()):
        assert box["x"] >= 15 and box["x"] + box["width"] <= 375 and box["width"] > 50, box
    # A started comic has its title on the picture
    page.goto(f"{server.url}/#/read/{row(server, LONG)['id']}")
    listening(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    page.goto(f"{server.url}/#/")
    title = page.locator(".cover > .name, .stop > .name").first
    expect(title).to_be_visible()
    name, picture = title.bounding_box(), title.locator("..").bounding_box()
    assert name["y"] >= picture["y"], (name, picture)


def test_a_whole_page_is_between_the_controls_while_they_show(page, server):
    page.goto(f"{server.url}/#/read/{row(server, 'Plain')['id']}")
    page.get_by_role("group", name="View").get_by_text("Full page").click()
    upper, lower, sheet = page.locator(".controls.upper"), page.locator(".controls.lower"), page.locator(".stage")
    def fits():
        u, l, s = upper.bounding_box(), lower.bounding_box(), sheet.bounding_box()
        return u["y"] >= 0 and s["y"] >= u["y"] + u["height"] - 1 and s["y"] + s["height"] <= l["y"] + 1
    wait_until(fits)
    page.keyboard.press("m")
    high = page.viewport_size["height"]
    wait_until(lambda: abs(sheet.bounding_box()["height"] - high) <= 1 or sheet.bounding_box()["width"] >= page.viewport_size["width"] - 1)


def test_a_note_box_closes_when_another_place_is_shown(page, server):
    page.goto(f"{server.url}/#/read/{row(server, 'Plain')['id']}")
    expect(page.get_by_role("button", name="Next", exact=True)).to_be_visible()
    page.keyboard.press("b")
    expect(page.locator(".note-form")).to_be_visible()
    page.get_by_role("button", name="Next", exact=True).click()
    expect(page.locator(".note-form")).to_have_count(0)
    page.get_by_role("button", name="Back", exact=True).click()
    expect(page.get_by_role("button", name="Add note")).to_be_visible()


def test_a_page_zoomed_by_hand_stays_when_the_controls_go(page, server):
    page.goto(f"{server.url}/#/read/{row(server, 'Plain')['id']}")
    page.get_by_role("group", name="View").get_by_text("Full page").click()
    sheet, size = page.locator(".stage"), page.viewport_size
    expect(sheet).to_be_visible()
    page.wait_for_timeout(700)
    before = sheet.bounding_box()
    page.mouse.move(size["width"] / 2, size["height"] / 2)
    page.mouse.wheel(0, -400)
    wait_until(lambda: sheet.bounding_box()["width"] > before["width"] * 1.2)
    page.wait_for_timeout(300)
    zoomed = sheet.bounding_box()
    page.keyboard.press("m")
    page.wait_for_timeout(700)
    after = sheet.bounding_box()
    assert all(abs(after[k] - zoomed[k]) <= 1 for k in zoomed)


def test_a_comic_opened_again_at_once_waits_for_what_is_being_saved(page, server, long):
    server.store.save_place(server.store.user("admin")["id"], long, 5, 0)
    page.goto(f"{server.url}/#/read/{long}")
    listening(page)
    to_page(page, 19)
    page.evaluate("""() => {
      const real = window.fetch, later = (ms) => new Promise((r) => setTimeout(r, ms));
      window.fetch = async (at, how) => {
        const saves = how?.method === "PUT", opens = !saves && /comics\\/[^/?]+$/.test(String(at));
        if (saves) await later(200);
        const answer = await real(at, how);
        if (opens) await later(600);
        return answer;
      };
    }""")
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_have_count(0)
    page.evaluate("id => { location.hash = `#/read/${id}`; }", long)
    listening(page)
    expect(page.locator(".where")).to_have_text("Page 1 of 20")
