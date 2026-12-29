"""The wooden look, which is the same on every screen."""
import pytest
from screen import expect, row, soon, wait_until

pytestmark = pytest.mark.browser
WALL = "getComputedStyle(document.querySelector('main')).backgroundImage"
SHELF = """(e) => { const b = e.getBoundingClientRect(), s = getComputedStyle(e, '::before');
    return { shown: s.content !== 'none' && s.backgroundImage.includes('gradient'), top: b.bottom - parseFloat(s.height), left: b.left + parseFloat(s.left), right: b.right - parseFloat(s.right) }; }"""


@pytest.fixture
def wood(page, server):
    page.goto(server.url + "/#/settings/reading")
    page.get_by_role("button", name="Wood").click()
    return page


@pytest.fixture
def collection(server):
    key = server.store.name_collection("admin", "Best")
    server.store.collect(key, row(server, "Plain")["id"], True)
    return key


@pytest.mark.parametrize("size", [(1440, 860), (375, 812), (812, 375)], ids=str)
def test_every_screen_with_covers_has_the_wall_and_shelves(wood, server, collection, size):
    wood.set_viewport_size({"width": size[0], "height": size[1]})
    for path in ("library", "series", "series/west", "authors", "authors/Zo%C3%AB%20Kravi%C4%87", "collections", f"collections/{collection}"):
        wood.goto(f"{server.url}/#/{path}")
        first = wood.locator(".grid > *").first
        expect(first).to_be_visible()
        assert "wood" in wood.evaluate(WALL), path
        on = first.locator(".cover, .fan").first
        # The cover stands on it, once it is drawn: before that the browser only guesses its height
        wait_until(lambda: abs(first.evaluate(SHELF)["top"] - on.bounding_box()["y"] - on.bounding_box()["height"]) <= 1.5)
        shelf = first.evaluate(SHELF)
        assert shelf["shown"], path
        assert shelf["left"] <= first.bounding_box()["x"] - 14, path
        assert wood.evaluate("document.documentElement.scrollWidth") <= size[0], path
    wood.goto(server.url + "/#/")
    expect(wood.locator(".ledge").first).to_be_visible()
    assert soon(lambda: "wood" in wood.evaluate(WALL))


def test_covers_in_a_grouped_library_stand_on_one_shelf(wood, server):
    wood.set_viewport_size({"width": 1440, "height": 860})
    wood.goto(server.url + "/#/library")
    wood.get_by_role("button", name="Group series").click()
    expect(wood.locator(".fan-card")).to_have_count(2)
    tops = {(round(e.bounding_box()["y"]), round(e.evaluate(SHELF)["top"])) for e in wood.locator(".grid > *").all()}
    rows = {y for y, _ in tops}
    assert len(tops) == len(rows)


def test_a_shelf_reaches_the_edge_after_a_comic_without_a_series(wood, server):
    wood.set_viewport_size({"width": 740, "height": 860})
    wood.goto(server.url + "/#/library")
    wood.get_by_role("button", name="Group series").click()
    expect(wood.locator(".fan-card")).to_have_count(2)
    plain = wood.locator(".grid > .holder.one").first
    assert soon(lambda: plain.evaluate(SHELF)["right"] >= wood.evaluate("document.documentElement.clientWidth"))
    title, author = plain.locator("small").all()
    colour = "e => getComputedStyle(e).color"
    assert soon(lambda: title.evaluate(colour) != author.evaluate(colour))


def test_the_other_screens_have_its_colours(wood, server):
    slate = "rgb(38, 43, 52)"
    for path in ("settings/reading", "stats", "upload", "bookmarks", f"comic/{row(server, 'Plain')['id']}"):
        wood.goto(f"{server.url}/#/{path}")
        expect(wood.locator("main h1, main h2").first).to_be_visible()
        assert wood.evaluate("getComputedStyle(document.body).backgroundColor") != slate, path
    wood.reload()
    assert soon(lambda: wood.evaluate("getComputedStyle(document.body).backgroundColor") != slate)
    wood.goto(server.url + "/#/settings/reading")
    wood.get_by_role("button", name="Slate").click()
    assert soon(lambda: wood.evaluate("getComputedStyle(document.body).backgroundColor") == slate)
