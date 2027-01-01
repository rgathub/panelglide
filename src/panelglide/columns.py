"""Columns on a page of a magazine, from the blocks that the layout model found on it. Nothing here loads a model.

The blocks are painted on an empty page, and the empty strips between them cut it again and again into pieces. All numbers
are from a trial with 200 pages of 200 magazines: 177 were right, 16 not sure, and 7 wrong, of which 4 were comic pages.
The rule for comic pages was chosen on 764 pages, and found 132 of 134 others, and none among 261 pages that were none."""
from typing import NamedTuple

import numpy as np

from .order import order

WIDTH = 1000                # of the page that the blocks are painted on
LEAST_SCORE = .35           # of a block
MOST_PIECES = 12
ON_ITS_SIDE = 45            # degrees
LITTLE_TEXT = .5            # of the page. With more, it is never a comic page
LEFT_OUT = {"header", "footer", "number", "header_image", "footer_image"}
TEXT = {"text", "content", "reference_content", "reference", "abstract", "aside_text", "vertical_text", "paragraph_title", "doc_title", "table"}
PICTURES = {"image", "chart"}
BESIDE = {"image", "figure_title"}      # may be beside text in one piece


class Block(NamedTuple):
    """What the model found, in shares of the page."""
    kind: str
    score: float
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def area(self):
        return (self.x1 - self.x0) * (self.y1 - self.y0)


def _shared(a, b):
    """How much two blocks have in common, across and down. Negative is the gap between them."""
    return min(a.x1, b.x1) - max(a.x0, b.x0), min(a.y1, b.y1) - max(a.y0, b.y0)


def _tidy(blocks):
    """Without what is no reading, and of two in one place only the surer."""
    there, kept = sorted((b for b in blocks if b.kind not in LEFT_OUT), key=lambda b: -b.score), []
    for b in there:
        whole = b.x1 - b.x0 > .97 and b.y1 - b.y0 > .97 and len(there) > 3      # the page itself
        if b.area <= 0 or whole:
            continue
        if all(max(0, (both := _shared(b, k))[0]) * max(0, both[1]) < .6 * min(b.area, k.area) for k in kept):
            kept.append(b)
    return kept


# --- cutting a painted page, which is 1 where there is a block. A box is x0, y0, x1, y1 in its pixels ---

def _runs(mask, least):
    """Where the mask is true for at least so long."""
    edges = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return [(int(a), int(b)) for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)) if b - a >= least]


def _box(ink, x0, y0, x1, y1):
    """The part of it that has something, or None."""
    part = ink[y0:y1, x0:x1]
    if part.sum() < 30:
        return None
    across, down = np.flatnonzero(part.sum(0) > max(1, .002 * (y1 - y0))), np.flatnonzero(part.sum(1) > 1)
    if not len(across) or not len(down):
        return None
    return x0 + int(across[0]), y0 + int(down[0]), x0 + int(across[-1]) + 1, y0 + int(down[-1]) + 1


def _gutters(ink, x0, y0, x1, y1):
    """The empty strips from top to bottom that leave a column on both sides."""
    if y1 - y0 < 60 or x1 - x0 < 200:
        return []
    return [(x0 + a, x0 + b) for a, b in _runs(ink[y0:y1, x0:x1].mean(0) < .006, 9) if a > 90 and x1 - x0 - b > 90]


