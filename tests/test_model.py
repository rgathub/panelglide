from types import SimpleNamespace

import numpy as np
import pytest

from panelglide.detect import Detection
from panelglide.model import RfDetrModel, SecondOpinion, YoloModel, decide

LEFT, RIGHT = (.05, .05, .48, .95), (.52, .05, .95, .95)


def test_duplicates_merge_but_insets_survive():
    near = (.06, .05, .48, .95)
    inset = (.1, .1, .25, .25)
    found = decide([LEFT, near, RIGHT, inset], [.9, .8, .9, .9])
    assert found.mode == "panels" and len(found.boxes) == 3


def test_single_and_empty_are_full():
    assert decide([LEFT], [.9]).mode == "full"
    assert decide([], []).mode == "full"


def test_doubtful_box_lowers_confidence():
    assert decide([LEFT, RIGHT], [.9, .95]).confidence == pytest.approx(.9)
    assert decide([LEFT, RIGHT, (.1, .1, .3, .3)], [.9, .95, .45]).confidence == pytest.approx(.55)


def test_doubtful_boxes_do_not_count_in_how_sure_the_kept_ones_are():
    assert decide([LEFT, RIGHT, (.1, .1, .3, .3)], [.9, .95, .45]).sure == pytest.approx(.9)


class FakeSession:
    def __init__(self, outputs, shape):
        self.outputs, self.shape = outputs, shape

    def get_inputs(self):
        return [SimpleNamespace(name="images", shape=self.shape)]

    def run(self, names, feed):
        self.fed = next(iter(feed.values()))
        return self.outputs


def test_yolo_undoes_letterbox_padding():
    # A 610x1000 page becomes 390x640 padded to 416 (13 a side)
    raw = np.zeros((1, 5, 2), np.float32)
    raw[0, :, 0] = [13 + 97.5, 320, 195, 640, .9]
    raw[0, :, 1] = [13 + 292.5, 320, 195, 640, .9]
    session = FakeSession([raw], [1, 3, "h", "w"])
    found = YoloModel(session).detect(np.zeros((1000, 610, 3), np.uint8))
    assert session.fed.shape == (1, 3, 640, 416)
    assert sorted(found.boxes)[0] == pytest.approx((0, 0, .5, 1), abs=.002)
    assert sorted(found.boxes)[1] == pytest.approx((.5, 0, .5, 1), abs=.002)


def test_rfdetr_uses_only_the_panel_class():
    dets = np.array([[[.25, .5, .4, .9], [.75, .5, .4, .9], [.5, .5, .1, .1]]], np.float32)
    labels = np.full((1, 3, 5), -5, np.float32)
    labels[0, 0, 3] = labels[0, 1, 3] = labels[0, 2, 2] = 5
    found = RfDetrModel(FakeSession([dets, labels], [1, 3, 768, 768])).detect(np.zeros((90, 60, 3), np.uint8))
    assert len(found.boxes) == 2 and found.mode == "panels"


class Fixed:
    device = "cpu"

    def __init__(self, boxes, confidence):
        self.found = Detection(list(boxes), confidence, "panels" if len(boxes) > 1 else "full")
        self.calls = 0

    def detect(self, rgb):
        self.calls += 1
        return self.found


A, B = [(0, 0, .5, 1), (.5, 0, .5, 1)], [(0, 0, 1, .5), (0, .5, 1, .5)]


@pytest.mark.parametrize("first, second, boxes, mode, calls", [
    (Fixed(A, .9), Fixed(B, .9), A, "panels", 0),      # sure: the second model is not run
    (Fixed(A, .6), Fixed(B, .9), B, "panels", 1),      # second opinion wins when it is sure
    (Fixed(A, .6), Fixed(A, .6), A, "panels", 1),      # both unsure but they agree
    (Fixed(A, .6), Fixed(B, .6), A, "full", 1),        # both unsure and they differ
    (Fixed(A[:1], .9), Fixed(B, .9), B, "panels", 1),  # one box is never a sure answer
    (Fixed([], 0), Fixed([], 0), [], "full", 1),
])
def test_second_opinion(first, second, boxes, mode, calls):
    found = SecondOpinion(first, second).detect(None)
    assert (found.boxes, found.mode, second.calls) == (boxes, mode, calls)


@pytest.mark.parametrize("first, second, boxes", [
    (Fixed([], 0), Fixed(B, .6), B),        # nothing from the first: the second model's are a better start
    (Fixed(A[:1], .9), Fixed(B, .6), B),
    (Fixed([], 0), Fixed(A[:1], .9), A[:1]),
])
def test_an_unsure_page_keeps_what_either_model_found(first, second, boxes):
    found = SecondOpinion(first, second).detect(None)
    assert (found.boxes, found.mode, found.reason) == (boxes, "full", "models unsure")
