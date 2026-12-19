"""Find artwork that the panel boxes leave out."""
import cv2
import numpy as np

from .detect import Detection
from .order import Box

WORK_SIZE = 800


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


def complete(rgb, found):
    """Add missed panels that stand clear of the others; otherwise show the full page."""
    if found.mode != "panels":
        return found
    boxes = without_borders(found.boxes)
    if len(boxes) < 2:
        return Detection(boxes, found.confidence, "full", "single image")
    h, w = rgb.shape[:2]
    # Thin pieces are gutter text, logos or the edge of a panel already found
    extra = [e for e in _join(leftovers(rgb, boxes)) if min(e.w * w, e.h * h) >= 0.12 * min(w, h)]
    for e in extra:
        covered = sum(max(0, min(e.x + e.w, b.x + b.w) - max(e.x, b.x)) *
                      max(0, min(e.y + e.h, b.y + b.h) - max(e.y, b.y)) for b in boxes)
        if covered > 0.08 * e.w * e.h:
            return Detection(boxes, found.confidence, "full", "art outside the panels")
    return Detection(boxes + extra, found.confidence, "panels", "added missed panel" if extra else found.reason)
