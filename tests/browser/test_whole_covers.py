"""Covers of any shape are shown whole, and stand on the shelf."""
import io

import pytest
from PIL import Image
from screen import expect, row, wait_until

pytestmark = pytest.mark.browser
SIZES = [(400, 600), (400, 537), (400, 300), (640, 200)]


@pytest.fixture
def shapes(page, server):
    """The library's comics, with covers of different shapes. The names, by shape."""
    page.goto(server.url + "/#/library")
    expect(page.locator(".grid .card").first).to_be_visible()
    cards = page.locator(".grid .card").all()[:len(SIZES)]
    assert len(cards) == len(SIZES)
    found = {c.get_attribute("href").split("/")[-1]: (c.get_attribute("title"), size) for c, size in zip(cards, SIZES)}

    def picture(route):
        size = next((s for key, (_, s) in found.items() if key in route.request.url), SIZES[0])
        out = io.BytesIO()
        Image.new("RGB", size, (200, 80, 40)).save(out, "PNG")
        route.fulfill(body=out.getvalue(), content_type="image/png")
    page.route("**/cover?*", picture)
    return list(found.values())


def card(page, title):
    return page.locator(".grid .card").and_(page.get_by_title(title, exact=True))


def standing(page, shapes):
    """Every cover has its picture's shape, and those of a row end at the same height."""
    rows = {}
    for title, (w, h) in shapes:
        box = card(page, title).locator(".cover").bounding_box()
        if abs(box["height"] - box["width"] * h / w) > 1.5:
            return False
        if page.evaluate("e => getComputedStyle(e).width !== getComputedStyle(e.parentElement).width", card(page, title).locator(".front").element_handle()):
            return False
        place = card(page, title).evaluate("e => Math.round(e.closest('.grid > *').getBoundingClientRect().bottom)")
        rows.setdefault(place, []).append(box["y"] + box["height"])
    return all(max(r) - min(r) <= 1.5 for r in rows.values())


@pytest.mark.parametrize("size", [(1440, 860), (375, 812), (812, 375)], ids=str)
@pytest.mark.parametrize("look", ["Slate", "Wood"])
def test_covers_keep_their_shape_and_stand_on_one_line(page, server, shapes, look, size):
    page.goto(server.url + "/#/settings/reading")
    page.get_by_role("button", name=look).click()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(server.url + "/#/library")
    page.reload()
    wait_until(lambda: standing(page, shapes))
    expect(page.locator(".card .backdrop")).to_have_count(0)


@pytest.mark.parametrize("look", ["Slate", "Wood"])
def test_the_buttons_are_on_the_cover(page, server, shapes, look):
    page.goto(server.url + "/#/settings/reading")
    page.get_by_role("button", name=look).click()
    page.goto(server.url + "/#/library")
    page.reload()
    wait_until(lambda: standing(page, shapes))
    for title, (_, _) in shapes:
        card(page, title).locator("small").first.hover()
        edit, more = (page.get_by_role("button", name=f"{what} {title}", exact=True) for what in ("Edit", "More for"))
        expect(edit).to_be_visible()
        cover, over, top, low = (e.bounding_box() for e in (card(page, title).locator(".cover"), page.locator(".cover-buttons"), edit, more))
        assert abs(over["y"] + over["height"] - cover["y"] - cover["height"]) <= 1.5, title
        assert abs(over["height"] - max(cover["height"], 92)) <= 1.5, title
        assert top["y"] + top["height"] <= low["y"] or top["x"] + top["width"] <= low["x"], title       # they do not overlap, on however low a cover


def test_a_picture_far_too_tall_does_not_fill_the_page(page, server, shapes):
    title = shapes[0][0]
    shapes[0] = (title, (100, 1000))
    out = io.BytesIO()
    Image.new("RGB", (100, 1000)).save(out, "PNG")
    page.route("**/cover?*", lambda route: route.fulfill(body=out.getvalue(), content_type="image/png"))
    page.reload()
    cover = card(page, title).locator(".cover")
    wait_until(lambda: abs(cover.bounding_box()["height"] - 2 * cover.bounding_box()["width"]) <= 1.5)


