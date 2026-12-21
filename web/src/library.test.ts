import { expect, test } from "vitest";
import { countGenres, filterComics, groupSeries, progress, search, sortComics } from "./library";
import type { Comic } from "./types";

const comic = (id: string, more: Partial<Comic> = {}): Comic => ({
  id, title: id, authors: [], series: "", series_spelled: "", series_key: "", series_index: null, position: 0, direction: "ltr",
  state: "done", missing: false, error: "", page_count: 10, pages_done: 10, unsure_pages: 0, publisher: "", year: null,
  library: "main", genres: [], tags: [], added: 0, cover_version: "", place: null, started: null, finished: null, updated: null, ...more,
});
const ids = (list: Comic[]) => list.map((c) => c.id);

test("sorting ignores case, accents and a leading The, and is natural", () => {
  const list = ["Vol. 10", "vol. 2", "The Boys", "Élan", "Cat", "eel"].map((t) => comic(t));
  expect(ids(sortComics(list, "title", false))).toEqual(["The Boys", "Cat", "eel", "Élan", "vol. 2", "Vol. 10"]);
  expect(ids(sortComics(list, "title", true))[0]).toBe("Vol. 10");
});

test("comics without the value go last, either way round", () => {
  const list = [comic("none"), comic("old", { year: 1990 }), comic("new", { year: 2020 })];
  expect(ids(sortComics(list, "year", false))).toEqual(["old", "new", "none"]);
  expect(ids(sortComics(list, "year", true))).toEqual(["new", "old", "none"]);
  const authors = [comic("none"), comic("b", { authors: ["B"] }), comic("a", { authors: ["A"] })];
  expect(ids(sortComics(authors, "author", true))).toEqual(["b", "a", "none"]);
});

test("progress and date added", () => {
  const list = [comic("half", { place: { page: 4, panel: 0 }, added: 3 }), comic("no", { added: 2 }),
    comic("yes", { place: { page: 0, panel: 0 }, finished: 5, added: 1 })];
  expect(list.map(progress)).toEqual([0.5, 0, 1]);
  expect(ids(sortComics(list, "progress", true))).toEqual(["yes", "half", "no"]);
  expect(ids(sortComics(list, "added", true))).toEqual(["half", "no", "yes"]);
  expect(progress(comic("x", { page_count: 0, place: { page: 3, panel: 0 } }))).toBe(0);
});

test("search finds names typed without accents, in title, series and author", () => {
  const list = [comic("Dragon Head 1", { authors: ["Minetarō Mochizuki"], series: "Dragon Head", series_key: "dragon head" }),
    comic("Dragon Head 2", { authors: ["Minetarō Mochizuki"], series: "Dragon Head", series_key: "dragon head" }),
    comic("Saga", { authors: ["Brian K. Vaughan", "Fiona Staples"] })];
  const found = search(list, " minetaro ");
  expect(found.authors).toEqual(["Minetarō Mochizuki"]);
  expect(ids(found.comics)).toEqual(["Dragon Head 1", "Dragon Head 2"]);
  expect(search(list, "head dragon").series).toEqual([{ key: "dragon head", name: "Dragon Head" }]);
  expect(search(list, "staples").authors).toEqual(["Fiona Staples"]);
  expect(search(list, "  ")).toEqual({ comics: [], series: [], authors: [] });
});

test("each filter", () => {
  const list = [
    comic("a", { genres: ["Manga"], tags: ["t"], authors: ["A", "B"], publisher: "P", direction: "rtl", unsure_pages: 2 }),
    comic("b", { place: { page: 1, panel: 0 }, state: "failed" }),
    comic("c", { place: { page: 1, panel: 0 }, finished: 1, state: "queued" }),
    comic("d", { state: "processing", missing: true }),
  ];
  const by = (kind: string, value = "") => ids(filterComics(list, { kind, value } as never));
  expect(ids(filterComics(list, null))).toEqual(["a", "b", "c", "d"]);
  expect(by("genre", "Manga")).toEqual(["a"]);
  expect(by("tag", "t")).toEqual(["a"]);
  expect(by("tag")).toEqual(["b", "c", "d"]);
  expect(by("author", "B")).toEqual(["a"]);
  expect(by("publisher", "P")).toEqual(["a"]);
  expect(by("direction", "rtl")).toEqual(["a"]);
  expect(by("show", "not started")).toEqual(["a", "d"]);
  expect(by("show", "in progress")).toEqual(["b"]);
  expect(by("show", "finished")).toEqual(["c"]);
  expect(by("show", "shown whole")).toEqual(["a"]);
  expect(by("show", "not processed")).toEqual(["c", "d"]);
  expect(by("show", "failed")).toEqual(["b"]);
  expect(by("show", "missing")).toEqual(["d"]);
});

test("grouping keeps volume order, the place of the first, and comics without a series as single cards", () => {
  const list = [comic("s2", { series: "S", series_key: "s", position: 1 }), comic("x"),
    comic("s1", { series: "S", series_key: "s", position: 0 })];
  expect(groupSeries(list).map((g) => [g.name, ids(g.comics)])).toEqual([["S", ["s1", "s2"]], ["", ["x"]]]);
});

test("genres are counted once for each comic", () => {
  const list = [{ genres: ["Manga", "Fantasy", "Manga"] }, { genres: ["Fantasy"] }, { genres: [] }] as unknown as Comic[];
  expect(countGenres(list)).toEqual([["Fantasy", 2], ["Manga", 1]]);
});
