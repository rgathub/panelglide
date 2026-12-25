import { expect, test } from "vitest";
import { ago, daysBack, dayName, duration, level, size } from "./time";

test("days back cross months and leap days", () => {
  expect(daysBack("2028-03-01", 3)).toEqual(["2028-02-28", "2028-02-29", "2028-03-01"]);
  expect(daysBack("2026-12-19", 365)[0]).toBe("2025-12-20");
});
test("durations", () => {
  expect([0, 20, 60, 3540, 3600, 5400, 363_120].map(duration)).toEqual(["0 min", "<1 min", "1 min", "59 min", "1 h", "1 h 30 min", "101 h"]);
});
test("levels and sizes", () => {
  expect([0, 1, 600, 1800, 3600].map(level)).toEqual([0, 1, 2, 3, 4]);
  expect([0, 999, 1500, 2.5e11, 1.2e12].map(size)).toEqual(["0 bytes", "999 bytes", "1.5 KB", "250 GB", "1.2 TB"]);
});
test("the day something was used", () => {
  const now = new Date(2026, 11, 23, 0, 30), at = (...parts: [number, number, number, number]) => new Date(...parts).getTime() / 1000;
  expect(dayName(at(2026, 11, 23, 0), now)).toBe("today");
  expect(dayName(at(2026, 11, 22, 23), now)).toBe("yesterday");
  expect(dayName(at(2026, 11, 5, 12), now)).toMatch(/^on .*2026/);
  expect(dayName(at(2027, 2, 24, 12), now)).toMatch(/^on .*2027/);
});
test("how long ago, in words", () => {
  const now = 1e9, day = 86_400;
  expect([30, 45, 70, 400, 800].map((d) => ago(now - d * day, now))).toEqual(["4 weeks ago", "6 weeks ago", "2 months ago", "1 year ago", "2 years ago"]);
});
