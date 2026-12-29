"""Looks, one's own look, settings that go with the account, and the view of a series."""
import re

import pytest
from screen import expect, read, row, sign_in, soon, wait_until

pytestmark = pytest.mark.browser
BACK = "getComputedStyle(document.body).getPropertyValue('--bg').trim()"
READING = "/#/settings/reading"


@pytest.fixture
def other(browser, server):
    """A second device of the same person."""
    context = browser.new_context(viewport={"width": 1000, "height": 800})
    tab = context.new_page()
    tab.goto(server.url)
    yield tab
    context.close()


def saved(server, **want):
    wait_until(lambda: (mine := server.store.own_settings("admin")) and all(mine.get(k) == v for k, v in want.items()))


def arrives(tab, server):
    sign_in(tab)
    expect(tab.get_by_role("heading", name="Recently added")).to_be_visible()


def color(tab, name, value):
    tab.get_by_label(name, exact=True).evaluate("(e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); }", value)


def test_a_look_is_the_same_on_another_device(page, server, other):
    page.goto(server.url + READING)
    before = page.evaluate(BACK)
    page.get_by_role("group", name="Look").get_by_role("button", name="Daylight").click()
    assert soon(lambda: page.evaluate(BACK) != before and page.evaluate("document.documentElement.style.colorScheme") == "light")
    saved(server, shelves="daylight")
    arrives(other, server)
    assert soon(lambda: other.evaluate(BACK) == page.evaluate(BACK))
    page.reload()
    expect(page.get_by_role("button", name="Daylight")).to_have_attribute("aria-pressed", "true")


def test_a_device_with_settings_of_its_own(page, server, other):
    page.goto(server.url + READING)
    page.get_by_role("button", name="Midnight").click()
    saved(server, shelves="midnight")
    arrives(other, server)
    other.goto(server.url + READING)
    apart = other.get_by_label("Use other settings on this device")
    apart.check()
    other.get_by_role("button", name="Newsprint").click()
    other.wait_for_timeout(600)
    assert server.store.own_settings("admin")["shelves"] == "midnight"
    other.reload()
    expect(other.get_by_role("button", name="Newsprint")).to_have_attribute("aria-pressed", "true")
    apart.uncheck()
    expect(other.get_by_role("button", name="Midnight")).to_have_attribute("aria-pressed", "true")


def test_a_change_without_a_connection_is_sent_later(page, server):
    page.goto(server.url + READING)
    page.route("**/api/me/settings", lambda r: r.abort())
    page.get_by_role("button", name="Midnight").click()
    page.wait_for_timeout(500)
    assert server.store.own_settings("admin") is None
    page.unroute("**/api/me/settings")
    page.reload()
    saved(server, shelves="midnight")
    expect(page.get_by_role("button", name="Midnight")).to_have_attribute("aria-pressed", "true")
    page.problems.clear()


def test_the_look_follows_the_device(page, server):
    page.emulate_media(color_scheme="light")
    page.goto(server.url + READING)
    page.get_by_label("Follow the light and dark mode of this device").check()
    page.get_by_label("While this device is light").select_option("newsprint")
    page.get_by_label("While this device is dark").select_option("midnight")
    light = page.evaluate(BACK)
    page.emulate_media(color_scheme="dark")
    wait_until(lambda: page.evaluate(BACK) != light)
    page.emulate_media(color_scheme="light")
    wait_until(lambda: page.evaluate(BACK) == light)


