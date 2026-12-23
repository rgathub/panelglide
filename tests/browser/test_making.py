"""Making a cover from a panel, in Edit details."""
import io

import pytest
from PIL import Image
from test_editing import SAVE, box, expect, open_form, window
from test_reader import BLUE, GREEN, RED, browser, page, server, sign_in  # noqa: F401 (fixtures)

pytestmark = pytest.mark.browser


def maker(page):
    return page.get_by_role("group", name="Make a cover")


def open_maker(page, server, title="West 1"):
    key = open_form(page, server, title)
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Make a cover").click()
    expect(maker(page).get_by_role("button", name="Panel 1")).to_be_visible()
    expect(maker(page).get_by_label("Colour 1")).to_be_checked()
    expect(maker(page).get_by_role("button", name="Use this cover")).to_be_enabled()      # the page is there
    return key


def drawn(page, x, y):
    """The colour there on the preview, as parts of its size."""
    return tuple(page.evaluate("""([x, y]) => { const c = document.querySelector('.making canvas');
        return [...c.getContext('2d').getImageData(x * c.width, y * c.height, 1, 1).data].slice(0, 3); }""", [x, y]))


def near(a, b, by=12):
    return all(abs(p - q) <= by for p, q in zip(a, b))


def wait_for(page, x, y, colour):
    for _ in range(50):
        if near(drawn(page, x, y), colour):
            return
        page.wait_for_timeout(100)
    assert drawn(page, x, y) == colour


def saved(page, key):
    data = page.request.get(f"{page.url.split('#')[0]}api/comics/{key}/cover?width=800").body()
    return Image.open(io.BytesIO(data)).convert("RGB")


def test_a_panel_becomes_the_cover(page, server):
    key = open_maker(page, server)
    make = maker(page)
    expect(make.get_by_label("Title on the cover")).to_have_value("West 1")
    expect(make.get_by_label("Number on the cover")).to_have_value("1")
    expect(make.get_by_label("Author on the cover")).to_have_value("Zoë Kravić")
    make.get_by_role("button", name="Panel 2").click()
    expect(make.get_by_role("button", name="Panel 2")).to_have_attribute("aria-pressed", "true")
    wait_for(page, .5, .3, GREEN)
    make.get_by_label("Picture only").check()
    make.get_by_role("button", name="Use this cover").click()
    expect(make).to_be_hidden()
    expect(page.get_by_text("A cover you made.")).to_be_visible()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    cover = saved(page, key)
    assert cover.size == (800, 1200) and near(cover.getpixel((400, 600)), GREEN)
    assert server.store.details(key)[1] == {}, "the details were not to change"


def test_the_text_is_what_is_typed_and_changes_no_details(page, server):
    key = open_form(page, server, "West 1")
    box(page, "Title").fill("Wild West")
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Make a cover").click()
    title = maker(page).get_by_label("Title on the cover")
    expect(title).to_have_value("Wild West")        # as it stands in the form
    look = "document.querySelector('.making canvas').toDataURL()"
    page.wait_for_timeout(300)
    before, saves = page.evaluate(look), []
    page.on("request", lambda q: q.method == "PUT" and saves.append(q.url))
    title.press("Enter")        # not a save, and nothing to refuse
    title.fill("Another")
    title.press("Enter")
    page.wait_for_timeout(300)
    expect(page.get_by_role("alert")).to_have_count(0)
    assert not saves
    page.wait_for_function(f"(before) => {look} !== before", arg=before)
    maker(page).get_by_role("button", name="Use this cover").click()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert server.store.details(key)[0]["title"] == "Wild West"


def test_the_picture_moves_and_grows(page, server):
    open_maker(page, server)
    make, canvas = maker(page), page.locator(".making canvas")
    make.get_by_label("Picture only").check()
    size = make.get_by_label("Size of the picture")
    size.fill("2")
    canvas.scroll_into_view_if_needed()
    at = canvas.bounding_box()
    page.mouse.move(at["x"] + 20, at["y"] + 20)
    page.mouse.down()
    page.mouse.move(at["x"] + at["width"] * 3, at["y"] + at["height"] * 3, steps=4)      # to its top left corner
    page.mouse.up()
    wait_for(page, .5, .5, RED)
    canvas.focus()
    for _ in range(80):
        page.keyboard.press("ArrowDown")        # looks further down
    wait_for(page, .5, .5, BLUE)
    expect(page.get_by_role("heading", name="Edit details")).to_be_visible()


