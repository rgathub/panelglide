import { expect, test } from "vitest";
import { isStrips, near, pageAt, panelAt, rows } from "./scrolling";

const strip = { w: 900, h: 280 }, sunday = { w: 900, h: 610 }, page = { w: 1000, h: 1500 }, long = { w: 800, h: 4000 };
const some = (n: number, size: { w: number; h: number }) => Array.from({ length: n }, () => size);

test("a comic is strips when more than half its known pages are twice as wide as high", () => {
  expect(isStrips([...some(6, strip), sunday])).toBe(true);
  expect(isStrips(some(9, page))).toBe(false);
  expect(isStrips(some(9, sunday))).toBe(false);
  expect(isStrips([strip, page])).toBe(false);
  expect(isStrips([strip, strip, page, undefined, undefined, undefined])).toBe(true);
  expect(isStrips([undefined, undefined])).toBe(false);
  expect(isStrips([])).toBe(false);
});
test("pages come below each other with a gap", () => {
  const [a, b] = rows([strip, page], 450);
  expect([a!.height, b!.height]).toEqual([140, 675]);
  expect(b!.top - a!.top).toBe(140 + 12);
  expect(a!.top).toBeGreaterThan(0);
});
test("no gap between long pages, which were cut from one picture", () => {
  const [a, b, c] = rows([long, long, page], 400);
  expect(b!.top - a!.top).toBe(2000);
  expect(c!.top - b!.top).toBe(2012);
});
test("a page of unknown size is taken to be like the known ones", () => {
  expect(rows([undefined, strip], 900)[0]!.height).toBe(280);
  expect(rows([undefined], 900)[0]!.height).toBeGreaterThan(0);
});
test("every page is the one at its own top", () => {
  for (const size of [strip, sunday, page, long]) {
    for (const high of [390, 900]) {
      const all = rows([...some(4, size), strip, ...some(3, size)], 390);
      all.forEach((r, i) => expect(pageAt(all, r.top, high)).toBe(i));
    }
  }
});
test("the page is the first with its middle on the screen, or the one that covers it", () => {
  const strips = rows(some(9, strip), 900);
  expect(pageAt(strips, strips[2]!.top + 139, 900)).toBe(2);
  expect(pageAt(strips, strips[2]!.top + 141, 900)).toBe(3);
  const pages = rows(some(3, long), 800);
  expect(pageAt(pages, pages[1]!.top + 3000, 900)).toBe(1);
  expect(pageAt(pages, pages[1]!.top + 3900, 900)).toBe(2);
  expect(pageAt(pages, 1e6, 900)).toBe(2);
});
test("on a page higher than the screen, the panel is the last that began", () => {
  const boxes = [0, .25, .5].map((y) => ({ x: 0, y, w: 1, h: .2 })), row = { top: 100, height: 4000 };
  expect(panelAt(row, boxes, 100, 900)).toBe(0);
  expect(panelAt(row, boxes, 1100, 900)).toBe(1);
  expect(panelAt(row, boxes, 3000, 900)).toBe(2);
  expect(panelAt(row, [], 3000, 900)).toBe(0);
  expect(panelAt({ top: 100, height: 300 }, boxes, 300, 900)).toBe(0);
});
test("only pages near the screen are loaded", () => {
  const all = rows(some(366, strip), 900), [from, to] = near(all, all[100]!.top, 900);
  expect(from).toBeLessThan(100);
  expect(to).toBeGreaterThan(103);
  expect(to - from).toBeLessThan(20);
  expect(near(all, 0, 900)[0]).toBe(0);
  expect(near(all, 1e6, 900)[1]).toBe(365);
});
