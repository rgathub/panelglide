import { expect, test } from "vitest";
import { draftOf } from "./edit";
import { apply, differing, emptyTitle, searchFor } from "./match";
import type { Result, Values } from "./types";

const VALUES: Values = {
  title: "A", authors: ["Ann"], series: "", series_index: null, publisher: "P", year: null, genres: ["Horror"], labels: [], description: "", roles: [], characters: [], teams: [], arcs: [], language: "", isbn: "",
};
const RESULT: Result = {
  provider: "comicvine", id: "77", title: "Dark", authors: ["Ann One", "Bo Two"], series: "Night Watch", series_index: 4, publisher: "Big House",
  year: 2011, genres: [], description: "Night.", roles: [["Ann One", "Writer"], ["Bo Two", "Penciller"]], cover: "https://x/a.jpg", full: true,
  characters: ["Echo"], teams: [], arcs: ["Dawn"], language: "en", isbn: "",
};

test("only what differs and was found can be ticked", () => {
  expect(differing(draftOf(VALUES), RESULT)).toEqual(["title", "authors", "series", "series_index", "publisher", "year", "description", "characters", "arcs", "language"]);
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

test("a title that only says which volume or binding it is, is no title", () => {
  for (const t of ["TPB", "HC", "Vol. 2", "Volume 11", "Volume Six", "Band 3", "v01", "#4", "TPB 2", "Hardcover", "Book Two", " vol 1 ", "Vol01", "Issue05"]) expect([t, emptyTitle(t)]).toEqual([t, true]);
  for (const t of ["", "300", "1984", "The Lotus Throne", "Vol. 2: Neverlands", "Book of Hours", "Volume", "V for Vendetta", "TPB Heroes", "No. 6", "No One", "Vol-au-vent"]) expect([t, emptyTitle(t)]).toEqual([t, false]);
});

test("a title with only a number is searched with its series", () => {
  expect(searchFor("v01", "Conan the King")).toBe("Conan the King v01");
  expect(searchFor(" 12 ", "Saga")).toBe("Saga 12");
  expect(searchFor("TPB", "Saga")).toBe("Saga TPB");
  expect(searchFor("v01 - The Hard Goodbye", "Sin City")).toBe("Sin City v01 - The Hard Goodbye");
  expect(searchFor("Vol. 2: Saga Begins", "Saga")).toBe("Vol. 2: Saga Begins");
  expect(searchFor("v01", " ")).toBe("v01");
  expect(searchFor("Vol01", "Saga")).toBe("Saga Vol01");
  expect(searchFor("Vol. 2", "V")).toBe("V Vol. 2");
  expect(searchFor("Dark Night", "Saga")).toBe("Dark Night");
  expect(searchFor("300 Spartans", "Saga")).toBe("300 Spartans");
  expect(searchFor("", "Saga")).toBe("");
});

test("found characters and the language go into the draft", () => {
  const now = apply(draftOf(VALUES), RESULT, ["characters", "language"]);
  expect(now.characters.list).toEqual(["Echo"]);
  expect(now.language).toBe("en");
  expect(now.arcs.list).toEqual([]);
});
