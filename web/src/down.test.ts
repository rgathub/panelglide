import { describe, expect, test } from "vitest";
import { again, clearOf, guided, ROOM, route, WIDEST_COLUMN } from "./down";
import { back, frame, MAX_SCALE, next, type Size } from "./steps";
import type { Box, Page, Piece } from "./types";

const PAGE = { w: 1000, h: 1400 }, PHONE = { w: 390, h: 844 }, TURNED = { w: 844, h: 390 }, DESK = { w: 1440, h: 860 };
const LEFT: Piece = { x: .08, y: .1, w: .4, h: .8, text: true }, RIGHT: Piece = { x: .52, y: .1, w: .4, h: .8, text: true };
/** Of the screen: left, right, top and bottom of a box. */
const shown = (page: Size, box: Box, screen: Size) => {
  const f = frame(page, box, screen), w = f.w * f.scale, h = f.h * f.scale;
  return { left: f.x + box.x * w, right: f.x + (box.x + box.w) * w, top: f.y + box.y * h, bottom: f.y + (box.y + box.h) * h };
};

describe("two columns", () => {
  test.each([["a phone", PHONE], ["a phone on its side", TURNED], ["a desktop", DESK]])("are gone down without a gap on %s", (_, screen) => {
    const steps = route(PAGE, [LEFT, RIGHT], screen);
    for (const piece of [LEFT, RIGHT]) {
      const mine = steps.filter((s) => s.x === piece.x);
      expect(mine.length).toBeGreaterThan(1);
      expect(mine[0]!.y).toBe(piece.y);
      expect(mine.at(-1)!.y + mine.at(-1)!.h).toBeCloseTo(piece.y + piece.h);
      mine.slice(1).forEach((s, i) => {
        const before = mine[i]!, seen = (before.y + before.h - s.y) / s.h;
        expect(seen).toBeGreaterThan(.099);
        expect(s.y - before.y).toBeCloseTo(mine[1]!.y - mine[0]!.y);
      });
      for (const s of mine) {
        const on = shown(PAGE, s, screen);
        expect(on.left).toBeGreaterThanOrEqual(0);
        expect(on.right).toBeLessThanOrEqual(screen.w);
        expect(on.top).toBeGreaterThanOrEqual(0);
        expect(on.bottom).toBeLessThanOrEqual(screen.h);
      }
    }
    expect(steps.map((s) => s.x)).toEqual([...steps.map((s) => s.x)].sort());     // all of the left one first
  });

  test("fill a phone, and are no wider than is good to read on a desktop", () => {
    const wide = (screen: Size) => { const on = shown(PAGE, route(PAGE, [LEFT], screen)[0]!, screen); return on.right - on.left; };
    expect(wide(PHONE)).toBeCloseTo(390 * ROOM.w);
    expect(wide(DESK)).toBeCloseTo(WIDEST_COLUMN);
  });
});

test("no step moves by hardly anything", () => {
  for (const screen of [PHONE, TURNED, DESK]) for (let h = .05; h <= .95; h += .005) {
    const steps = route(PAGE, [{ ...LEFT, y: .02, h }], screen);
    steps.slice(1).forEach((s, i) => expect((s.y - steps[i]!.y) / s.h).toBeGreaterThan(.04));
    expect(steps.at(-1)!.y + steps.at(-1)!.h).toBeCloseTo(.02 + h);
  }
});

test("a title over a picture is one step", () => {
  const steps = route(PAGE, [{ x: .1, y: .05, w: .8, h: .06 }, { x: .1, y: .13, w: .8, h: .3 }], PHONE);
  expect(steps).toHaveLength(1);
  expect(steps[0]).toMatchObject({ x: .1, y: .05, w: .8 });
  expect(steps[0]!.h).toBeCloseTo(.38);
});

describe("a headline over two columns", () => {
  const above = { x: .05, y: .05, w: .9, h: .08, text: true }, left = { x: .05, y: .16, w: .44, h: .47, text: true }, right = { ...left, x: .51 };

  test("leaves the first column as large as the second", () => {
    for (const screen of [PHONE, { w: 820, h: 1180 }]) for (const h of [.3, .47, .6]) {
      const steps = route(PAGE, [above, { ...left, h }, { ...right, h }], screen), of = (x: number) => steps.find((s) => s.x === x && s.y >= .16);
      expect(of(.05)!.scale).toBeCloseTo(of(.51)!.scale!);
    }
  });

  test("also where it is below them", () => {
    const steps = route(PAGE, [left, right, { ...above, y: .65 }], PHONE);
    expect(steps.filter((s) => s.w < .5).map((s) => s.x)).toEqual(expect.arrayContaining([.05, .51]));
  });
});

