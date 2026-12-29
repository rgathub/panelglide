"""Pages below each other: comic strips, and any other comic."""
import io
import zipfile

import pytest
from PIL import Image, ImageDraw
from screen import button, expect, keep, listening, read, row, sign_in, soon, wait_until, where

from panelglide import worker
from panelglide.detect import Detection
from panelglide.order import Box
from panelglide.scan import scan

pytestmark = pytest.mark.browser


def add(server, title, sizes, columns=3):
    """A comic with pages of these sizes, each with panels beside each other."""
    folder = server.uploads / "Author" / title
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / f"{title}.cbz", "w") as z:
        for i, (w, h) in enumerate(sizes):
            im = Image.new("RGB", (w, h), "white")
            draw = ImageDraw.Draw(im)
            for c in range(columns):
                draw.rectangle((c * w // columns + 8, 8, (c + 1) * w // columns - 8, h - 8), fill=(40 + 60 * c, (i * 37) % 256, 120))
            out = io.BytesIO()
            im.save(out, "PNG")
            z.writestr(f"{i:03}.png", out.getvalue())
    scan(server.store, server.uploads.parent, "uploads")
    with server.store.db() as db:
        db.execute("UPDATE comics SET state='queued' WHERE title=?", (title,))
        db.execute("UPDATE comics SET state='failed' WHERE title='Waiting'")

    class Columns:
        name = "pair-1"
        device = "cpu"

        def detect(self, rgb):
            return Detection([Box(c / columns, 0, 1 / columns, 1) for c in range(columns)], .9, "panels")
    while comic := server.store.claim():
        worker.process(server.store, server.uploads.parent, comic, Columns())
    return row(server, title)["id"]


@pytest.fixture
def strips(server):
    return add(server, "Strips", [(900, 280)] * 60)


def at(page, number):
    """How far from the top of the screen this page is."""
    return page.locator(f"[data-page='{number - 1}']").bounding_box()["y"]


def wheel(page, pixels, times=1):
    page.mouse.move(700, 400)
    for _ in range(times):
        before = page.locator(".roll").evaluate("r => r.scrollTop")
        page.mouse.wheel(0, pixels)
        wait_until(lambda: page.locator(".roll").evaluate("r => r.scrollTop") != before)
        page.wait_for_timeout(60)


def controls(page):
    if "hushed" in page.locator(".reader").get_attribute("class"):
        page.keyboard.press("m")
    expect(page.locator(".controls.lower")).to_be_visible()


def test_strips_open_in_scroll_and_at_the_same_strip_again(page, server, strips):
    read(page, server, "Strips")
    expect(page.locator(".sheet-of img").nth(2)).to_be_visible()
    wheel(page, 316, 5)
    expect(page.locator(".where")).to_have_text("Page 6 of 60")
    wait_until(lambda: row(server, "Strips")["page"] == 5)
    assert soon(lambda: page.locator(".sheet-of").count() < 20)
    page.wait_for_timeout(1000)     # less than a second is not counted as reading
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_have_count(0)
    read(page, server, "Strips")
    expect(page.locator(".where")).to_have_text("Page 6 of 60")
    assert soon(lambda: abs(at(page, 6) - 72) < 2)
    page.wait_for_timeout(800)
    assert soon(lambda: row(server, "Strips")["page"] == 5)
    # Pages passed count as read
    page.keyboard.press("Escape")

    def counted():
        with server.store.db() as db:
            return db.execute("SELECT sum(pages) FROM reading").fetchone()[0]
    wait_until(lambda: counted() == 5)


def test_other_comics_open_as_before(page, server, strips):
    read(page, server, "West 1")
    expect(page.locator(".roll")).to_have_count(0)
    expect(page.locator(".stage")).to_be_visible()
    controls(page)
    button(page, "Scroll").click()
    expect(page.locator(".roll")).to_be_visible()
    assert views(page) == ["Panels", "Full page", "Two pages", "Scroll"]


def views(page):
    controls(page)
    return page.get_by_role("group", name="View").get_by_role("button").all_text_contents()


def test_strips_have_only_the_views_that_differ(page, server, strips):
    read(page, server, "Strips")
    assert views(page) == ["Panels", "Scroll"]
    button(page, "Panels").click()
    expect(page.locator(".stage")).to_be_visible()
    # Without panels, one strip at a time is still there
    data = server.store.read_panels(strips)
    for i in range(len(data["pages"])):
        server.store.correct(strips, i, {"mode": "full", "panels": []})
    page.reload()
    listening(page)
    assert views(page) == ["Full page", "Scroll"]
    button(page, "Full page").click()
    expect(page.locator(".stage")).to_be_visible()
    expect(button(page, "Full page")).to_have_attribute("aria-pressed", "true")


def test_the_setting_for_strips(page, server, strips):
    page.goto(f"{server.url}/#/settings/reading")
    pages = page.locator("section", has=page.get_by_role("heading", name="Pages", exact=True))
    for name, about in (("Comics", "Two pages are side by side"), ("Strips", "mostly wide, low pages, as in a newspaper")):       # each says what it is for
        one = pages.locator(".opening").filter(has=page.get_by_text(name, exact=True))
        expect(one).to_contain_text(about)
        expect(one.get_by_role("group")).to_have_count(1)
    group = page.get_by_role("group", name="Open strips in")
    expect(group.get_by_role("button", name="Scroll")).to_have_attribute("aria-pressed", "true")
    assert soon(lambda: group.get_by_role("button").all_text_contents() == ["Panels", "Scroll"])
    group.get_by_role("button", name="Panels").click()
    expect(page.get_by_role("group", name="Open comics in").get_by_role("button", name="Panels")).to_have_attribute("aria-pressed", "true")
    read(page, server, "Strips")
    expect(page.locator(".stage")).to_be_visible()


def test_keys_buttons_and_the_slider(page, server, strips):
    read(page, server, "Strips")
    page.keyboard.press("ArrowRight")
    assert soon(lambda: where(page) == "Page 2 of 60" and abs(at(page, 2) - 72) < 2)
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".where")).to_have_text("Page 1 of 60")
    page.keyboard.press("ArrowDown")
    wait_until(lambda: page.locator(".roll").evaluate("r => r.scrollTop") == 86)
    page.keyboard.press("PageDown")
    wait_until(lambda: where(page) == "Page 4 of 60")
    controls(page)
    button(page, "Next").click()
    expect(page.locator(".where")).to_have_text("Page 5 of 60")
    wait_until(lambda: row(server, "Strips")["page"] == 4)
    page.get_by_label("Page", exact=True).fill("40")
    assert soon(lambda: where(page) == "Page 41 of 60" and abs(at(page, 41) - 72) < 2)
    expect(page.get_by_alt_text("Page 41", exact=True)).to_be_visible()


