/** Pages below each other: where each one is, and which one is being read. */
import type { Size } from "./steps";
import type { Box } from "./types";

/** Pages are as wide as the screen, up to this many pixels. */
export const WIDEST = 1000;
/** A page that is gone to starts this far down, where the controls do not cover it. */
export const LEAD = 72;
const GAP = 12, AROUND = 2;

export type Row = { top: number; height: number };

/** Comic strips: most pages, of those whose size is known, are at least twice as wide as high. */
export function isStrips(sizes: (Size | undefined)[]) {
  const known = sizes.filter((s) => !!s);
  return known.filter((s) => s.w >= 2 * s.h).length * 2 > known.length;
}

/** Long pages were cut from one picture, so nothing goes between them. */
const long = (s: Size | undefined) => !!s && s.h > 2 * s.w;

export function rows(sizes: (Size | undefined)[], width: number): Row[] {
  const like = sizes.find((s) => !!s) ?? { w: 2, h: 3 };
  let top = LEAD;
  return sizes.map((size, i) => {
    const { w, h } = size ?? like, row = { top, height: (width * h) / w };
    top += row.height + (long(size) && long(sizes[i + 1]) ? 0 : GAP);
    return row;
  });
}

/** The first row that ends below this. */
function rowAt(all: Row[], at: number) {
  const found = all.findIndex((r) => r.top + r.height > at);
  return found < 0 ? all.length - 1 : found;
}

/** The first page with its middle on the screen, or the one that covers it. */
export function pageAt(all: Row[], top: number, high: number) {
  const first = all.findIndex((r) => r.top + r.height / 2 >= top);
  return first >= 0 && all[first]!.top + all[first]!.height / 2 <= top + high ? first : rowAt(all, top + high / 2);
}

/** On a page higher than the screen, the last panel that began above the top. */
export const panelAt = (row: Row, panels: Box[], top: number, high: number) =>
  row.height <= high ? 0 : Math.max(0, panels.findLastIndex((b) => row.top + b.y * row.height <= top + 2));

/** The first and the last page to have pictures for. */
export const near = (all: Row[], top: number, high: number): [number, number] =>
  [rowAt(all, top - AROUND * high), rowAt(all, top + (1 + AROUND) * high)];
