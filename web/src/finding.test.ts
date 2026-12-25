import { expect, test } from "vitest";
import { arrangeAuthors, filterComics, sortComics, sortName, withFilter, yearsOf } from "./library";
import { named } from "./languages";
import { columnsOf, ownFilter, shelfOf, viewOf } from "./finding";
import type { Comic } from "./types";

const DAY = 86_400, NOW = 1_800_000_000;
const comic = (id: string, more: Partial<Comic> = {}): Comic => ({
  id, kind: "comic", title: id, authors: [], series: "", series_spelled: "", series_key: "", series_index: null, position: 0, direction: "ltr",
  state: "done", missing: false, error: "", page_count: 10, pages_done: 10, unsure_pages: 0, publisher: "", year: null,
  library: "main", genres: [], tags: [], added: 0, cover_version: "", place: null, started: null, finished: null, updated: null, hidden: false, series_hidden: false, age: null, age_file: null, rated: false, stars: null, stars_file: null, size: 1, lacks: [], ...more,
});
const ids = (list: Comic[]) => list.map((c) => c.id);

test("by character, team, story arc and language", () => {
  const list = [comic("a", { characters: ["Echo", "Ronin"], language: "en" }), comic("b", { teams: ["Watch"], arcs: ["Dawn"] }), comic("c")];
  expect(ids(filterComics(list, [{ kind: "character", value: "Ronin" }]))).toEqual(["a"]);
  expect(ids(filterComics(list, [{ kind: "team", value: "Watch" }, { kind: "arc", value: "Dawn" }]))).toEqual(["b"]);
  expect(ids(filterComics(list, [{ kind: "language", value: "en" }]))).toEqual(["a"]);
  expect(ids(filterComics(list, [{ kind: "language", value: "" }]))).toEqual(["b", "c"]);
});

test("by a span of years, open at either end", () => {
  const list = [comic("old", { year: 1985 }), comic("mid", { year: 1990 }), comic("new", { year: 2020 }), comic("none")];
  const by = (value: string) => ids(filterComics(list, [{ kind: "years", value }]));
  expect([by("1985-1990"), by("1990-"), by("-1990")]).toEqual([["old", "mid"], ["mid", "new"], ["old", "mid"]]);
  expect([yearsOf("1990", "1985"), yearsOf(" 1990 ", ""), yearsOf("", ""), yearsOf("x", "1990"), yearsOf("", "2000")]).toEqual(["1985-1990", "1990-", "", "", "-2000"]);
});

test("by when it was last read", () => {
  const list = [comic("today", { updated: NOW - DAY }), comic("weeks", { updated: NOW - 20 * DAY }), comic("months", { updated: NOW - 200 * DAY }), comic("ages", { updated: NOW - 500 * DAY }), comic("never")];
  const by = (value: "week" | "month" | "year" | "before" | "never") => ids(filterComics(list, [{ kind: "read", value }], NOW));
  expect([by("week"), by("month"), by("year"), by("before"), by("never")]).toEqual([["today"], ["today", "weeks"], ["today", "weeks", "months"], ["ages"], ["never"]]);
});

test("by one's own columns, each a filter of its own", () => {
  const list = [comic("a", { own: { Read: true, Shelf: ["Up", "Left"], Size: 2 } }), comic("b", { own: { Read: false, Shelf: ["Up"] } }), comic("c")];
  const read = ownFilter("Read", true), shelf = ownFilter("Shelf", "Up");
  expect(ids(filterComics(list, [read]))).toEqual(["a"]);
  expect(ids(filterComics(list, withFilter([read], shelf)))).toEqual(["a"]);
  expect(withFilter(withFilter([read], shelf), ownFilter("Shelf", "Left"))).toEqual([read, ownFilter("Shelf", "Left")]);
  expect(ids(filterComics(list, [ownFilter("Size", 2)]))).toEqual(["a"]);
  expect(ids(filterComics(list, [{ kind: "own", value: "broken" }]))).toEqual([]);
  expect(columnsOf(list)).toEqual([["Read", [true, false]], ["Shelf", ["Left", "Up"]], ["Size", [2]]]);
});

test("within a year the date decides", () => {
  const list = [comic("dec", { year: 2011, published: "2011-12-01" }), comic("mar", { year: 2011, published: "2011-03" }), comic("year", { year: 2011 }), comic("before", { year: 2010, published: "2010-12-31" })];
  expect(ids(sortComics(list, "year", false))).toEqual(["before", "year", "mar", "dec"]);
});

test("authors by last name", () => {
  const le = comic("le", { authors: ["Ursula K. Le Guin"], sorts: { "Ursula K. Le Guin": "Le Guin, Ursula K." } }), a = comic("a", { authors: ["Zed Adams"] }), m = comic("m", { authors: ["Moebius"] });
  expect([sortName(le, "Ursula K. Le Guin"), sortName(a, "Zed Adams"), sortName(m, "Moebius"), sortName(a, "Moore, Alan")]).toEqual(["Le Guin, Ursula K.", "Adams, Zed", "Moebius", "Moore, Alan"]);
  expect(ids(sortComics([m, le, a], "surname", false))).toEqual(["a", "le", "m"]);
  const list: [string, Comic[]][] = [["Moebius", [m]], ["Ursula K. Le Guin", [le]], ["Zed Adams", [a]]];
  expect(arrangeAuthors(list, "surname", false, "").map(([n]) => n)).toEqual(["Zed Adams", "Ursula K. Le Guin", "Moebius"]);
  expect(arrangeAuthors(list, "surname", false, "L").map(([n]) => n)).toEqual(["Ursula K. Le Guin"]);
  expect(arrangeAuthors(list, "name", false, "U").map(([n]) => n)).toEqual(["Ursula K. Le Guin"]);
});

test("languages by name", () => {
  expect([named("en"), named("ja"), named("fil"), named("qqq")]).toEqual(["English", "Japanese", "Filipino", "qqq"]);
});

test("a saved view from another version keeps what is still known", () => {
  const good = { filters: [{ kind: "genre", value: "Horror" }], sort: "title", descending: true, grouped: true };
  expect(viewOf(good)).toEqual({ filters: good.filters, sort: "title", descending: true, group: true });
  expect(viewOf({ ...good, filters: [...good.filters, { kind: "smell", value: "x" }, { kind: "show", value: "x" }], sort: "smell" })).toEqual({ filters: good.filters, sort: "title", descending: true, group: true });
});

test("finished on an unknown day is neither never nor lately", () => {
  const list = [comic("marked", { finished: NOW, updated: 0 }), comic("never")];
  for (const [value, wanted] of [["never", ["never"]], ["week", []], ["before", []]] as const) expect(filterComics(list, [{ kind: "read", value }]).map((c) => c.id)).toEqual(wanted);
});

test("a shelf on Home has nothing whose file is gone", () => {
  const list = [comic("here", { genres: ["Horror"] }), comic("gone", { genres: ["Horror"], missing: true })];
  expect(shelfOf(list, { filters: [{ kind: "genre", value: "Horror" }], sort: "title", descending: false, grouped: false }, true).map((c) => c.id)).toEqual(["here"]);
});