def test_make_change_copy_and_delete_a_look(page, server, other):
    page.goto(server.url + READING)
    slate = page.evaluate(BACK)
    page.get_by_role("button", name="Make your own").click()
    form = page.get_by_role("form", name="New look")
    expect(form.get_by_label("Name")).to_be_focused()
    form.get_by_label("Name").fill("Plum")
    color(form, "Background", "#301030")
    wait_until(lambda: page.evaluate(BACK) == "#301030")
    color(form, "Text", "#403040")
    expect(form.get_by_text("Text is hard to read with these colors.")).to_be_visible()
    expect(form.get_by_role("button", name="Save look")).to_be_disabled()
    form.get_by_role("button", name="Use the nearest that can be read").click()
    form.get_by_role("button", name="Save look").click()
    expect(page.get_by_role("button", name="Plum", exact=True)).to_have_attribute("aria-pressed", "true")
    saved(server, shelves=server.store.looks("admin")[0]["id"])
    arrives(other, server)
    assert soon(lambda: other.evaluate(BACK) == page.evaluate(BACK) == "#301030")
    page.get_by_role("button", name="Change Plum").click()
    color(page, "Background", "#102030")
    wait_until(lambda: page.evaluate(BACK) == "#102030")
    page.get_by_role("button", name="Cancel").click()
    wait_until(lambda: page.evaluate(BACK) == "#301030")
    page.evaluate("Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })")
    page.get_by_role("button", name="Copy Plum as text").click()
    line = page.locator(".look-said").text_content()
    assert re.fullmatch(r"PanelGlide look: Plum( #[0-9a-f]{6}){4}", line)
    page.get_by_role("button", name="Delete Plum").click()
    page.get_by_role("button", name="Delete the look").click()
    expect(page.get_by_role("button", name="Slate")).to_have_attribute("aria-pressed", "true")
    assert soon(lambda: page.evaluate(BACK) == slate and server.store.looks("admin") == [])
    page.get_by_role("button", name="Add from text").click()
    page.get_by_label("Look as text").fill("something else")
    page.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("This is not a look")
    page.get_by_label("Look as text").fill(line)
    page.get_by_role("button", name="Add", exact=True).click()
    page.get_by_role("button", name="Save look").click()
    expect(page.get_by_role("button", name="Plum", exact=True)).to_have_attribute("aria-pressed", "true")


@pytest.mark.parametrize("look", ["Wood", "Daylight"])
def test_a_look_made_from_another(page, server, look):
    page.goto(server.url + READING)
    page.get_by_role("group", name="Look").get_by_role("button", name=look).click()
    page.get_by_role("button", name="Make your own").click()
    form = page.get_by_role("form", name="New look")
    form.get_by_label("Name").fill("Night")
    for name, value in (("Background", "#101820"), ("Text", "#f0f0f0"), ("Buttons and links", "#ffd080")):
        color(form, name, value)
    expect(form.get_by_text("hard to read")).to_have_count(0)
    form.get_by_role("button", name="Save look").click()
    expect(page.get_by_role("button", name="Night", exact=True)).to_have_attribute("aria-pressed", "true")


def test_two_open_devices_do_not_undo_each_other(page, server, other):
    arrives(other, server)
    other.goto(server.url + READING)
    views = other.get_by_role("group", name="Open comics in")
    expect(views).to_be_visible()
    other.wait_for_load_state("networkidle")
    page.goto(server.url + READING)
    page.get_by_role("button", name="Midnight").click()
    saved(server, shelves="midnight")
    views.get_by_role("button", name="Full pages").click()
    saved(server, shelves="midnight", view="full")


def test_the_way_back_from_colors_that_are_hard_to_read_can_be_read(page, server):
    page.goto(server.url + READING)
    page.get_by_role("button", name="Make your own").click()
    form = page.get_by_role("form", name="New look")
    color(form, "Text", "#2a2f38")      # nearly the background
    offer = form.get_by_role("button", name="Use the nearest that can be read")
    expect(offer).to_be_visible()
    for part in (offer, form.get_by_text("Text is hard to read")):
        assert part.evaluate("""(e) => {
            const light = (c) => { const [r, g, b] = c.match(/[\\d.]+/g).map((n) => (n /= 255) <= .04045 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
            const back = (n) => { const c = getComputedStyle(n).backgroundColor; return c === 'rgba(0, 0, 0, 0)' ? back(n.parentElement) : c; };
            const [a, b] = [light(getComputedStyle(e).color), light(back(e))].sort((x, y) => y - x);
            return (a + .05) / (b + .05); }""") >= 4.5


