"""The rules that find columns on a page of a magazine, on what the model saw on pages of a trial with 200 magazines."""
import json
from pathlib import Path

import pytest

from panelglide.columns import Block, is_comic, page_of, pieces
from panelglide.detect import Detection
from panelglide.order import Box

TRIAL = json.loads(Path(__file__).with_name("columns.json").read_text("utf-8"))


def blocks(rows):
    return [Block(*row) for row in rows]


def text(*corners):
    return Block("text", .9, *corners)


def panels(rows):
    return [Box(x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in rows]


def spots(found):
    return [(p["x"], p["y"]) for p in found]


@pytest.mark.parametrize("page", TRIAL["pages"], ids=lambda p: str(p["page"]))
def test_pieces_are_those_of_the_trial(page):
    found, doubts = pieces(blocks(page["blocks"]), *page["size"])
    assert doubts == page["doubts"] and len(found) == len(page["pieces"])
    for piece, (x0, y0, x1, y1) in zip(found, page["pieces"]):
        assert (piece["x"], piece["y"], piece["x"] + piece["w"], piece["y"] + piece["h"]) == pytest.approx((x0, y0, x1, y1), abs=.002)


@pytest.mark.parametrize("page", TRIAL["comics"], ids=lambda p: p["page"])
def test_comic_pages_are_those_of_the_trial(page):
    assert is_comic(blocks(page["blocks"]), panels(page["panels"])) == page["comic"]


def test_two_columns_under_a_title():
    title, left, right = Block("doc_title", .9, .1, .05, .9, .12), text(.1, .2, .48, .9), text(.52, .2, .9, .9)
    found, doubts = pieces([right, title, left], 1000, 1400)
    assert not doubts and [p["text"] for p in found] == [True, True, True]
    assert spots(found) == [pytest.approx(at, abs=.01) for at in ((.1, .05), (.1, .2), (.52, .2))]


def test_a_picture_is_no_text():
    found, _ = pieces([Block("image", .9, .1, .1, .48, .9), text(.52, .1, .9, .9)], 1000, 1400)
    assert [p["text"] for p in found] == [False, True]


def test_what_is_below_each_other_without_columns_is_one_piece():
    found, doubts = pieces([text(.1, .1, .9, .4), text(.1, .5, .9, .9)], 1000, 1400)
    assert len(found) == 1 and not doubts


def test_a_header_and_a_page_number_are_no_pieces():
    found, doubts = pieces([Block("header", .9, .1, .02, .9, .04), text(.1, .1, .9, .9), Block("number", .9, .48, .95, .52, .97)], 1000, 1400)
    assert len(found) == 1 and not doubts


def test_more_than_twelve_pieces_are_too_many():
    rows = [(.02 + n * .14, .3 if n % 2 else .7) for n in range(7)]      # each has its gap elsewhere
    found, doubts = pieces([text(*side) for y, x in rows for side in ((.05, y, x - .02, y + .12), (x + .02, y, .95, y + .12))], 1000, 2000)
    assert len(found) == 14 and doubts == ["many"]


def test_a_spread_goes_left_page_first():
    found, doubts = pieces([text(x, .1, x + .19, .9) for x in (.76, .04, .53, .27)], 2000, 1400)
    assert not doubts and [round(x, 1) for x, _ in spots(found)] == [0, .3, .5, .8]


TWO = [text(.1, .1, .48, .9), text(.52, .1, .9, .9)]


def never():
    raise AssertionError("panels were looked for")


@pytest.mark.parametrize("angle, mode, reason", [(-89, "full", "on its side"), (4, "columns", "")])
def test_a_page_on_its_side_is_not_sure(angle, mode, reason):
    found = page_of(TWO, angle, 1000, 1400, never)
    assert (found["mode"], found["reason"]) == (mode, reason)


def test_panels_are_looked_for_only_with_little_text():
    found = page_of(TWO, 0, 1000, 1400, never)
    assert found["mode"] == "columns" and len(found["pieces"]) == 2


def grid(mode="panels", sure=0.0):
    return Detection([Box(.5, 0, .5, .5), Box(0, 0, .5, .5), Box(0, .5, 1, .5)], .9, mode, "", sure)


BALLOONS = [text(.1, .1, .3, .15), text(.6, .6, .8, .65)]


def test_a_comic_page_has_its_panels_in_order():
    found = page_of(BALLOONS, 0, 1000, 1400, grid)
    assert found["mode"] == "panels" and found["sure"] == 1 and spots(found["panels"]) == [(0, 0), (.5, 0), (0, .5)]


def test_a_comic_page_with_hardly_any_text_is_not_taken_for_one_on_its_side():
    """The model tells from the text how a page is turned, and guesses where there is none."""
    assert page_of(BALLOONS, -89, 1000, 1400, grid)["mode"] == "panels"
    assert page_of([], -89, 1000, 1400, lambda: Detection(reason="no panels")) == {"mode": "full", "reason": "on its side"}


def test_it_says_how_sure_the_finder_is_of_a_comic_page():
    assert page_of(BALLOONS, 0, 1000, 1400, lambda: grid("full", .62))["sure"] == .62


def test_without_the_panel_model_a_page_with_little_text_is_shown_whole():
    found = page_of(BALLOONS, 0, 1000, 1400, None)
    assert found["mode"] == "full" and found["reason"] == "little text"


def test_a_page_without_blocks_is_shown_whole():
    assert page_of([], 0, 1000, 1400, None)["mode"] == "full"


def test_a_page_with_a_doubt_is_shown_whole():
    page = next(p for p in TRIAL["pages"] if p["doubts"] == ["side by side"])
    found = page_of(blocks(page["blocks"]), 0, *page["size"], lambda: Detection())
    assert (found["mode"], found["reason"]) == ("full", "side by side")