def test_another_page_and_the_whole_page(page, server):
    key = open_maker(page, server)
    make = maker(page)
    make.get_by_role("button", name="Panel 1").click()
    other = io.BytesIO()
    Image.new("RGB", (60, 80), (200, 0, 200)).save(other, "PNG")
    page.route("**/pages/1?width=2400*", lambda r: r.fulfill(body=other.getvalue(), content_type="image/png"))
    make.get_by_role("button", name="Another page").click()
    make.get_by_label("Page 2").check()
    version = server.store.comic(key)["fingerprint"]
    expect(make.locator(".panels img")).to_have_attribute("src", f"/api/comics/{key}/pages/1?width=800&v={version}")
    expect(make.get_by_role("button", name="Whole page")).to_have_attribute("aria-pressed", "true")
    wait_for(page, .5, .3, (200, 0, 200))
    make.get_by_label("Title only").check()
    expect(make.get_by_label("Size of the picture")).to_have_count(0)


def test_a_comic_without_panels_offers_the_whole_page(page, server):
    open_form(page, server, "Waiting")
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Make a cover").click()
    make = maker(page)
    expect(make.get_by_role("button", name="Whole page")).to_be_visible()
    expect(make.get_by_role("button", name="Panel 1")).to_have_count(0)
    make.get_by_label("Picture only").check()
    make.get_by_role("button", name="Use this cover").click()
    expect(page.get_by_text("A cover you made.")).to_be_visible()


def test_what_was_not_used_is_not_lost_silently(page, server):
    key = open_maker(page, server)
    maker(page).get_by_label("Framed").check()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("Use this cover")
    page.keyboard.press("Escape")
    page.get_by_role("alertdialog").get_by_role("button", name="Keep editing").click()
    maker(page).get_by_role("button", name="Not now").click()
    expect(page.get_by_role("alert")).to_have_count(0)
    page.get_by_role("button", name="Make a cover").click()
    expect(maker(page).get_by_label("Framed")).to_be_checked()      # still there
    maker(page).get_by_role("button", name="Not now").click()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert not server.store.comic(key)["own_cover"]


def test_a_made_cover_that_was_not_touched_is_asked_about_too(page, server):
    key = open_maker(page, server)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("Use this cover")
    maker(page).get_by_role("button", name="Use this cover").click()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    assert server.store.comic(key)["own_cover"]


def test_the_found_cover_comes_back(page, server):
    key = open_maker(page, server)
    maker(page).get_by_role("button", name="Use this cover").click()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert server.store.comic(key)["own_cover"]
    page.get_by_role("link", name="Edit details").click()
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Use the found cover").click()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert not server.store.comic(key)["own_cover"]


@pytest.mark.parametrize("width, height", [(375, 667), (844, 390), (1440, 860)])
def test_nothing_sticks_out(page, server, width, height):
    page.set_viewport_size({"width": width, "height": height})
    open_maker(page, server)
    assert page.evaluate("(() => { const p = document.querySelector('.edit-window .pane'); return p.scrollWidth <= p.clientWidth; })()")
    small = page.evaluate("[...document.querySelectorAll('.making :is(button:not(.panels *), input[type=text], .styles label, .colours label)')].filter(e => e.checkVisibility() && e.getBoundingClientRect().height < 40).length")
    assert small == 0


LOOK = "document.querySelector('.making canvas').toDataURL()"


def test_letters_outside_plain_latin_are_in_the_same_font(page, server):
    open_maker(page, server)       # the author is Zoë Kravić
    page.wait_for_timeout(1500)
    assert page.evaluate("[...document.fonts].some(f => f.weight === '600' && f.status === 'loaded' && f.unicodeRange.includes('U+100'))")
    before = page.evaluate(LOOK)
    maker(page).get_by_label("Colour 2").check()
    maker(page).get_by_label("Colour 1").check()       # draws again, with all fonts there
    page.wait_for_timeout(200)
    assert page.evaluate(LOOK) == before



def test_a_title_in_arabic_starts_at_the_right(page, server):
    open_maker(page, server)
    make = maker(page)
    make.get_by_label("Framed").check()
    make.get_by_label("Number on the cover").fill("")

    def ink(top, bottom):
        """Where text is drawn between these heights: left and right, as parts of the width."""
        return page.evaluate("""([top, bottom]) => { const c = document.querySelector('.making canvas'), x = c.getContext('2d');
            const w = c.width, y = Math.round(top * c.height), h = Math.round((bottom - top) * c.height), d = x.getImageData(0, y, w, h).data;
            let least = w, most = 0;
            for (let i = 0; i < d.length; i += 4) if (Math.abs(d[i] - d[0]) + Math.abs(d[i+1] - d[1]) + Math.abs(d[i+2] - d[2]) > 200) { const at = i / 4 % w; least = Math.min(least, at); most = Math.max(most, at); }
            return [least / w, most / w]; }""", [top, bottom])

    title, author = make.get_by_label("Title on the cover"), make.get_by_label("Author on the cover")
    title.fill("Ab")
    author.fill("Cd")
    page.wait_for_timeout(300)
    assert ink(.03, .22)[1] < .5 and ink(.92, .97)[1] < .5
    title.fill("سندباد")
    page.wait_for_timeout(300)
    assert ink(.03, .22)[0] > .3 and ink(.03, .22)[1] > .85
    assert ink(.92, .97)[0] > .5        # the author goes along
    # A line of Latin letters in such a title keeps its sign at the end, which is the left
    said = page.evaluate("""() => { const p = CanvasRenderingContext2D.prototype, old = p.fillText; window.said = [];
        p.fillText = function (...a) { window.said.push([a[0], this.direction]); return old.apply(this, a); }; return true; }""")
    title.fill("سندباد Tintinnabulationists!")
    page.wait_for_timeout(300)
    lines = [d for t, d in page.evaluate("window.said") if t != "Cd"]
    assert said and len(lines) > 1 and set(lines) == {"rtl"}