@pytest.mark.parametrize("size", [(1440, 860), (375, 812), (812, 375)], ids=str)
@pytest.mark.parametrize("look", ["Slate", "Wood"])
def test_series_and_single_comics_stand_on_one_line(page, server, shapes, look, size):
    shapes[0] = (shapes[0][0], (390, 600))
    out = io.BytesIO()
    Image.new("RGB", (390, 600)).save(out, "PNG")
    page.route("**/cover?*", lambda route: route.fulfill(body=out.getvalue(), content_type="image/png"))
    page.goto(server.url + "/#/settings/reading")
    page.get_by_role("button", name=look).click()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Group series").click()
    expect(page.locator(".fan-card")).to_have_count(2)
    # A long name and no authors: the text below is as high for all
    page.locator(".fan-card .name").first.evaluate("e => { e.textContent = 'A very long name of a series '.repeat(5); }")
    page.locator(".fan-card small").first.evaluate("e => { e.textContent = ''; }")
    lines = """() => { const rows = {};
        for (const e of document.querySelectorAll('.grid > *')) {
            const b = e.getBoundingClientRect(), on = e.querySelector('.fan, .cover').getBoundingClientRect();
            (rows[Math.round(b.bottom)] ??= []).push(on.bottom); }
        return Object.values(rows).map((r) => Math.max(...r) - Math.min(...r)); }"""
    wait_until(lambda: max(page.evaluate(lines)) <= 1.5)
    widths = page.locator(".slice .cover").evaluate_all("all => all.map((e) => e.getBoundingClientRect().width)")
    assert widths and all(abs(w - (116 if size[0] < 720 else 104 if size[1] < 480 else 150)) <= 0.5 for w in widths)


def test_a_cover_seen_before_has_its_place_at_once_on_the_comics_page(page, server, shapes):
    page.reload()
    wait_until(lambda: standing(page, shapes))
    title, (w, h) = shapes[2]
    page.unroute("**/cover?*")
    page.route("**/cover?*", lambda route: None)       # the larger picture is still on its way
    card(page, title).locator("small").first.click()
    cover = page.locator(".item > .cover")
    expect(cover).to_be_visible()
    box = cover.bounding_box()
    assert abs(box["height"] - box["width"] * h / w) <= 1.5


def test_the_whole_name_of_a_stack_is_shown_on_hover(page, server):
    page.goto(server.url + "/#/series")
    expect(page.locator(".fan-card").first).to_have_attribute("title", "East")


def test_a_cover_comes_by_itself_when_the_server_is_less_busy(page, server, shapes):
    (title, _), asked = shapes[0], []
    key = row(server, title)["id"]

    def busy(route):
        asked.append(1)
        return route.fulfill(status=429, body="{}") if len(asked) < 4 else route.fallback()
    page.route(f"**/{key}/cover?*", busy)
    page.goto(server.url + "/#/library")
    page.reload()
    expect(card(page, title).locator(".cover img")).to_have_js_property("naturalWidth", 400, timeout=20_000)
    assert len(asked) >= 4 and card(page, title).locator(".no-cover").count() == 0
    page.problems.clear()


def test_covers_ask_a_busy_server_one_after_the_other(page, server, shapes):
    page.clock.install()
    asked = []

    def busy(route):
        asked.append(route.request.resource_type)
        route.fulfill(status=429, body="{}")
    page.route("**/cover?*", busy)
    page.reload()
    wait_until(lambda: page.wait_for_timeout(50) or asked.count("fetch") >= len(shapes))
    page.wait_for_timeout(300)
    once = asked.count("fetch")
    page.clock.fast_forward(2100)
    page.wait_for_timeout(500)
    assert asked.count("fetch") == once + 1
    page.problems.clear()
