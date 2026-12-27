import { expect, test } from "vitest";
import { all, changes, draftOf, ROLES, toggled, valuesOf } from "./edit";
import type { Values } from "./types";

const VALUES: Values = {
  title: "A", authors: ["Ann"], series: "S", series_index: 1, publisher: "P", year: null, genres: ["Horror"], labels: [], description: "", roles: [], characters: [], teams: [], arcs: [], language: "", isbn: "",
};

test("what is left in the box counts, once, and only genres are split at commas", () => {
  expect(all("genres", { list: ["Horror"], text: " horror, Space  opera ,," })).toEqual(["Horror", "Space opera"]);
  expect(all("authors", { list: [], text: "King, Jr." })).toEqual(["King, Jr."]);
});

test("only changed fields are sent", () => {
  const draft = draftOf(VALUES);
  expect(changes(VALUES, valuesOf(draft))).toEqual({});
  expect(changes(VALUES, valuesOf({ ...draft, series_index: "1.50", year: "1999", genres: { list: [], text: "" } })))
    .toEqual({ series_index: 1.5, year: 1999, genres: [] });
  expect(changes(VALUES, valuesOf({ ...draft, series_index: "" }))).toEqual({ series_index: null });
});

test("a ticked role is a change of roles only", () => {
  const before = { ...VALUES, authors: ["Ann", "Cy"], roles: [["Ann", "Writer"]] } as Values;
  const draft = draftOf(before);
  const now = valuesOf({ ...draft, roles: toggled(draft.roles, "Cy", "Inker") });
  expect(changes(before, now)).toEqual({ roles: [["Ann", "Writer"], ["Cy", "Inker"]] });
  expect(valuesOf({ ...draft, roles: toggled(draft.roles, "Ann", "Writer") }).roles).toEqual([]);
});

test("an author removed takes its roles away", () => {
  const before = { ...VALUES, authors: ["Ann", "Cy"], roles: [["Ann", "Writer"], ["Cy", "Inker"]] } as Values;
  const draft = draftOf(before);
  const now = valuesOf({ ...draft, authors: { list: ["Ann"], text: "" } });
  expect(changes(before, now)).toEqual({ authors: ["Ann"], roles: [["Ann", "Writer"]] });
});

test("the roles have short labels in order", () => {
  expect(ROLES.map(([, label]) => label)).toEqual(["Writer", "Pencils", "Inks", "Colors", "Letters", "Cover", "Editor"]);
});


test("a role goes with its author whatever the case", () => {
  const draft = draftOf({ ...VALUES, authors: ["John Smith"], roles: [["john smith", "Writer"], ["John Smith", "Writer"], ["JOHN SMITH", "Inker"]] } as Values);
  expect(valuesOf(draft).roles).toEqual([["John Smith", "Writer"], ["John Smith", "Inker"]]);
});

test("characters are names like genres, told apart by commas", () => {
  const draft = { ...draftOf({ ...VALUES, characters: ["Echo"] }), characters: { list: ["Echo"], text: "echo, Moon Knight" } };
  expect(changes({ ...VALUES, characters: ["Echo"] }, valuesOf(draft))).toEqual({ characters: ["Echo", "Moon Knight"] });
});