def test_the_end(page, server, strips):
    read(page, server, "Strips")
    page.get_by_label("Page", exact=True).fill("59")
    assert soon(lambda: where(page) == "Page 60 of 60" and abs(at(page, 60) - 72) < 2)
    expect(page.get_by_role("dialog", name="Finished")).to_have_count(0)
    page.wait_for_timeout(700)
    assert not row(server, "Strips")["finished"]
    wheel(page, 400)
    expect(page.get_by_role("dialog", name="Finished")).to_be_visible()
    wait_until(lambda: row(server, "Strips")["finished"])
    page.get_by_role("dialog").get_by_role("button", name="Back").click()
    expect(page.get_by_role("dialog", name="Finished")).to_have_count(0)
    assert soon(lambda: where(page) == "Page 60 of 60" and abs(at(page, 60) - 72) < 2)
    page.wait_for_timeout(700)
    assert soon(lambda: row(server, "Strips")["finished"])


def test_double_click_to_a_panel_and_back(page, server, strips):
    read(page, server, "Strips")
    wheel(page, 316, 3)
    r = page.locator("[data-page='4']").bounding_box()
    page.mouse.dblclick(r["x"] + r["width"] * .5, r["y"] + r["height"] / 2)
    expect(page.locator(".stage")).to_be_visible()
    expect(page.locator(".where")).to_have_text("Page 5 of 60, panel 2 of 3")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Page 5 of 60, panel 3 of 3")
    page.keyboard.press("ArrowRight")
    page.mouse.dblclick(720, 430)
    expect(page.locator(".roll")).to_be_visible()
    assert soon(lambda: where(page) == "Page 6 of 60" and abs(at(page, 6) - 72) < 2)


