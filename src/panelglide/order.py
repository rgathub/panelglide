"""Reading order for panel boxes."""
from typing import NamedTuple


class Box(NamedTuple):
    """Fractions of the page."""
    x: float
    y: float
    w: float
    h: float


def _groups(boxes, axis, tolerance):
    """Split boxes wherever a straight line passes between them along an axis."""
    size = axis + 2
    ordered = sorted(boxes, key=lambda b: b[axis])
    groups, end = [[ordered[0]]], ordered[0][axis] + ordered[0][size]
    for b in ordered[1:]:
        if b[axis] >= end - min(tolerance, b[size] * 0.25):
            groups.append([b])
        else:
            groups[-1].append(b)
        end = max(end, b[axis] + b[size])
    return groups


def _before(a, b, rtl):
    """Panels level with each other read sideways, others downwards."""
    level = min(a.y + a.h, b.y + b.h) - max(a.y, b.y) > 0.5 * min(a.h, b.h)
    ax, ay, bx, by = a.x + a.w / 2, a.y + a.h / 2, b.x + b.w / 2, b.y + b.h / 2
    if level and ax != bx:
        return ax > bx if rtl else ax < bx
    return ay < by


def _tangled(boxes, rtl):
    """Order panels that no straight line separates."""
    left, result = sorted(boxes, key=lambda b: b.y + b.h / 2), []
    while left:
        # If the rules go round in a circle, take the highest remaining panel
        pick = next((a for a in left if not any(_before(b, a, rtl) for b in left if b is not a)), left[0])
        left = [b for b in left if b is not pick]
        result.append(pick)
    return result


def _read(boxes, rtl, tolerance=0.02):
    if len(boxes) < 2:
        return list(boxes)
    # Prefer clean cuts; accept more overlap only when nothing cleaner divides the page
    for allowed in (tolerance, 2 * tolerance, 4 * tolerance):
        rows = _groups(boxes, 1, allowed)
        if len(rows) > 1:
            return [b for row in rows for b in _read(row, rtl, tolerance)]
        columns = _groups(boxes, 0, allowed)
        if len(columns) > 1:
            if rtl:
                columns.reverse()
            return [b for column in columns for b in _read(column, rtl, tolerance)]
    return _tangled(boxes, rtl)


def order(boxes, direction="ltr", landscape=False):
    rtl = direction == "rtl"
    boxes = [Box(*b) for b in boxes]
    if rtl and landscape:
        right = [b for b in boxes if b.x >= 0.48]
        left = [b for b in boxes if b.x + b.w <= 0.52]
        if right and left and len(right) + len(left) == len(boxes):
            return _read(right, rtl) + _read(left, rtl)
    return _read(boxes, rtl)
