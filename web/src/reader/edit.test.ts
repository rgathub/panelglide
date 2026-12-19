import { expect, test } from "vitest";
import { draw, HANDLES, inward, move, renumber, resize, widen } from "./edit";

const box = { x: 0.2, y: 0.2, w: 0.4, h: 0.4 };
test("a moved box stays on the page and keeps its size", () => {
  expect(move(box, { x: 0.1, y: -0.05 })).toEqual({ x: 0.3, y: 0.15, w: 0.4, h: 0.4 });
  expect(move(box, { x: 5, y: -5 })).toEqual({ x: 0.6, y: 0, w: 0.4, h: 0.4 });
});
test("each handle moves only its own sides", () => {
  expect(HANDLES.length).toBe(8);
  expect(resize(box, { x: -1, y: 0 }, { x: 0.1, y: 0.3 })).toEqual({ x: 0.3, y: 0.2, w: 0.3, h: 0.4 });
  expect(resize(box, { x: 1, y: 1 }, { x: 9, y: 0.1 })).toEqual({ x: 0.2, y: 0.2, w: 0.8, h: 0.5 });
  expect(resize(box, { x: -1, y: -1 }, { x: -9, y: -9 })).toEqual({ x: 0, y: 0, w: 0.6, h: 0.6 });
});
test("a box never turns inside out", () => {
  expect(resize(box, { x: -1, y: 0 }, { x: 5, y: 0 })).toEqual({ x: 0.58, y: 0.2, w: 0.02, h: 0.4 });
  expect(resize(box, { x: 0, y: 1 }, { x: 0, y: -5 })).toEqual({ x: 0.2, y: 0.2, w: 0.4, h: 0.02 });
});
test("drawing works in every direction, ends at the page edge, and ignores a twitch", () => {
  expect(draw({ x: 0.5, y: 0.6 }, { x: 0.1, y: 0.2 })).toEqual({ x: 0.1, y: 0.2, w: 0.4, h: 0.4 });
  expect(draw({ x: 0.5, y: 0.5 }, { x: 2, y: 3 })).toEqual({ x: 0.5, y: 0.5, w: 0.5, h: 0.5 });
  expect(draw({ x: 0.5, y: 0.5 }, { x: 0.51, y: 0.9 })).toBe(null);
});
test("rounding never leaves the page or goes under the server's least size", () => {
  for (let i = 0; i < 500; i++) {
    const b = draw({ x: Math.random(), y: Math.random() }, { x: 1, y: 1 });
    if (b) for (const r of [b, move(b, { x: 1, y: 1 }), resize(b, { x: -1, y: -1 }, { x: 1, y: 1 })]) {
      expect(r.x + r.w).toBeLessThanOrEqual(1.0001);
      expect(r.y + r.h).toBeLessThanOrEqual(1.0001);
      expect(Math.min(r.w, r.h)).toBeGreaterThanOrEqual(0.01);
    }
  }
});
test("renumbering keeps the boxes that were not tapped", () => {
  const boxes = [0.1, 0.2, 0.3, 0.4].map((x) => ({ ...box, x }));
  expect(renumber(boxes, [2, 0]).map((b) => b.x)).toEqual([0.3, 0.1, 0.2, 0.4]);
});
test("slivers are widened to what the server takes, others stay as they are", () => {
  expect(widen({ x: 0.998, y: 0.1, w: 0.002, h: 0.5 })).toEqual({ x: 0.99, y: 0.1, w: 0.01, h: 0.5 });
  expect(widen(box)).toBe(box);
});
test("handles leave the middle of a small box free", () => {
  expect([400, 40, 20].map(inward)).toEqual([14, 3, 0]);
});