def test_one_click_shows_the_controls(page, server, strips):
    read(page, server, "Strips")
    page.keyboard.press("m")
    expect(page.locator(".reader.hushed")).to_have_count(1)
    page.mouse.click(1000, 430)
    expect(page.locator(".reader.hushed")).to_have_count(0)
    page.wait_for_timeout(400)
    page.mouse.click(1000, 430)
    expect(page.locator(".reader.hushed")).to_have_count(1)
    expect(page.locator(".where")).to_have_text("Page 1 of 60")


def test_quick_clicks_go_on_turning_panels(page, server):
    """Only a comic that came from Scroll takes a double click, and only in the middle."""
    read(page, server, "West 1")
    page.mouse.dblclick(1300, 430)
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 3 of 4")


def test_bookmark_and_fix_panels(page, server, strips):
    read(page, server, "Strips")
    wheel(page, 316, 3)
    page.keyboard.press("b")
    wait_until(lambda: [m["page"] for m in server.store.bookmarks("admin")] == [3])
    page.keyboard.press("Escape")
    page.keyboard.press("m") if "hushed" in page.locator(".reader").get_attribute("class") else None
    page.get_by_role("button", name="Fix panels").click()
    expect(page.get_by_role("button", name="Save")).to_be_visible()
    expect(page.get_by_text("page 4", exact=False).first).to_be_visible()


def test_the_place_stays_when_the_window_changes(page, server, strips):
    read(page, server, "Strips")
    page.get_by_label("Page", exact=True).fill("30")
    page.set_viewport_size({"width": 844, "height": 390})
    wait_until(lambda: abs(at(page, 31) - 72) < 2)
    expect(page.locator(".where")).to_have_text("Page 31 of 60")


def test_an_upright_phone_opens_strips_in_panels(page, server, strips):
    page.set_viewport_size({"width": 390, "height": 780})
    read(page, server, "Strips")
    expect(page.locator(".stage")).to_be_visible()
    controls(page)
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= 390)
    button(page, "Scroll").click()
    expect(page.locator(".roll")).to_be_visible()
    assert soon(lambda: page.locator("[data-page='0']").bounding_box()["width"] == 390)
    expect(page.get_by_alt_text("Page 5", exact=True)).to_be_visible()


def test_a_double_tap_on_a_phone(browser, server, strips):
    context = browser.new_context(viewport={"width": 844, "height": 390}, has_touch=True, is_mobile=True, reduced_motion="reduce")
    page = context.new_page()
    page.goto(server.url)
    sign_in(page)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    read(page, server, "Strips")
    page.touchscreen.tap(700, 250)
    page.touchscreen.tap(700, 250)
    expect(page.locator(".stage")).to_be_visible()
    expect(page.locator(".where")).to_have_text("Page 1 of 60, panel 3 of 3")
    page.touchscreen.tap(422, 200)
    page.touchscreen.tap(422, 200)
    expect(page.locator(".roll")).to_be_visible()
    page.wait_for_timeout(500)
    expect(page.locator(".reader.hushed")).to_have_count(1)
    context.close()


def test_space_presses_a_focused_button(page, server, strips):
    read(page, server, "Strips")
    page.keyboard.press("m")
    expect(page.locator(".reader.hushed")).to_have_count(1)
    page.get_by_role("button", name="Show controls").focus()
    page.keyboard.press("Space")
    expect(page.locator(".reader.hushed")).to_have_count(0)
    assert soon(lambda: page.locator(".roll").evaluate("r => r.scrollTop") == 0)


