import { expect, test } from "vitest";
import { applyAll, namesIn, numberFrom, rowOf, rowsToSave } from "./grid";
import type { Comic } from "./types";

const comic = (id: string, more: Partial<Comic> = {}) => ({
  id, title: id.toUpperCase(), series: "s", series_spelled: "S", series_index: 1, year: 2000, publisher: "P", authors: ["Ann"], genres: ["Horror"], ...more,
}) as Comic;
const rows = [rowOf(comic("a")), rowOf(comic("b", { series: "", series_spelled: "", series_index: null })), rowOf(comic("c", { genres: [] }))];

test("a row holds what can be typed", () => {
  expect(rows[0]).toEqual({ id: "a", title: "A", series: "S", series_index: "1", year: "2000", publisher: "P", authors: "Ann", genres: "Horror", labels: "", characters: "", teams: "", arcs: "", language: "" });
});

test("only changed rows and fields are sent, as values", () => {
  const now = rows.map((r) => ({ ...r }));
  now[0]!.title = "New";
  now[2]!.year = "";
  now[2]!.genres = "War, Spies ,War";
  expect(rowsToSave(rows, now)).toEqual([{ id: "a", title: "New" }, { id: "c", year: null, genres: ["War", "Spies"] }]);
  expect(rowsToSave(rows, rows)).toEqual([]);
});

test("a value for all, and names added, replaced or removed", () => {
  expect(applyAll(rows, "publisher", "Big House").map((r) => r.publisher)).toEqual(["Big House", "Big House", "Big House"]);
  expect(applyAll(rows, "genres", "War", "add").map((r) => r.genres)).toEqual(["Horror, War", "Horror, War", "War"]);
  expect(applyAll(rows, "genres", "horror", "remove").map((r) => r.genres)).toEqual(["", "", ""]);
  expect(applyAll(rows, "authors", "Bo", "replace").map((r) => r.authors)).toEqual(["Bo", "Bo", "Bo"]);
});

test("numbers go on in order, only where there is a series", () => {
  expect(numberFrom(rows, 5).map((r) => r.series_index)).toEqual(["5", "", "6"]);
});

test("a number that is not one is sent as typed, so the server marks it", () => {
  const now = rows.map((r) => ({ ...r }));
  now[0]!.year = "199x";
  expect(rowsToSave(rows, now)).toEqual([{ id: "a", year: "199x" }]);
});


test("a name with a comma is in quotes, and stays one name", () => {
  const authors = ["Moore, Alan", "Dave Gibbons", 'Frank "Spig" Wead', '"Q"', 'Al "X", Jr'];
  const row = rowOf(comic("a", { authors }));
  expect(row.authors).toBe('"Moore, Alan", Dave Gibbons, Frank "Spig" Wead, """Q""", "Al ""X"", Jr"');
  expect(namesIn(row.authors)).toEqual(authors);
  expect(applyAll([row], "authors", "Bo", "add")[0]!.authors).toBe(`${row.authors}, Bo`);
  expect(applyAll([row], "authors", '"moore, alan"', "remove")[0]!.authors.startsWith("Dave Gibbons")).toBe(true);
  expect(applyAll([row], "authors", '"Moore, Alan"')[0]!.authors).toBe('"Moore, Alan"');
  expect(rowsToSave([row], [{ ...row, authors: `${row.authors}, Bo` }])).toEqual([{ id: "a", authors: [...authors, "Bo"] }]);
});

test("names that start with a quote do not run together", () => {
  for (const authors of [['"Open', 'Bo x"'], ['"', "a", ","], ['"Weird Al" Yankovic', "Bo"]]) {
    expect(namesIn(rowOf(comic("a", { authors })).authors)).toEqual(authors);
  }
});

test("a quote that is not closed is part of the name", () => {
  expect(namesIn('"Weird Al" Yankovic, "Open, Bo')).toEqual(['"Weird Al" Yankovic', '"Open', "Bo"]);
});

test("characters, teams and arcs are names too", () => {
  const before = [rowOf(comic("a", { characters: ["Echo"] }))];
  expect(rowsToSave(before, applyAll(applyAll(before, "characters", "Ronin", "add"), "language", "fr"))).toEqual([{ id: "a", characters: ["Echo", "Ronin"], language: "fr" }]);
});
