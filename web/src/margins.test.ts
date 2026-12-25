import { expect, test } from "vitest";
import { inside, margins } from "./margins";

type Rgb = [number, number, number];
/** A page of one color with a black picture in it, 100 by 200. */
function page(edge: Rgb, [x0, y0, x1, y1]: [number, number, number, number], spots: [number, number][] = [], noise = 0) {
  const data = new Uint8ClampedArray(100 * 200 * 4);
  for (let y = 0; y < 200; y++) for (let x = 0; x < 100; x++) {
    const art = (x >= x0 && x < x1 && y >= y0 && y < y1) || spots.some(([a, b]) => a === x && b === y);
    data.set([...(art ? [0, 0, 0] : edge.map((c) => c - ((x * 7 + y * 3) % 5) * noise)), 255], (y * 100 + x) * 4);
  }
  return margins(data, 100, 200);
}

test("finds even margins of any color, and leaves a line of them", () => {
  expect(page([255, 255, 255], [10, 20, 90, 180])).toEqual({ x: .09, y: .095, w: .82, h: .81 });
  expect(page([240, 220, 180], [10, 20, 90, 180], [], 2)).toEqual({ x: .09, y: .095, w: .82, h: .81 });
});
test("each side is on its own", () => {
  expect(page([255, 255, 255], [0, 0, 90, 200])).toEqual({ x: 0, y: 0, w: .91, h: 1 });
});
test("cuts no more than a fifth from a side", () => {
  expect(page([255, 255, 255], [40, 90, 60, 110])).toEqual({ x: .2, y: .2, w: .6, h: .6 });
});
test("stops at a page number in the margin", () => {
  expect(page([255, 255, 255], [10, 20, 90, 180], [[50, 195], [51, 195]])!.h).toBeCloseTo(.89);
  expect(page([255, 255, 255], [0, 0, 100, 180], [[50, 199]])).toBeNull();
});
test("leaves pages alone that have no margins, or nothing at all", () => {
  expect(page([255, 255, 255], [0, 0, 100, 200])).toBeNull();
  expect(page([255, 255, 255], [0, 0, 0, 0])).toBeNull();
});
test("panels keep their place on what is left of a page", () => {
  expect(inside({ x: .2, y: .3, w: .4, h: .2 }, { x: .1, y: .1, w: .8, h: .8 })).toEqual({ x: expect.closeTo(.125), y: expect.closeTo(.25), w: expect.closeTo(.5), h: expect.closeTo(.25) });
  const box = { x: 0, y: 0, w: 1, h: 1 };
  expect(inside(box, null)).toBe(box);
});
