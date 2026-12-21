import { expect, test } from "vitest";
import { draftOf } from "./edit";
import { apply, differing } from "./match";
import type { Result, Values } from "./types";

const VALUES: Values = {
  title: "A", authors: ["Ann"], series: "", series_index: null, publisher: "P", year: null, genres: ["Horror"], description: "", roles: [],
};
const RESULT: Result = {
  provider: "comicvine", id: "77", title: "Dark", authors: ["Ann One", "Bo Two"], series: "Night Watch", series_index: 4, publisher: "Big House",
  year: 2011, genres: [], description: "Night.", roles: [["Ann One", "Writer"], ["Bo Two", "Penciller"]], cover: "https://x/a.jpg", full: true,
};

test("only what differs and was found can be ticked", () => {
  expect(differing(draftOf(VALUES), RESULT)).toEqual(["title", "authors", "series", "series_index", "publisher", "year", "description"]);
  expect(differing(draftOf({ ...VALUES, publisher: "Big House" }), RESULT)).not.toContain("publisher");
});

test("ticked fields fill the draft, and nothing else", () => {
  const now = apply(draftOf(VALUES), RESULT, ["publisher", "year"]);
  expect(now.publisher).toBe("Big House");
  expect(now.year).toBe("2011");
  expect(now.title).toBe("A");
});

test("a number brings its series, and authors bring their roles", () => {
  const now = apply(draftOf(VALUES), RESULT, ["series_index", "authors"]);
  expect([now.series, now.series_index]).toEqual(["Night Watch", "4"]);
  expect(now.authors).toEqual({ list: ["Ann One", "Bo Two"], text: "" });
  expect(now.roles).toEqual([["Ann One", "Writer"], ["Bo Two", "Penciller"]]);
});

test("a number found without a series keeps the series", () => {
  const now = apply(draftOf({ ...VALUES, series: "Mine" }), { ...RESULT, series: "" }, ["series_index"]);
  expect([now.series, now.series_index]).toEqual(["Mine", "4"]);
});
