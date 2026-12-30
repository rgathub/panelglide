import { expect, test } from "vitest";
import { stay } from "./auto";
import type { Page } from "./types";

const small = { x: 0, y: 0, w: .25, h: .2 }, large = { x: 0, y: .2, w: 1, h: .8 };
const page: Page = { name: "p", width: 1000, height: 1500, mode: "panels", panels: [small, large] };
const splash: Page = { name: "s", width: 1000, height: 1500, mode: "full", panels: [] };
const of = (shown: (Page | undefined)[], panel = 0, view: "panels" | "full" = "panels", speed = 1) => stay(shown, panel, view, speed);

test("a large panel stays longer than a small one, within limits", () => {
  expect(of([page])).toBeLessThan(of([page], 1));
  expect(of([page])).toBeGreaterThan(2.5);
  expect(of([splash])).toBe(11.5);
});
test("the whole page after its panels is short, as it was read", () => expect(of([page], 2)).toBe(4));
test("a whole page takes as long as its panels, and two pages as long as both", () => {
  expect(of([page], 0, "full")).toBeCloseTo(of([page]) + of([page], 1));
  expect(of([page, splash], 0, "full")).toBeCloseTo(of([page], 0, "full") + 11.5);
});
test("a page that is not known yet counts as a whole one", () => {
  expect(of([undefined])).toBe(11.5);
  expect(of([undefined], 0, "full")).toBe(11.5);
});
test("a speed that cannot be used never makes it race", () => {
  for (const wrong of [0, -1, NaN, "fast" as unknown as number]) expect(of([page], 1, "panels", wrong)).toBeGreaterThan(1);
  expect(of([page], 1, "panels", 1000)).toBeCloseTo(of([page], 1) / 3);
});
test("twice the speed is half the time", () => expect(of([page], 1, "panels", 2)).toBeCloseTo(of([page], 1) / 2));
