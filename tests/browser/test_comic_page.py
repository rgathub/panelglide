"""How a comic's page uses the width of the window."""
import re

import pytest
from screen import expect, row, soon

pytestmark = pytest.mark.browser
STORY = "Following the loss of most of his colleagues in a violent ambush, Kenton has become Lord Mastrell. " * 6


def boxes(page, server, width, height=900, story=STORY):
    with server.store.db() as db:
        db.execute("UPDATE comics SET description=? WHERE title='Plain'", (story,))
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    page.reload()
    expect(page.locator(".item h1")).to_have_text("Plain")
    expect(page.locator(".item > .cover")).to_have_attribute("style", re.compile("aspect-ratio"))     # it has come, and has its height
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return {name: page.locator(f".item {which}").bounding_box() for name, which in
            (("cover", "> .cover"), ("facts", ".told dl"), ("story", ".about")) if story or name != "story"}


@pytest.mark.parametrize("width", [1440, 1920, 2560])
def test_a_wide_window_has_the_story_beside_the_facts(page, server, width):
    at = boxes(page, server, width)
    story, facts = at["story"], at["facts"]
    assert abs(story["y"] - facts["y"]) < 6 and story["x"] + story["width"] < facts["x"]
    assert facts["x"] + facts["width"] > width - 60       # up to the edge of the window
    assert story["width"] < 760                           # lines stay readable
    assert 230 < at["cover"]["width"] <= 340


@pytest.mark.parametrize("width, height, cover", [(1000, 800, 230), (768, 1024, 230), (375, 667, 150), (844, 390, 150)])
def test_a_narrow_one_has_the_story_below(page, server, width, height, cover):
    at = boxes(page, server, width, height)
    assert at["story"]["y"] >= at["facts"]["y"] + at["facts"]["height"] and abs(at["story"]["x"] - at["facts"]["x"]) < 1
    assert at["cover"]["width"] == cover


def test_all_buttons_are_on_one_row_when_there_is_room(page, server):
    server.store.save_place("admin", row(server, "Plain")["id"], 1, 0)
    boxes(page, server, 1600)
    tops = page.locator(".item .actions > .button").evaluate_all("all => all.map((b) => b.getBoundingClientRect().top)")
    assert len(tops) >= 4 and len(set(tops)) == 1


def test_facts_without_a_story_start_at_the_left(page, server):
    at = boxes(page, server, 1600, story="")
    assert soon(lambda: abs(at["facts"]["x"] - page.locator(".item h1").bounding_box()["x"]) < 1)


def test_one_picker_at_a_time_below_buttons_that_stay_in_place(page, server):
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    names = ("Collections", "Tags", "Age rating")
    buttons = [page.locator(".pickers").get_by_role("button", name=name, exact=True) for name in names]
    expect(buttons[0]).to_be_visible()
    before = [b.bounding_box() for b in buttons]
    for name, button in zip(names, buttons):
        button.click()
        box = page.get_by_role("group", name=name, exact=True)
        expect(box).to_be_visible()
        expect(page.locator(".pickers fieldset")).to_have_count(1)
        assert soon(lambda: [b.bounding_box() for b in buttons] == before)
        assert soon(lambda: box.bounding_box()["y"] >= before[-1]["y"] + before[-1]["height"])
        assert soon(lambda: box.evaluate("e => e.contains(document.activeElement)"))