@pytest.mark.parametrize("name", ["Use this cover", "Not now"])
def test_the_keyboard_stays_in_the_window(page, server, name):
    open_maker(page, server)
    maker(page).get_by_role("button", name=name).press("Enter")
    expect(maker(page)).to_be_hidden()
    expect(page.get_by_role("button", name="Make a cover")).to_be_focused()


def test_details_corrected_later_are_on_the_cover_too(page, server):
    open_maker(page, server)
    make = maker(page)
    make.get_by_label("Author on the cover").fill("Me")
    make.get_by_role("button", name="Not now").click()
    page.get_by_role("tab", name="Details").click()
    box(page, "Title").fill("Fixed")
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Make a cover").click()
    expect(make.get_by_label("Title on the cover")).to_have_value("Fixed")
    expect(make.get_by_label("Author on the cover")).to_have_value("Me")        # typed here


def test_the_smallest_size_is_that_of_the_style(page, server):
    open_maker(page, server)
    make = maker(page)
    make.get_by_label("Size of the picture").press("Home")
    make.get_by_label("Picture only").check()
    page.wait_for_timeout(300)
    left, middle = drawn(page, .004, .5), drawn(page, .5, .3)
    assert near(left, (255, 255, 255)), "the page is white at its edge, and fills the width"
    assert middle


def test_try_again_after_a_failure(page, server):
    key = open_form(page, server, "West 1")
    page.get_by_role("tab", name="Cover").click()
    page.route(f"**/api/comics/{key}", lambda r: r.abort())
    page.route("**/pages/0?width=2400*", lambda r: r.abort())
    page.get_by_role("button", name="Make a cover").click()
    make = maker(page)
    expect(make.get_by_role("alert")).to_be_visible()
    page.unroute(f"**/api/comics/{key}")
    make.get_by_role("button", name="Try again").click()
    expect(make.get_by_role("alert")).to_contain_text("cannot be shown")
    page.unroute("**/pages/0?width=2400*")
    make.get_by_role("button", name="Try again").click()
    expect(make.get_by_role("alert")).to_have_count(0)
    expect(make.get_by_role("button", name="Use this cover")).to_be_enabled()
    page.problems.clear()       # the browser logs the lost requests


def test_a_second_finger_does_not_move_the_picture(page, server):
    open_maker(page, server)
    maker(page).get_by_label("Size of the picture").fill("3")
    page.wait_for_timeout(200)
    fire = """([kind, id, x]) => document.querySelector('.making canvas').dispatchEvent(
        new PointerEvent(kind, { pointerId: id, clientX: x, clientY: 300, bubbles: true }))"""
    page.evaluate("document.querySelector('.making canvas').setPointerCapture = () => {}")
    page.evaluate(fire, ["pointerdown", 11, 300])
    before = page.evaluate(LOOK)
    page.evaluate(fire, ["pointerdown", 12, 400])
    page.evaluate(fire, ["pointermove", 12, 340])
    page.wait_for_timeout(200)
    assert page.evaluate(LOOK) == before
    page.evaluate(fire, ["pointermove", 11, 340])
    page.wait_for_function(f"(before) => {LOOK} !== before", arg=before)


def test_the_chosen_colour_shows_the_keyboard(page, server):
    open_maker(page, server)
    outline = "getComputedStyle(document.querySelector('.colours label:has(:checked)')).outlineStyle + getComputedStyle(document.querySelector('.colours label:has(:checked)')).outlineColor"
    before = page.evaluate(outline)
    maker(page).get_by_label("Author on the cover").focus()
    page.keyboard.press("Tab")
    expect(maker(page).get_by_label("Colour 1")).to_be_focused()
    assert page.evaluate(outline) != before


@pytest.mark.parametrize("stuck", ["HTMLCanvasElement.prototype.toBlob = () => {}", "document.fonts.load = () => new Promise(() => {})"])
def test_a_browser_that_is_busy_does_not_hold_the_cover(page, server, stuck):
    """It encodes with toBlob only when it has nothing else to do, and a font can fail to come."""
    key = open_maker(page, server)
    page.evaluate(f"() => {{ {stuck}; }}")
    maker(page).get_by_role("button", name="Use this cover").click()
    expect(page.get_by_text("A cover you made.")).to_be_visible()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert saved(page, key).size == (800, 1200)
