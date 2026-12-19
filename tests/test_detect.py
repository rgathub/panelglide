import cv2
import numpy as np
import pytest

from panelglide.detect import detect
from panelglide.order import order

W, H = 1000, 1500
GRID = [(50, 50, 480, 500), (510, 50, 950, 500), (50, 530, 950, 950), (50, 980, 480, 1450), (510, 980, 950, 1450)]


def page(rects, paper=255, line=0, size=(W, H)):
    rng = np.random.default_rng(1)
    im = np.full((size[1], size[0], 3), paper, np.uint8)
    for x0, y0, x1, y1 in rects:
        im[y0:y1, x0:x1] = rng.integers(60, 190, (y1 - y0, x1 - x0, 3), dtype=np.uint8)
        cv2.rectangle(im, (x0, y0), (x1 - 1, y1 - 1), (line,) * 3, 4)
    return im


def assert_found(result, rects, size=(W, H)):
    assert result.mode == "panels", result
    got = order(result.boxes)
    assert len(got) == len(rects)
    for b, (x0, y0, x1, y1) in zip(got, rects):
        want = (x0 / size[0], y0 / size[1], (x1 - x0) / size[0], (y1 - y0) / size[1])
        assert tuple(b) == pytest.approx(want, abs=max(0.012, 5 / min(size)))


def test_white_gutters():
    assert_found(detect(page(GRID)), GRID)


def test_black_gutters():
    assert_found(detect(page(GRID, paper=0, line=255)), GRID)


def test_mostly_white_panels_with_borders():
    im = page(GRID)
    for x0, y0, x1, y1 in GRID:
        im[y0 + 4:y1 - 4, x0 + 4:x1 - 4] = 255
    assert_found(detect(im), GRID)


def test_balloon_crossing_a_gutter():
    im = page(GRID)
    cv2.ellipse(im, (495, 150), (60, 25), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(im, (495, 150), (60, 25), 0, 0, 360, (0, 0, 0), 2)
    assert_found(detect(im), GRID)


def test_page_number_is_ignored():
    im = page(GRID)
    cv2.putText(im, "12", (480, 1485), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
    assert_found(detect(im), GRID)


def test_strip():
    rects = [(10, 10, 290, 250), (310, 10, 590, 250), (610, 10, 890, 250)]
    assert_found(detect(page(rects, size=(900, 266))), rects, (900, 266))


@pytest.mark.parametrize("im", [
    page([]), page([], paper=0), page([(0, 0, W, H)]), page([(50, 50, 950, 1450)]),
], ids=["blank", "black", "full bleed", "one image"])
def test_not_multi_panel_is_full(im):
    assert detect(im).mode == "full"
