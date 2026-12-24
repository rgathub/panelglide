import { expect, test } from "vitest";
import { panelNear, back, count, frame, imageWidth, next, open } from "./steps";
import type { Page } from "./types";

const box = { x: 0, y: 0, w: 0.5, h: 0.5 };
const panels = (n: number): Page => ({ name: "p", width: 1000, height: 1500, mode: "panels", panels: Array(n).fill(box) });
const full: Page = { name: "f", width: 1000, height: 1500, mode: "full", panels: [box] };
const unknown: Page = { name: "u" };
const pages = [panels(2), full, unknown, panels(3)];
const at = (page: number, panel = 0) => ({ page, panel });

test("steps through panels, then to the first panel of the next page", () => {
  expect(next(pages, at(0), "panels")).toEqual(at(0, 1));
  expect(next(pages, at(0, 1), "panels")).toEqual(at(1));
});
test("back from the first panel goes to the last panel of the page before", () => {
  expect(back(pages, at(3, 2), "panels")).toEqual(at(3, 1));
  expect(back([panels(2), panels(1)], at(1), "panels")).toEqual(at(0, 1));
});
test("full pages and pages without data are one step", () => {
  expect(pages.map((p) => count(p, "panels"))).toEqual([2, 1, 1, 3]);
  expect(count(panels(0), "panels")).toBe(1);
  expect(next(pages, at(1), "panels")).toEqual(at(2));
  expect(next(pages, at(2), "panels")).toEqual(at(3));
});
test("the last step gives end; back at the start stays", () => {
  expect(next(pages, at(3, 2), "panels")).toBe("end");
  expect(next(pages, at(3), "full")).toBe("end");
  expect(back(pages, at(0), "panels")).toEqual(at(0));
  expect(back(pages, at(0, 1), "full")).toEqual(at(0, 1));
});
test("a saved panel or page that is gone", () => {
  expect(open(pages, at(3, 2), false)).toEqual(at(3, 2));
  expect(open(pages, at(3, 9), false)).toEqual(at(3));
  expect(open(pages, at(1, 1), false)).toEqual(at(1));
  expect(open(pages, at(40, 1), false)).toEqual(at(3));
  expect(open(pages, null, false)).toEqual(at(0));
});
test("a comic with no data yet keeps the saved page", () => expect(open([unknown, unknown], at(1, 2), false)).toEqual(at(1)));
test("a finished comic opens at the start", () => expect(open(pages, at(3, 2), true)).toEqual(at(0)));
test("full-page view goes page by page, and keeps the panel until the page changes", () => {
  expect(next(pages, at(0, 1), "full")).toEqual(at(1));
  expect(back(pages, at(1), "full")).toEqual(at(0));
});

const screen = { w: 1000, h: 600 };
test("without a box the whole page is centred", () => {
  expect(frame({ w: 1000, h: 1500 }, null, screen)).toEqual({ w: 400, h: 600, scale: 1, x: 300, y: 0 });
});
test("a box is centred and fills 95% by 93% of the screen", () => {
  const f = frame({ w: 1000, h: 1500 }, { x: 0, y: 0, w: 1, h: 0.5 }, screen);
  expect(f.scale).toBeCloseTo((600 * 0.93) / 300);
  expect(f.x + f.scale * 200).toBeCloseTo(500);   // middle of the box across
  expect(f.y + f.scale * 150).toBeCloseTo(300);   // and down
});
test("never enlarges past 5 times the fitted page", () => {
  expect(frame({ w: 1000, h: 1500 }, { x: 0.5, y: 0.5, w: 0.01, h: 0.01 }, screen).scale).toBe(5);
});
test("the image width is the smallest at least as sharp as the screen, up to 3200", () => {
  expect([300, 400, 401, 1000, 2500, 9000].map((w) => imageWidth(w, 1))).toEqual([400, 400, 800, 1200, 3200, 3200]);
  expect(imageWidth(500, 2)).toBe(1200);
});

test("the whole page can come after its last panel, both ways", () => {
  expect(pages.map((p) => count(p, "panels", true))).toEqual([3, 1, 1, 4]);
  expect(next(pages, at(0, 1), "panels", true)).toEqual(at(0, 2));
  expect(next(pages, at(0, 2), "panels", true)).toEqual(at(1));
  expect(next(pages, at(1), "panels", true)).toEqual(at(2));
  expect(next(pages, at(3, 2), "panels", true)).toEqual(at(3, 3));
  expect(next(pages, at(3, 3), "panels", true)).toBe("end");
  expect(back([panels(2), full], at(1), "panels", true)).toEqual(at(0, 2));
  expect(back(pages, at(0, 2), "panels", true)).toEqual(at(0, 1));
  expect(next(pages, at(0, 1), "full", true)).toEqual(at(1));
});
test("opens at the whole page, or at the last panel once that is switched off", () => {
  expect(open(pages, at(0, 2), false, true)).toEqual(at(0, 2));
  expect(open(pages, at(0, 2), false)).toEqual(at(0, 1));
  expect(open(pages, at(0, 5), false, true)).toEqual(at(0, 2));     // there were more panels
});
test("a tap finds the panel under it, or the nearest", () => {
  const boxes = [{ x: 0, y: 0, w: .3, h: 1 }, { x: .35, y: 0, w: .3, h: 1 }, { x: .7, y: 0, w: .3, h: 1 }, { x: .4, y: .4, w: .1, h: .1 }];
  expect(panelNear(boxes, .1, .5)).toBe(0);
  expect(panelNear(boxes, .68, .5)).toBe(2);
  expect(panelNear(boxes, .45, .45)).toBe(3);
  expect(panelNear([], .5, .5)).toBe(0);
});
