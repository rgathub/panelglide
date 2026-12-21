import { expect, test } from "vitest";
import { applyAll, numberFrom, rowOf, rowsToSave } from "./grid";
import type { Comic } from "./types";

const comic = (id: string, more: Partial<Comic> = {}) => ({
  id, title: id.toUpperCase(), series: "s", series_spelled: "S", series_index: 1, year: 2000, publisher: "P", authors: ["Ann"], genres: ["Horror"], ...more,
}) as Comic;
const rows = [rowOf(comic("a")), rowOf(comic("b", { series: "", series_spelled: "", series_index: null })), rowOf(comic("c", { genres: [] }))];

test("a row holds what can be typed", () => {
  expect(rows[0]).toEqual({ id: "a", title: "A", series: "S", series_index: "1", year: "2000", publisher: "P", authors: "Ann", genres: "Horror" });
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
