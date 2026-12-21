import { expect, test } from "vitest";
import { all, changes, draftOf, NOTHING, plan, ROLES, toggled, valuesOf } from "./edit";
import type { Comic, Values } from "./types";

const VALUES: Values = {
  title: "A", authors: ["Ann"], series: "S", series_index: 1, publisher: "P", year: null, genres: ["Horror"], description: "", roles: [],
};
const comic = (more: Partial<Comic>) => ({ series: "S", series_spelled: more.series ?? "S", publisher: "P", year: 2000, authors: ["Ann"], genres: ["Horror"], ...more }) as Comic;
const two = [comic({}), comic({ series: "T", genres: [] })];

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

test("nothing is planned until a field is switched on", () => {
  expect(plan(two, NOTHING)).toEqual({ body: {}, says: [] });
  expect(plan(two, { ...NOTHING, genres: { how: "add", list: [], text: "" } })).toEqual({ body: {}, says: [] });
});

test("says how many comics change", () => {
  expect(plan(two, { ...NOTHING, series: " S ", genres: { how: "add", list: ["horror"], text: "" } })).toEqual({
    body: { series: "S", genres: { how: "add", names: ["horror"] } },
    says: ["Series becomes “S” on 1 comic", "Genres: “horror” added on 1 comic"],
  });
  expect(plan(two, { ...NOTHING, year: "", number: "3", authors: { how: "replace", list: [], text: "" } })).toEqual({
    body: { year: null, number_from: 3, authors: { how: "replace", names: [] } },
    says: ["Numbers become 3 to 4, in the order below", "Year is removed on 2 comics", "All authors are removed on 2 comics"],
  });
  expect(plan(two, { ...NOTHING, publisher: "P" }).says).toEqual([]);
  expect(plan(two, { ...NOTHING, genres: { how: "remove", list: ["HORROR"], text: "" } }).says).toEqual(["Genres: “HORROR” removed on 1 comic"]);
});

test("names what replaces the genres", () => {
  expect(plan(two, { ...NOTHING, genres: { how: "replace", list: ["A"], text: "B" } }).says).toEqual(["Genres become “A, B” on 2 comics"]);
});

test("counts a comic whose series is spelled another way", () => {
  expect(plan([comic({}), comic({ series_spelled: "s" })], { ...NOTHING, series: "S" }).says).toEqual(["Series becomes “S” on 1 comic"]);
});

test("only comics in a series get a number", () => {
  const none = comic({ series: "", series_spelled: "" });
  expect(plan([none, none], { ...NOTHING, number: "3" })).toEqual({ body: {}, says: [] });
  expect(plan([none, none], { ...NOTHING, number: "3", series: "New" }).body).toEqual({ series: "New", number_from: 3 });
  expect(plan(two, { ...NOTHING, number: "3", series: "" })).toEqual({ body: { series: "" }, says: ["Series is removed on 2 comics"] });
  expect(plan([...two, none], { ...NOTHING, number: "3" })).toEqual({
    body: { number_from: 3 }, says: ["Numbers become 3 to 4, in the order below, but not on 1 comic without a series"],
  });
  expect(plan([none, two[0]!], { ...NOTHING, number: "3" }).says).toEqual(["Number becomes 4, but not on 1 comic without a series"]);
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
