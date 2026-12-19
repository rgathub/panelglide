/** Changing panel boxes. All in fractions of the page. */
import type { Box } from "../types";

export type Point = { x: number; y: number };
/** Which sides a handle moves: -1 left or top, 1 right or bottom, 0 neither. */
export type Handle = { x: -1 | 0 | 1; y: -1 | 0 | 1 };
export const HANDLES: Handle[] = ([-1, 0, 1] as const).flatMap((y) => ([-1, 0, 1] as const).map((x) => ({ x, y }))).filter((h) => h.x || h.y);
export const LEAST = 0.02;

const within = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));
const round = (value: number) => Math.round(value * 1e4) / 1e4;

/** Four decimals are finer than a pixel. Rounding must not push the box off the page. */
function tidy({ x, y, w, h }: Box): Box {
  x = round(x); y = round(y);
  return { x, y, w: round(Math.min(w, 1 - x)), h: round(Math.min(h, 1 - y)) };
}

export const move = (b: Box, by: Point): Box => tidy({ ...b, x: within(b.x + by.x, 0, 1 - b.w), y: within(b.y + by.y, 0, 1 - b.h) });

export function resize(b: Box, handle: Handle, by: Point): Box {
  const side = (start: number, length: number, which: -1 | 0 | 1, d: number): [number, number] => {
    const end = start + length;
    if (which < 0) { const s = within(start + d, 0, Math.max(0, end - LEAST)); return [s, end - s]; }
    return which > 0 ? [start, within(end + d, Math.min(1, start + LEAST), 1) - start] : [start, length];
  };
  const [x, w] = side(b.x, b.w, handle.x, by.x), [y, h] = side(b.y, b.h, handle.y, by.y);
  return tidy({ x, y, w, h });
}

/** The box between two corners, or null when it is too small to be meant. */
export function draw(a: Point, b: Point): Box | null {
  const [x0, x1] = [a.x, b.x].map((v) => within(v, 0, 1)).sort((p, q) => p - q) as [number, number];
  const [y0, y1] = [a.y, b.y].map((v) => within(v, 0, 1)).sort((p, q) => p - q) as [number, number];
  return x1 - x0 < LEAST || y1 - y0 < LEAST ? null : tidy({ x: x0, y: y0, w: x1 - x0, h: y1 - y0 });
}

/** The server takes nothing thinner than this, but slivers are sometimes found. */
const SLIVER = 0.01;
export function widen(b: Box): Box {
  const w = Math.max(b.w, SLIVER), h = Math.max(b.h, SLIVER);
  return w === b.w && h === b.h ? b : tidy({ x: Math.min(b.x, 1 - w), y: Math.min(b.y, 1 - h), w, h });
}

/** How far a handle can be touched towards the inside of its box, so that the middle stays free to move it. */
export const inward = (side: number) => within(side / 4 - 7, 0, 14);

/** The boxes in the order they were tapped; the ones not tapped follow in their old order. */
export const renumber = (boxes: Box[], tapped: number[]) =>
  [...tapped, ...[...boxes.keys()].filter((i) => !tapped.includes(i))].map((i) => boxes[i]!);
