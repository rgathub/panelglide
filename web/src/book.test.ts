import { expect, test } from "vitest";
import { entryAt, isRtl, nearBookEnd, overall, paragraphAt, whereIs } from "./book";

test("how far one is goes by how long the chapters are", () => {
  expect(overall([10, 30, 60], 1, 0.5)).toBeCloseTo(0.25);
  expect(overall([10, 30, 60], 2, 1)).toBe(1);
  expect(overall([0, 0], 1, 1)).toBe(0);
  expect(whereIs([10, 30, 60], 0.25)).toEqual({ chapter: 1, part: 0.5 });
  expect(whereIs([10, 30, 60], 1)).toEqual({ chapter: 2, part: 1 });
  expect(whereIs([0, 10], 0)).toEqual({ chapter: 1, part: 0 });
});

test("a place is the first paragraph that begins on the screen, else the one that goes on there", () => {
  const marks = [{ p: 0, at: 0 }, { p: 1, at: 0 }, { p: 2, at: 1 }, { p: 3, at: 4 }];
  expect(paragraphAt(marks, 0, 1)).toBe(0);
  expect(paragraphAt(marks, 1, 2)).toBe(2);
  expect(paragraphAt(marks, 3, 4)).toBe(2);
  expect(paragraphAt([], 3, 4)).toBe(0);
});

test("text from right to left", () => {
  expect(isRtl("בראשית ברא אלהים")).toBe(true);
  expect(isRtl("The word שלום in a text")).toBe(false);
  expect(isRtl("吾輩は猫である")).toBe(false);
  expect(isRtl("")).toBe(false);
});

test("the entry of the contents for a place", () => {
  const e = (chapter: number, to = "") => ({ title: "", chapter, to, depth: 0 });
  expect(entryAt([e(1), e(3)], 0)).toBe(-1);
  expect(entryAt([e(1), e(3)], 2)).toBe(0);
  expect(entryAt([e(1), e(1, "a"), e(1, "b")], 1, ({ to }) => to === "a")).toBe(1);
});

test("closing a book near its end finishes it", () => {
  expect(nearBookEnd(0.96)).toBe(false);
  expect(nearBookEnd(0.98)).toBe(true);
});
