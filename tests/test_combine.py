"""Pages where neither model is sure of every panel, but the two are together."""
import pytest
from helpers import page

from panelglide import worker
from panelglide.combine import combine
from panelglide.finders import FILES, PAIR, Finders
from panelglide.model import SecondOpinion, decide

BANNER, LEFT, RIGHT = (.05, .0333, .95, .3333), (.05, .3667, .48, .9667), (.52, .3667, .95, .9667)
PAGE = page(*[tuple(round(v * s) for v, s in zip(b, (1000, 1500, 1000, 1500))) for b in (BANNER, LEFT, RIGHT)])
SCREEN = (.3, .06, .7, .3)     # a picture inside the banner


def corners(found):
    return found and sorted((round(b.x, 4), round(b.y, 4), round(b.x + b.w, 4), round(b.y + b.h, 4)) for b in found.boxes)


ALL = sorted([BANNER, LEFT, RIGHT])


def test_each_model_is_sure_of_what_the_other_is_not():
    found = combine(PAGE, [(.9, LEFT), (.9, RIGHT), (.4, SCREEN)], [(.9, BANNER), (.6, LEFT), (.9, RIGHT)])
    assert (corners(found), found.mode, found.reason) == (ALL, "panels", "both models")


def test_a_panel_that_one_model_saw_in_pieces():
    top, bottom = (.05, .3667, .48, .65), (.05, .67, .48, .9667)
    found = combine(PAGE, [(.9, top), (.9, bottom), (.8, RIGHT)], [(.9, BANNER), (.8, LEFT), (.6, RIGHT)])
    assert corners(found) == ALL


def test_a_missed_panel_is_added():
    found = combine(PAGE, [(.9, BANNER)], [(.9, LEFT)])
    assert found.mode == "panels" and len(found.boxes) == 3


@pytest.mark.parametrize("first, second", [
    ([(.9, LEFT), (.9, RIGHT)], [(.6, BANNER)]),                                        # nobody is sure of the banner
    ([(.9, LEFT), (.9, RIGHT), (.9, SCREEN)], [(.9, BANNER)]),                          # one inside another
    ([(.9, LEFT), (.9, RIGHT)], [(.9, BANNER), (.9, (.05, .2, .95, .6))]),              # two that overlap
    ([(.9, BANNER), (.9, (.05, .3667, .95, .9667))], [(.9, LEFT), (.9, RIGHT)]),        # two panels, and both as one
    ([(.9, BANNER)], [(.6, BANNER)]),                                                   # a single panel
    ([], []),
])
def test_a_page_that_stays_whole(first, second):
    im = page((50, 50, 950, 500)) if len(first) == 1 else PAGE
    assert combine(im, first, second) is None


def test_art_outside_the_panels_stays_whole():
    insets = (.1, .1, .3, .3), (.6, .6, .8, .8)
    assert combine(page((0, 0, 1000, 1500)), [(.9, insets[0])], [(.9, insets[1])]) is None


def test_a_caption_that_only_one_model_half_saw_stays_whole():
    caption, left, right = (.05, .02, .95, .09), (.05, .12, .48, .97), (.52, .12, .95, .97)     # too thin to count as art outside
    im = page((50, 30, 950, 135), (50, 180, 480, 1455), (520, 180, 950, 1455))
    assert combine(im, [(.65, left)], [(.9, left), (.9, right), (.45, caption)]) is None


class Model:
    device = "cpu"

    def __init__(self, *seen):
        self.seen = seen

    def detect(self, rgb):
        return decide([c for _, c in self.seen], [s for s, _ in self.seen])


@pytest.fixture
def pair(tmp_path, monkeypatch):
    def make(first, second):
        for name in FILES[PAIR]:
            (tmp_path / name).touch()
        models = iter([first, second])
        monkeypatch.setattr(worker, "load", lambda *_: next(models))
        return worker.Pair(Finders(tmp_path))
    return make


def test_the_finder_combines_its_models(pair):
    found = pair(Model((.9, LEFT), (.9, RIGHT), (.4, SCREEN)), Model((.9, BANNER), (.6, LEFT), (.9, RIGHT))).detect(PAGE)
    assert (corners(found), found.mode) == (ALL, "panels")


def test_a_page_that_stays_whole_keeps_its_boxes(pair):
    found = pair(Model((.65, LEFT), (.65, RIGHT)), Model((.6, BANNER), (.65, LEFT))).detect(PAGE)
    assert (corners(found), found.mode, found.reason) == (sorted([LEFT, RIGHT]), "full", "models unsure")


def test_a_sure_model_is_not_combined():
    found = SecondOpinion(Model((.9, LEFT), (.9, RIGHT)), Model((.9, BANNER), (.9, LEFT))).detect(PAGE)
    assert corners(found) == sorted([LEFT, RIGHT])
