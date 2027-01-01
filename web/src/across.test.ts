import { expect, test } from "vitest";
import { across, down, STEP, WIDEST } from "./across";

const PAGE = { w: 1000, h: 1400 }, PLAIN = { scale: 1, x: 0.5 };
/** The tops of the page while going on until it ends. */
function steps(screen: { w: number; h: number }, hold = PLAIN, part = STEP) {
  let at = across(PAGE, screen, hold, part < 0);
  const tops = [at.y];
  for (let y = down(at, screen, part); y !== null; y = down(at, screen, part)) tops.push((at = { ...at, y }).y);
  return tops;
}

test("a page is as wide as the screen, up to a width that can be read", () => {
  expect(across(PAGE, { w: 800, h: 600 }, PLAIN)).toEqual({ w: 800, h: 1120, scale: 1, x: 0, y: 0 });
  expect(across(PAGE, { w: 1920, h: 1000 }, PLAIN)).toMatchObject({ w: WIDEST, x: (1920 - WIDEST) / 2, y: 0 });
});

test("steps go down with some overlap, end at the bottom, and back does the reverse", () => {
  expect(steps({ w: 800, h: 600 })).toEqual([0, -520]);
  expect(steps({ w: 800, h: 400 })).toEqual([0, -360, -720]);
  expect(steps({ w: 800, h: 400 }, PLAIN, -STEP)).toEqual([-720, -360, 0]);
});

test("a page that fits has one step, and is in the middle", () => {
  const phone = { w: 390, h: 844 };
  expect(steps(phone)).toEqual([(844 - 546) / 2]);
  expect(down(across(PAGE, phone, PLAIN), phone, -STEP)).toBeNull();
});

test("a zoom by hand stays, with the same part of the width", () => {
  const phone = { w: 400, h: 800 };
  expect(across(PAGE, phone, { scale: 2, x: 0.25 })).toMatchObject({ scale: 2, x: 0, y: 0 });
  expect(across(PAGE, phone, { scale: 2, x: 0.6 }).x).toBe(-280);
  expect(across(PAGE, phone, { scale: 2, x: 1 }).x).toBe(-400);      // no further than its edge
  expect(steps(phone, { scale: 2, x: 0.25 })).toEqual([0, -320]);
});

test("one that was dragged past its edge comes back", () => {
  const screen = { w: 800, h: 600 }, at = across(PAGE, screen, PLAIN);
  expect(down({ ...at, y: 200 }, screen, STEP)).toBe(-340);
  expect(down({ ...at, y: -700 }, screen, STEP)).toBeNull();
});