def test_an_answer_that_comes_while_making_a_look_leaves_it_on(page, server):
    held = []
    page.route("**/api/me", lambda r: held.append(r) if page.locator(".look-making").count() == 0 and page.url.endswith("reading") else r.continue_())
    page.evaluate("location.hash = '#/settings/reading'")
    page.get_by_role("button", name="Make your own").click()
    color(page, "Background", "#301030")
    wait_until(lambda: page.evaluate(BACK) == "#301030")
    assert held
    with page.expect_response("**/api/me"):
        held.pop().continue_()
    page.wait_for_timeout(200)
    assert page.evaluate(BACK) == "#301030"


def test_leaving_while_making_a_look_brings_the_old_one_back(page, server):
    page.goto(server.url + READING)
    slate = page.evaluate(BACK)
    page.get_by_role("button", name="Make your own").click()
    color(page, "Background", "#301030")
    wait_until(lambda: page.evaluate(BACK) == "#301030")
    page.goto(server.url + "/#/library")
    expect(page.get_by_role("link", name="West 1")).to_be_visible()
    wait_until(lambda: page.evaluate(BACK) == slate)


@pytest.mark.parametrize("width", [375, 1440])
def test_the_looks_fit(page, server, width):
    page.set_viewport_size({"width": width, "height": 812})
    page.goto(server.url + READING)
    page.get_by_role("button", name="Make your own").click()
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)


def always(page):
    more = page.get_by_role("button", name="More", exact=True)
    if more.get_attribute("aria-expanded") != "true":
        more.click()
    return page.get_by_role("checkbox", name=re.compile("Always this view"))


def test_a_view_for_a_series(page, server):
    read(page, server, "West 1")
    page.get_by_role("group", name="View").get_by_role("button", name="Full page").click()
    expect(always(page)).not_to_be_checked()
    always(page).check()
    west = row(server, "West 1")["id"]
    wait_until(lambda: page.evaluate("id => fetch('/api/comics/' + id).then(r => r.json()).then(c => c.opens)", west) == "full")
    read(page, server, "West 2")
    expect(page.get_by_role("group", name="View").get_by_role("button", name="Full page")).to_have_attribute("aria-pressed", "true")
    expect(always(page)).to_be_checked()
    read(page, server, "East 1")
    expect(page.get_by_role("group", name="View").get_by_role("button", name="Panels")).to_have_attribute("aria-pressed", "true")
    page.goto(server.url + "/#/series/west")
    page.get_by_role("button", name="More for West").click()
    page.get_by_role("button", name="Always opens in Full pages. Open as usual again").click()
    read(page, server, "West 2")
    expect(page.get_by_role("group", name="View").get_by_role("button", name="Panels")).to_have_attribute("aria-pressed", "true")


def test_the_view_that_is_shown_is_the_one_kept(page, server):
    with server.store.db() as db:
        db.execute("UPDATE comics SET state='queued' WHERE title='Waiting'")
    read(page, server, "Waiting")
    expect(page.get_by_role("group", name="View").get_by_role("button", name="Full page")).to_have_attribute("aria-pressed", "true")
    always(page).check()
    waiting = row(server, "Waiting")["id"]
    wait_until(lambda: page.evaluate("id => fetch('/api/comics/' + id).then(r => r.json()).then(c => c.opens)", waiting) == "full")


def test_a_view_that_was_not_saved_says_so(page, server):
    read(page, server, "Plain")
    page.route("**/view", lambda r: r.abort())
    always(page).click()
    expect(page.get_by_role("alert")).to_contain_text("The view was not saved")
    expect(always(page)).not_to_be_checked()
    page.problems.clear()
