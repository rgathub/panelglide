import { expect, test } from "vitest";
import { stale } from "./again";

const DAY = 86_400, now = 1e9, comic = { updated: now - 30 * DAY, finished: null, place: { page: 4, panel: 0 } };
test("asks after 30 days, not after 29", () => {
  expect(stale(comic, now)).toBe(true);
  expect(stale({ ...comic, updated: now - 29 * DAY }, now)).toBe(false);
});
test("not at the beginning, nor for what is finished or was never opened", () => {
  expect(stale({ ...comic, place: { page: 0, panel: 0 } }, now)).toBe(false);
  expect(stale({ ...comic, finished: now }, now)).toBe(false);
  expect(stale({ ...comic, place: null, updated: null }, now)).toBe(false);
});
