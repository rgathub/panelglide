import { expect, test } from "vitest";
import { nearEnd, shift, spreadOf, spreads } from "./spreads";

const page = { w: 1000, h: 1500 }, wide = { w: 2000, h: 1500 };
const some = (n: number, ...wides: number[]) => Array.from({ length: n }, (_, i) => (wides.includes(i) ? wide : page));

test("the cover stands alone, then pages pair up", () => {
  expect(spreads(some(6))).toEqual([[0], [1, 2], [3, 4], [5]]);
  expect(spreads(some(1))).toEqual([[0]]);
  expect(spreads([])).toEqual([]);
});
test("a wide picture stands alone, and pairing starts again after it", () => {
  expect(spreads(some(9, 4))).toEqual([[0], [1, 2], [3], [4], [5, 6], [7, 8]]);
  expect(spreads(some(5, 0))).toEqual([[0], [1, 2], [3, 4]]);
  expect(spreads(some(3, 0, 1, 2))).toEqual([[0], [1], [2]]);
});
test("a page of unknown size pairs up", () => expect(spreads([undefined, undefined, undefined])).toEqual([[0], [1, 2]]));
test("shifting moves only the pages between two wide pictures, and back again", () => {
  const sizes = some(9, 4), first = shift(sizes, [], 2);
  expect(spreads(sizes, first)).toEqual([[0, 1], [2, 3], [4], [5, 6], [7, 8]]);
  const both = shift(sizes, first, 7);
  expect(spreads(sizes, both)).toEqual([[0, 1], [2, 3], [4], [5], [6, 7], [8]]);
  expect(shift(sizes, both, 5)).toEqual(first);
  expect(shift(sizes, first, 0)).toEqual([]);
});
test("on a wide picture, the pages after it shift", () => expect(spreads(some(6, 2), shift(some(6, 2), [], 2))).toEqual([[0], [1], [2], [3], [4, 5]]));
test("finds the pair of a page", () => {
  const all = spreads(some(6));
  expect([0, 1, 2, 5, 9].map((p) => spreadOf(all, p))).toEqual([0, 1, 1, 3, 0]);
});
test("near the end is the last tenth, with at most 5 pages left", () => {
  expect(nearEnd(17, 20)).toBe(false);
  expect(nearEnd(18, 20)).toBe(true);
  expect(nearEnd(19, 20)).toBe(true);
  expect(nearEnd(493, 500)).toBe(false);
  expect(nearEnd(494, 500)).toBe(true);
  expect(nearEnd(1, 3)).toBe(false);
});