def test_a_tap_at_the_side_ends_the_wait_for_a_second(page, server, strips):
    read(page, server, "Strips")
    r = page.locator("[data-page='0']").bounding_box()
    page.mouse.dblclick(r["x"] + 40, r["y"] + 100)
    expect(page.locator(".stage")).to_be_visible()
    page.mouse.click(720, 430)
    page.mouse.click(1300, 430)
    page.mouse.click(720, 430)
    page.wait_for_timeout(500)
    expect(page.locator(".stage")).to_be_visible()
    assert soon(lambda: page.locator(".unseen[role=status]").text_content() == "Page 1 of 60, panel 2 of 3")
    expect(page.locator(".reader.hushed")).to_have_count(0)      # the last click alone


def test_back_from_the_end_of_a_long_page(page, server):
    add(server, "Long pages", [(600, 3000)] * 2)
    read(page, server, "Long pages")
    controls(page)
    button(page, "Scroll").click()
    page.keyboard.press("ArrowRight")
    for _ in range(9):
        page.keyboard.press("PageDown")
        page.wait_for_timeout(50)
    expect(page.get_by_role("dialog", name="Finished")).to_be_visible()
    page.get_by_role("dialog").get_by_role("button", name="Back").click()
    expect(page.get_by_role("dialog", name="Finished")).to_have_count(0)
    r = page.locator("[data-page='1']").bounding_box()
    assert abs(r["y"] + r["height"] - 860) < 2


def test_long_pages(page, server):
    """As in a webtoon: no gap between them, and the place is a panel of the page."""
    comic = add(server, "Long pages", [(600, 3000)] * 4)
    server.store.correct(comic, 1, {"mode": "panels", "panels": [{"x": 0, "y": y / 5, "w": 1, "h": .2} for y in range(5)]})
    read(page, server, "Long pages")
    controls(page)
    button(page, "Scroll").click()
    page.keyboard.press("ArrowRight")
    assert soon(lambda: abs(at(page, 2) - at(page, 1) - 5000) < 1)
    wheel(page, 2100)
    wait_until(lambda: (row(server, "Long pages")["page"], row(server, "Long pages")["panel"]) == (1, 2))
    page.reload()
    listening(page)
    controls(page)
    button(page, "Scroll").click()
    wait_until(lambda: abs(at(page, 2) - (72 - 2000)) < 2)


def test_pages_of_unknown_size_keep_the_place(page, server):
    read(page, server, "Waiting")
    controls(page)
    button(page, "Scroll").click()
    page.keyboard.press("ArrowRight")
    wait_until(lambda: abs(page.locator("[data-page='1']").bounding_box()["height"] - 1000 * 1200 / 900) < 2)
    assert soon(lambda: abs(at(page, 2) - 72) < 2 and where(page) == "Page 2 of 3")


def test_right_to_left_keys(page, server):
    read(page, server, "East 1")
    controls(page)
    button(page, "Scroll").click()
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".where")).to_have_text("Page 2 of 3")


def test_without_a_connection(page, server, strips):
    comic = keep(page, server, "Strips")
    page.context.set_offline(True)
    page.goto("about:blank")
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.locator(".roll")).to_be_visible(timeout=15_000)
    expect(page.get_by_alt_text("Page 2", exact=True)).to_be_visible(timeout=15_000)
    wait_until(lambda: page.get_by_alt_text("Page 2", exact=True).evaluate("i => i.naturalWidth") == 900, 15)
    page.context.set_offline(False)
    page.problems.clear()


def test_a_page_that_did_not_load(page, server, strips):
    page.route("**/pages/1?*", lambda r: r.abort())
    read(page, server, "Strips")
    lost = page.get_by_role("alert").filter(has_text="Page 2 did not load")
    expect(lost).to_be_visible()
    page.unroute("**/pages/1?*")
    lost.get_by_role("button", name="Try again").click()
    expect(page.get_by_alt_text("Page 2", exact=True)).to_be_visible()
    page.problems.clear()
