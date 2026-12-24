"""Classic panel detection: find what the gutters separate."""
from dataclasses import dataclass, field

import cv2
import numpy as np

from .order import Box

WORK_SIZE = 1200
MIN_CONFIDENCE = 0.6


@dataclass
class Detection:
    boxes: list = field(default_factory=list)
    confidence: float = 0.0
    mode: str = "full"
    reason: str = ""
    sure: float = 0.0       # on a page shown whole: how sure the finder is of these boxes, if they could serve as its panels
    seen: tuple = ()        # for each model, the boxes it found with their scores, also those it doubts


def _split(content, x0, y0, x1, y1, gap, depth=0):
    """Cut a region along clear straight gutters. `content` is 1 where there is ink."""
    region = content[y0:y1, x0:x1]
    ys, xs = np.flatnonzero(region.any(1)), np.flatnonzero(region.any(0))
    if not len(ys):
        return []
    x0, x1, y0, y1 = x0 + xs[0], x0 + xs[-1] + 1, y0 + ys[0], y0 + ys[-1] + 1
    region = content[y0:y1, x0:x1]
    if depth < 8:
        for axis in (1, 0):
            # A speech balloon may cross a gutter, so allow some ink
            clear = region.mean(axis) <= 0.12
            edges = np.flatnonzero(np.diff(np.r_[0, clear.astype(np.int8), 0]))
            cuts = [(a, b) for a, b in edges.reshape(-1, 2) if b - a >= gap and a > 0 and b < len(clear)]
            if cuts:
                starts = [0] + [b for _, b in cuts]
                ends = [a for a, _ in cuts] + [len(clear)]
                parts = []
                for a, b in zip(starts, ends):
                    box = (x0, y0 + a, x1, y0 + b) if axis == 1 else (x0 + a, y0, x0 + b, y1)
                    parts += _split(content, *box, gap, depth + 1)
                return parts
    return [(x0, y0, x1, y1)]


def _candidates(gray, dark):
    h, w = gray.shape
    paper = (gray <= 28) if dark else (gray >= 228)
    # Gutters are paper connected to the page edge; paper inside a panel is art
    padded = np.pad(paper.astype(np.uint8), 1, constant_values=1)
    _, labels = cv2.connectedComponents(padded, connectivity=4)
    outside = (labels == labels[0, 0])[1:-1, 1:-1]
    content = (~outside).astype(np.uint8)
    # Remove specks and thin lines that bridge gutters
    k = max(3, round(min(h, w) * 0.004)) | 1
    content = cv2.morphologyEx(content, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))

    boxes = []
    count, labels, stats, _ = cv2.connectedComponentsWithStats(content, connectivity=4)
    gap = max(3, round(min(h, w) * 0.004))
    for i in range(1, count):
        x, y, bw, bh, area = stats[i]
        if bw * bh < 0.002 * w * h:
            continue
        only = (labels[y:y + bh, x:x + bw] == i).astype(np.uint8)
        for a, b, c, d in _split(only, 0, 0, bw, bh, gap):
            boxes.append((x + a, y + b, x + c, y + d, float(only[b:d, a:c].mean())))
    return boxes


def _area(b):
    return (b[2] - b[0]) * (b[3] - b[1])


def _overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def _clean(boxes, page):
    """Absorb boxes lying inside others, then drop page numbers and stray marks."""
    kept = []
    for b in sorted(boxes, key=_area, reverse=True):
        for i, k in enumerate(kept):
            if _overlap(b, k) > 0.6 * _area(b):
                kept[i] = (min(b[0], k[0]), min(b[1], k[1]), max(b[2], k[2]), max(b[3], k[3]), k[4])
                break
        else:
            kept.append(b)
    return [b for b in kept if _area(b) >= 0.012 * page], [b for b in kept if _area(b) < 0.012 * page]


def _score(boxes, small, page):
    if not boxes:
        return 0.0, "no panels"
    if len(boxes) == 1:
        return 0.0, "single image"
    total = sum(map(_area, boxes))
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    coverage = total / ((x1 - x0) * (y1 - y0))
    overlap = sum(_overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:]) / total
    fill = sum(b[4] * _area(b) for b in boxes) / total
    parts = {
        "gaps between panels": np.interp(coverage, [0.55, 0.85], [0, 1]),
        "overlapping panels": np.interp(overlap, [0.01, 0.12], [1, 0]),
        "ragged panels": np.interp(fill, [0.6, 0.9], [0, 1]),
        "covers little of the page": np.interp(total / page, [0.2, 0.45], [0, 1]),
        "stray pieces": np.interp(sum(map(_area, small)) / total, [0.02, 0.08], [1, 0]),
        "too many panels": np.interp(len(boxes), [14, 24], [1, 0]),
    }
    worst = min(parts, key=parts.get)
    return float(parts[worst]), worst


def detect(rgb):
    h, w = rgb.shape[:2]
    scale = min(1.0, WORK_SIZE / max(h, w))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gh, gw = gray.shape
    best = Detection(reason="no panels")
    for dark in (False, True):
        boxes, small = _clean(_candidates(gray, dark), gh * gw)
        confidence, reason = _score(boxes, small, gh * gw)
        if confidence > best.confidence or not best.boxes:
            found = [Box(a / gw, b / gh, (c - a) / gw, (d - b) / gh) for a, b, c, d, _ in boxes]
            best = Detection(found, confidence, "full", reason)
    if best.confidence >= MIN_CONFIDENCE:
        best.mode = "panels"
    return best
