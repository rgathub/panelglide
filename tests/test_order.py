from panelglide.order import Box, order

A, B, C, D = Box(.05, .05, .4, .4), Box(.5, .05, .4, .4), Box(.05, .5, .4, .4), Box(.5, .5, .4, .4)


def test_grid_both_directions():
    assert order([D, B, C, A]) == [A, B, C, D]
    assert order([D, B, C, A], "rtl") == [B, A, D, C]


def test_tall_panel_beside_a_stack():
    tall = Box(.05, .05, .4, .85)
    assert order([D, tall, B]) == [tall, B, D]
    assert order([D, tall, B], "rtl") == [B, D, tall]


def test_slight_overlap_still_makes_rows():
    low = Box(.05, .44, .85, .4)
    assert order([low, B, A]) == [A, B, low]


def test_manga_spread_reads_right_page_first():
    boxes = [Box(.02, .05, .45, .4), Box(.02, .5, .45, .4), Box(.53, .05, .45, .4), Box(.53, .5, .45, .4)]
    l1, l2, r1, r2 = boxes
    assert order(boxes, "rtl", landscape=True) == [r1, r2, l1, l2]
    assert order(boxes, "ltr", landscape=True) == [l1, r1, l2, r2]


def test_empty():
    assert order([]) == []


def test_overlapping_neighbours_keep_column_order():
    # Tall left panel whose edge slightly overlaps two stacked panels that start higher
    tall, top, low = Box(.04, .06, .36, .42), Box(.375, .04, .56, .24), Box(.365, .275, .58, .19)
    assert order([top, low, tall]) == [tall, top, low]
    assert order([top, low, tall], "rtl") == [top, low, tall]


def test_slanted_rows_overlap():
    top, left, right, bottom = Box(0, 0, 1, .34), Box(0, .31, .5, .36), Box(.5, .3, .5, .36), Box(0, .63, 1, .37)
    assert order([bottom, right, left, top]) == [top, left, right, bottom]


def test_side_by_side_panels_with_a_large_overlap():
    left, right = Box(.04, .32, .35, .31), Box(.25, .30, .71, .34)
    assert order([right, left]) == [left, right]
    assert order([left, right], "rtl") == [right, left]


def test_inset_overlapping_two_rows_does_not_break_ordering():
    top, inset, bottom = Box(.04, .03, .92, .38), Box(.66, .27, .24, .28), Box(0, .42, 1, .58)
    assert order([bottom, inset, top]) == [top, inset, bottom]