def _rows(ink, x0, y0, x1, y1):
    """What the empty strips from side to side leave."""
    cuts = [(a + b) // 2 for a, b in _runs(ink[y0:y1, x0:x1].sum(1) <= 1, 7) if a > 0 and b < y1 - y0]
    edges = [0, *cuts, y1 - y0]
    return [(y0 + a, y0 + b) for a, b in zip(edges, edges[1:])]


def _cut(ink, region, depth=0):
    """The pieces of a region in reading order. Columns go first. Then the highest rows that have columns are cut, and what is between them stays whole."""
    region = _box(ink, *region)
    if not region:
        return []
    x0, y0, x1, y1 = region
    if depth >= 6:
        return [region]
    if gaps := _gutters(ink, *region):
        edges = [x0, *((a + b) // 2 for a, b in gaps), x1]
        return [piece for a, b in zip(edges, edges[1:]) for piece in _cut(ink, (a, y0, b, y1), depth + 1)]
    rows = _rows(ink, *region)
    if len(rows) < 2 or x1 - x0 < 200:
        return [region]
    found, plain, i = [], None, 0

    def keep():
        if plain and (one := _box(ink, x0, plain[0], x1, plain[1])):
            found.append(one)
    while i < len(rows):
        top = rows[i][0]
        last = next((j for j in range(len(rows) - 1, i - 1, -1) if rows[j][1] - top >= 150 and _gutters(ink, x0, top, x1, rows[j][1])), None)
        if last is None:
            plain = (plain[0] if plain else top, rows[i][1])
            i += 1
            continue
        keep()
        plain = None
        found += _cut(ink, (x0, top, x1, rows[last][1]), depth + 1)
        i = last + 1
    keep()
    return found


def _painted(blocks, high):
    """Each a little smaller than it is, so that blocks that touch have a gap."""
    ink = np.zeros((high, WIDTH), np.uint8)
    for b in blocks:
        top, left = int(b.y0 * high), int(b.x0 * WIDTH)
        ink[top + 3:max(top + 6, int(b.y1 * high) - 3), left + 7:max(left + 12, int(b.x1 * WIDTH) - 7)] = 1
    return ink


def _side_by_side(blocks):
    """Whether two of them are columns that no gap divided."""
    for i, a in enumerate(blocks):
        for b in blocks[i + 1:]:
            across, down = _shared(a, b)
            if across < -.005 and down > .5 * min(a.y1 - a.y0, b.y1 - b.y0) and min(a.x1 - a.x0, b.x1 - b.x0) > .12:
                return True
    return False


def pieces(blocks, width, height):
    """The pieces of a page in reading order, in shares of it, and why they are in doubt, if they are."""
    kept, high = _tidy(blocks), int(height * WIDTH / width)
    cut = [(x0 - 7, y0 - 3, x1 + 7, y1 + 3) for x0, y0, x1, y1 in _cut(_painted(kept, high), (0, 0, WIDTH, high))] if kept else []
    inside, doubts = [[] for _ in cut], set()
    for b in kept:
        x, y = (b.x0 + b.x1) / 2 * WIDTH, (b.y0 + b.y1) / 2 * high
        home = next((i for i, (x0, y0, x1, y1) in enumerate(cut) if x0 - 3 <= x <= x1 + 3 and y0 - 3 <= y <= y1 + 3), None)
        if home is None:
            doubts.add("outside")
        else:
            inside[home].append(b)
    if any(_side_by_side([b for b in one if b.kind not in BESIDE]) for one in inside):
        doubts.add("side by side")
    if len(cut) > MOST_PIECES:
        doubts.add("many")
    if not cut:
        doubts.add("nothing")
    found = []
    for (x0, y0, x1, y1), one in zip(cut, inside):
        x0, y0, x1, y1 = max(0, x0 / WIDTH), max(0, y0 / high), min(1, x1 / WIDTH), min(1, y1 / high)
        found.append({**{k: round(v, 4) for k, v in zip("xywh", (x0, y0, x1 - x0, y1 - y0))},
                      "text": sum(b.area for b in one if b.kind in TEXT) * 2 >= sum(b.area for b in one) > 0})
    return found, sorted(doubts)


# --- comic pages ---

def _cover(corners, n=100):
    """The part of a page that these cover, as a grid."""
    grid = np.zeros((n, n), bool)
    for x0, y0, x1, y1 in corners:
        grid[int(max(0, y0) * n):int(min(1, y1) * n) + 1, int(max(0, x0) * n):int(min(1, x1) * n) + 1] = True
    return grid


def _of(blocks, kinds):
    return _cover(b[2:] for b in blocks if b.kind in kinds)


def may_be_comic(blocks):
    return _of(blocks, TEXT).mean() < LITTLE_TEXT


def is_comic(blocks, panels):
    """Whether these panels are those of a comic page, and no photos. They can be unsure ones."""
    if len(panels) < 2 or not may_be_comic(blocks):
        return False
    text, drawn = _of(blocks, TEXT), _cover((b.x, b.y, b.x + b.w, b.y + b.h) for b in panels)
    photos = _of(blocks, PICTURES).mean() >= .3
    return bool(drawn.mean() >= .3 and (not photos or len(panels) >= 5 and (text & drawn).sum() >= .05 * drawn.sum()))


def page_of(blocks, angle, width, height, look):
    """How a page is read: by its columns, by its panels, or whole, with the reason. `look` finds its panels; None if there is no model for them."""
    def whole(reason):
        return {"mode": "full", "reason": reason}
    if abs(angle) > ON_ITS_SIDE:
        return whole("on its side")
    if may_be_comic(blocks):
        if look is None:        # nobody knows whether it is a comic page, whose columns would be wrong
            return whole("little text")
        seen = look()
        if is_comic(blocks, seen.boxes):
            sure = 1 if seen.mode == "panels" else round(float(seen.sure), 3)
            return {"mode": "panels", "reason": "", "sure": sure,
                    "panels": [dict(zip("xywh", (round(float(v), 4) for v in b))) for b in order(seen.boxes, "ltr", width > height)]}
    found, doubts = pieces(blocks, width, height)
    return whole(", ".join(doubts)) if doubts else {"mode": "columns", "reason": "", "pieces": found}
