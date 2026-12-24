"""Joins what the two models found, on pages where neither is sure of every panel."""
from .detect import Detection
from .leftover import _apart, complete
from .model import KEEP, SURE, _area, _overlap, corners
from .order import Box


def _alike(a, b):
    shared = _overlap(a, b)
    return shared / (_area(a) + _area(b) - shared)


def _within(a, b):
    """The share of a that lies in b."""
    return _overlap(a, b) / _area(a)


def _sure_of(first, second):
    """Every panel that either model is sure of, if their other boxes are those panels too, or pieces of them."""
    found = []
    for score, box in sorted(first + second, reverse=True):
        if score >= SURE and not any(_alike(box, b) > .75 for b in found):
            found.append(box)
    rest = [box for score, box in first + second if score < SURE]
    return found if all(any(_alike(b, box) > .5 or _within(box, b) > .9 for b in found) for box in rest) else []


def _second_backed(first, second):
    """The second model's panels, if one of the two is sure of each, and neither saw anything else."""
    kept = [(score, box) for score, box in second if score >= KEEP]
    if any(max([score] + [s for s, b in first if _alike(box, b) > .75]) < SURE for score, box in kept):
        return []
    known = all(any(_alike(b, box) > .75 or _within(box, b) > .9 for _, b in kept) for _, box in first + second)
    return [box for _, box in kept] if known else []


def _page(rgb, found):
    """The panels as a page to go through, or None."""
    boxes = [Box(a, b, c - a, d - b) for a, b, c, d in found]
    if len(boxes) < 2 or not _apart(boxes):
        return None
    for i, box in enumerate(found):     # mostly filled by smaller ones: a group of panels, not one
        if sum(_overlap(box, b) for j, b in enumerate(found) if j != i and _area(b) < _area(box)) > .5 * _area(box):
            return None
    page = complete(rgb, Detection(boxes, SURE, "panels"))
    return page if page.mode == "panels" else None


def combine(rgb, first, second):
    """The page's panels from both models' boxes, each as (score, corners), or None if it is better shown whole."""
    page = _page(rgb, _sure_of(first, second)) or _page(rgb, _second_backed(first, second))
    if page is None:
        return None
    # One inside another is right for an inset, but more often the same picture twice
    found = corners(page.boxes)
    if any(_area(a) < _area(b) and _within(a, b) > .5 for a in found for b in found):
        return None
    return Detection(page.boxes, page.confidence, "panels", "both models")