test("pieces beside each other, or that do not fit together, are steps of their own", () => {
  const beside = route(PAGE, [{ x: .1, y: .1, w: .35, h: .1 }, { x: .55, y: .1, w: .35, h: .1 }], PHONE);
  expect(beside).toHaveLength(2);
  expect(route(PAGE, [{ x: .1, y: .02, w: .8, h: .45 }, { x: .1, y: .5, w: .8, h: .45 }], DESK).length).toBeGreaterThan(1);
});

test("a caption is enlarged no more than the text", () => {
  const steps = route(PAGE, [LEFT, { x: .6, y: .2, w: .1, h: .03, text: true }], PHONE);
  expect(steps.at(-1)!.scale).toBe(steps[0]!.scale);
  expect(route(PAGE, [{ x: .6, y: .2, w: .05, h: .03, text: true }], PHONE)[0]!.scale).toBe(MAX_SCALE);      // where there is no text to go by
});

test.each([["one wide column", PAGE], ["a spread", { w: 2000, h: 1400 }]])("%s is never smaller than the whole page, nor larger than five times", (_, page) => {
  for (const screen of [PHONE, TURNED, DESK]) for (const w of [.02, .2, .96]) {
    for (const s of route(page, [{ x: .02, y: .05, w, h: .9, text: true }], screen)) {
      expect(s.scale).toBeGreaterThanOrEqual(1);
      expect(s.scale).toBeLessThanOrEqual(MAX_SCALE);
    }
  }
});

test("no pieces, no steps", () => expect(route(PAGE, [], PHONE)).toEqual([]));

test("the same lines are on the screen after it was turned", () => {
  const upright = route(PAGE, [LEFT, RIGHT], PHONE), turned = route(PAGE, [LEFT, RIGHT], TURNED);
  for (const [from, to] of [[upright, turned], [turned, upright], [upright, upright], [turned, turned]] as const) from.forEach((before, i) => {
    const at = again(to, before), now = to[at]!, both = Math.min(now.y + now.h, before.y + before.h) - Math.max(now.y, before.y);
    expect(now.x).toBe(before.x);
    expect(both).toBeGreaterThan(Math.min(now.h, before.h) / 2);
    if (from === to) expect(at).toBe(i);
  });
});

test("a step is found again also where a wider one holds all of it", () => {
  const wide = { x: .05, y: .05, w: .9, h: .6 }, right = { x: .51, y: .16, w: .44, h: .47 };
  expect(again([wide, right], right)).toBe(1);
  expect(again([right, wide], wide)).toBe(1);
});

test("a screen that is a little lower shows nearly the same lines", () => {
  const before = route(PAGE, [LEFT, RIGHT], DESK), lower = route(PAGE, [LEFT, RIGHT], { ...DESK, h: 850 });
  before.forEach((b) => expect(Math.abs(lower[again(lower, b)]!.y - b.y)).toBeLessThan(.02));
});

test("a piece that fills the page is one step where the page fits", () => {
  for (const screen of [{ w: 820, h: 1180 }, { w: 1920, h: 950 }]) for (const size of [.95, .98, 1]) {
    expect(route(PAGE, [{ x: (1 - size) / 2, y: (1 - size) / 2, w: size, h: size }], screen)).toHaveLength(1);
  }
});

test("steps go through both columns, over a page without them, panel to panel, and back", () => {
  const box = { x: 0, y: 0, w: 1, h: .5 }, base = { width: 1000, height: 1400, mode: "full" as const, panels: [] };
  const pages: Page[] = guided([{ name: "a", ...base, flow: "columns", boxes: [LEFT, RIGHT] }, { name: "b", ...base, flow: "", boxes: [] },
    { name: "c", ...base, flow: "panels", boxes: [box, { ...box, y: .5 }] }, { name: "d" }], PHONE);
  const many = pages[0]!.panels!.length;
  expect(many).toBeGreaterThan(2);
  expect(pages.slice(1).map((p) => p.mode)).toEqual(["full", "panels", "full"]);
  const way = [{ page: 0, panel: 0 }];
  for (let at = next(pages, way[0]!, "panels"); at !== "end"; at = next(pages, at, "panels")) way.push(at);
  expect(way).toHaveLength(many + 1 + 2 + 1);
  const home = [way.at(-1)!];
  while (home.length < way.length) home.push(back(pages, home.at(-1)!, "panels"));
  expect(home.reverse()).toEqual(way);
});

test("the controls do not cover the beginning of a step", () => {
  const covered = { top: 60, bottom: 150 };
  expect(clearOf(100, 400, 844, covered)).toBe(0);
  expect(clearOf(40, 500, 844, covered)).toBe(60 + (634 - 500) / 2 - 40);      // in the middle between them
  expect(clearOf(30, 785, 844, covered)).toBe(30);
  expect(clearOf(30, 785, 844, { top: 0, bottom: 0 })).toBe(0);
});
