import cv2
import numpy as np
import pytest

from panelglide.detect import Detection
from panelglide.leftover import complete, without_borders
from panelglide.order import Box


def art(im, x0, y0, x1, y1):
    rng = np.random.default_rng(2)
    noise = rng.integers(0, 255, ((y1 - y0) // 8 + 1, (x1 - x0) // 8 + 1), dtype=np.uint8)
    noise = cv2.resize(noise, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST)
    im[y0:y1, x0:x1] = noise[..., None]


def page(*rects):
    im = np.full((1500, 1000, 3), 255, np.uint8)
    for r in rects:
        art(im, *r)
    return im


TOP, LEFT = (50, 50, 950, 500), (50, 550, 480, 1000)
BOXES = [Box(.05, .0333, .9, .3), Box(.05, .3667, .43, .3)]


def panels(boxes=BOXES):
    return Detection(list(boxes), .9, "panels")


def test_nothing_left_over():
    assert complete(page(TOP, LEFT), panels()).boxes == BOXES


def test_missed_panel_in_a_clear_space_is_added():
    found = complete(page(TOP, LEFT, (540, 570, 930, 980)), panels())
    assert found.mode == "panels" and len(found.boxes) == 3
    assert abs(found.boxes[2].x - .54) < .03 and abs(found.boxes[2].w - .39) < .05


def test_caption_and_figure_become_one_panel():
    im = page(TOP, LEFT, (600, 720, 800, 980))
    for i, line in enumerate(["SHE SAYS WE DON'T", "REALLY UNDERSTAND"]):
        cv2.putText(im, line, (560, 620 + i * 45), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 3)
    found = complete(im, panels())
    assert len(found.boxes) == 3 and found.boxes[2].y < .42


def test_background_art_around_insets_is_full():
    insets = [Box(.1, .1, .2, .2), Box(.6, .6, .2, .2)]
    assert complete(page((0, 0, 1000, 1500)), panels(insets)).mode == "full"


def unsure(boxes, sure=.9):
    return Detection(list(boxes), .6, "full", "models unsure", sure)


TIDY = page((50, 50, 950, 700), (50, 750, 950, 1450))
TWO = [Box(.05, .0333, .9, .4333), Box(.05, .5, .9, .4667)]


def test_an_unsure_page_says_how_sure_its_boxes_are():
    found = complete(TIDY, unsure(TWO))
    assert (found.mode, found.boxes, found.reason, found.sure) == ("full", TWO, "models unsure", .9)


@pytest.mark.parametrize("im, boxes, sure", [
    (TIDY, TWO, .69),                                               # less than any library can ask for
    (TIDY, [TWO[0], Box(.05, .3, .9, .6667)], .9),                  # two that overlap
    (page(TOP, LEFT), BOXES, .9),                                   # little of the page
    (TIDY, [*TWO, Box(0, .1, .04, .5)], .9),                        # a strip of its edge
    (page((0, 0, 1000, 1500)), TWO, .9),                            # art all around
])
def test_boxes_that_do_not_make_a_tidy_page_are_never_sure(im, boxes, sure):
    found = complete(im, unsure(boxes, sure))
    assert (found.mode, found.boxes, found.sure) == ("full", boxes, 0)


def test_art_outside_sure_panels():
    everywhere, insets = page((0, 0, 1000, 1500)), [Box(.1, .1, .2, .2), Box(.6, .6, .2, .2)]
    large = [Box(.1, .1, .8, .35), Box(.1, .5, .8, .35)]
    assert complete(everywhere, panels(large)).sure == .9
    assert complete(everywhere, panels(insets)).sure == 0           # small ones on one large picture
    assert complete(everywhere, Detection(large, .8, "panels")).sure == 0


def test_page_number_is_ignored():
    im = page(TOP, LEFT)
    cv2.putText(im, "152", (480, 1470), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
    assert len(complete(im, panels()).boxes) == 2


def test_only_paired_side_strips_are_decoration():
    left, right, tall = Box(0, .05, .1, .9), Box(.9, .05, .1, .9), Box(.02, .05, .12, .9)
    assert without_borders([left, *BOXES, right]) == BOXES
    assert without_borders([tall, *BOXES]) == [tall, *BOXES]


def test_text_running_down_a_strip_gutter_is_ignored():
    im = np.full((400, 1300, 3), 255, np.uint8)
    art(im, 10, 10, 600, 390)
    art(im, 680, 10, 1290, 390)
    art(im, 628, 20, 652, 380)
    boxes = [Box(10 / 1300, .025, 590 / 1300, .95), Box(680 / 1300, .025, 610 / 1300, .95)]
    assert complete(im, panels(boxes)).boxes == boxes
