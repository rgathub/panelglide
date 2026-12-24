"""Find artwork that the panel boxes leave out."""
import cv2
import numpy as np

from .detect import Detection
from .order import Box

WORK_SIZE = 800
THIN = 0.12         # of the page's shorter side
LEAST_SURE = 0.7    # a library can ask for this much or more
SURE_OF_ART = 0.85  # art outside the panels is left out only from here


def _is_border(b):
    """Decorative strips run down the side of a page, outside the panels."""
    return b.w < 0.14 and b.h > 0.6 and (b.x < 0.03 or b.x + b.w > 0.97)


def without_borders(boxes):
    strips = [b for b in boxes if _is_border(b)]
    sides = {b.x + b.w / 2 < 0.5 for b in strips}
    # A lone tall strip may be a real panel; a matching pair is decoration
    return [b for b in boxes if b not in strips] if len(sides) == 2 else list(boxes)


def leftovers(rgb, boxes):
    """Boxes around sizeable artwork that lies outside every panel."""
    scale = min(1.0, WORK_SIZE / max(rgb.shape[:2]))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    h, w = gray.shape
    unit = max(3, round(min(h, w) * 0.01)) | 1
    edges = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 40
    for b in boxes:
        x0, y0 = int(b.x * w) - unit, int(b.y * h) - unit
        x1, y1 = int((b.x + b.w) * w) + unit, int((b.y + b.h) * h) + unit
        edges[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
    # Join nearby marks such as the letters of a caption, then drop thin lines
    busy = cv2.morphologyEx(edges.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3 * unit, 3 * unit), np.uint8))
    busy = cv2.morphologyEx(busy, cv2.MORPH_OPEN, np.ones((unit, unit), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(busy)
    found = []
    for x, y, bw, bh, area in stats[1:count]:
        box = Box(x / w, y / h, bw / w, bh / h)
        if area >= 0.008 * w * h and not _is_border(box):
            found.append(box)
    return found


def _join(boxes, gap=0.05):
    """Merge pieces of one borderless panel, such as a caption above a figure."""
    boxes = list(boxes)
    merged = True
    while merged:
        merged = False
        for i, a in enumerate(boxes):
            for j in range(i + 1, len(boxes)):
                b = boxes[j]
                if (min(a.x + a.w, b.x + b.w) - max(a.x, b.x) > -gap
                        and min(a.y + a.h, b.y + b.h) - max(a.y, b.y) > -gap):
                    x, y = min(a.x, b.x), min(a.y, b.y)
                    boxes[i] = Box(x, y, max(a.x + a.w, b.x + b.w) - x, max(a.y + a.h, b.y + b.h) - y)
                    del boxes[j]
                    merged = True
                    break
            if merged:
                break
    return boxes


def _covered(boxes):
    """The share of the page that lies in the boxes."""
    page = np.zeros((200, 200), bool)
    for b in boxes:
        page[int(b.y * 200):int((b.y + b.h) * 200), int(b.x * 200):int((b.x + b.w) * 200)] = True
    return page.mean()


def _apart(boxes):
    """Whether no two boxes share a good part of the smaller, unless one lies in the other as an inset does."""
    for i, a in enumerate(boxes):
        for b in boxes[:i]:
            shared = (max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x)) *
                      max(0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y)) / min(a.w * a.h, b.w * b.h))
            if 0.1 < shared < 0.97:
                return False
    return True


def _could_split(rgb, found):
    """A page shown whole because the models are unsure. Says how sure the first one is only if its boxes make a tidy page."""
    whole = Detection(found.boxes, found.confidence, "full", found.reason)
    if found.sure < LEAST_SURE or not _apart(found.boxes) or _covered(found.boxes) < 0.6:
        return whole
    if any(b.w < 0.14 and b.h > 0.3 and (b.x < 0.03 or b.x + b.w > 0.97) for b in found.boxes):    # the edge of the page
        return whole
    h, w = rgb.shape[:2]
    if any(min(e.w * w, e.h * h) < THIN * min(w, h) for e in _join(leftovers(rgb, found.boxes))):   # cut off or missed
        return whole
    split = complete(rgb, Detection(found.boxes, found.confidence, "panels"))
    return Detection(split.boxes, found.confidence, "full", found.reason, found.sure) if split.mode == "panels" else whole


def complete(rgb, found):
    """Add missed panels that stand clear of the others; otherwise show the full page."""
    if found.mode != "panels":
        return _could_split(rgb, found) if found.sure else found
    boxes = without_borders(found.boxes)
    if len(boxes) < 2:
        return Detection(boxes, found.confidence, "full", "single image")
    h, w = rgb.shape[:2]
    # Thin pieces are gutter text, logos or the edge of a panel already found
    extra = [e for e in _join(leftovers(rgb, boxes)) if min(e.w * w, e.h * h) >= THIN * min(w, h)]
    clear = []
    for e in extra:
        covered = sum(max(0, min(e.x + e.w, b.x + b.w) - max(e.x, b.x)) *
                      max(0, min(e.y + e.h, b.y + b.h) - max(e.y, b.y)) for b in boxes)
        if covered > 0.08 * e.w * e.h:
            continue
        clear.append(e)
    if len(clear) < len(extra):
        # Small insets on a large picture are not its panels
        sure = found.confidence if found.confidence >= SURE_OF_ART and _covered(boxes) >= 0.4 else 0.0
        return Detection(boxes, found.confidence, "full", "art outside the panels", sure)
    return Detection(boxes + extra, found.confidence, "panels", "added missed panel" if extra else found.reason)
