import { expect, test } from "vitest";
import { arrange, arrangeAuthors, called, countNames, type Filter, filterComics, groupSeries, groupsOf, kindsOf, letterOf, own, progress, readOf, sameFilter, search, sortComics, sortName, suggest, withFilter } from "./library";
import type { Comic } from "./types";

const comic = (id: string, more: Partial<Comic> = {}): Comic => ({
  id, kind: "comic", title: id, authors: [], series: "", series_spelled: "", series_key: "", series_index: null, position: 0, direction: "ltr",
  state: "done", missing: false, error: "", page_count: 10, pages_done: 10, unsure_pages: 0, publisher: "", year: null,
  library: "main", genres: [], tags: [], added: 0, cover_version: "", place: null, started: null, finished: null, updated: null, hidden: false, series_hidden: false, age: null, age_file: null, rated: false, stars: null, stars_file: null, size: 1, lacks: [], ...more,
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

test("one's own stars come before those of the file", () => {
  const list = [comic("none"), comic("file", { stars_file: 4.5 }), comic("own", { stars: 2, stars_file: 5 }), comic("best", { stars: 5 }), comic("four", { stars: 4 })];
  expect(ids(sortComics(list, "rating", true))).toEqual(["best", "file", "four", "own", "none"]);
  const by = (value: "5" | "4" | "3" | "") => ids(filterComics(list, [{ kind: "stars", value }]));
  expect(by("5")).toEqual(["best"]);
  expect(by("4")).toEqual(["file", "best", "four"]);
  expect(by("")).toEqual(["none"]);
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

test("search finds words from their start", () => {
  const list = [comic("Red Sonja"), comic("Dredd: Urban Warfare", { authors: ["Jo Davidson"] }), comic("X-Men (2019)"), comic("進撃の巨人"), comic("C++ (a story")];
  const found = (text: string) => ids(search(list, text).comics);
  expect(found("red son")).toEqual(["Red Sonja"]);
  expect(found("SON")).toEqual(["Red Sonja"]);
  expect(found("men")).toEqual(["X-Men (2019)"]);
  expect(found("x-men 2019")).toEqual(["X-Men (2019)"]);
  expect(found("巨人")).toEqual(["進撃の巨人"]);      // written without spaces
  expect(found("c++ (a")).toEqual(["C++ (a story"]);
  const more = [comic("Batman 001"), comic("Saga v2"), comic("進撃のNARUTO")], by = (text: string) => ids(search(more, text).comics);
  expect(by("batman 1")).toEqual(["Batman 001"]);
  expect(by("saga 2")).toEqual(["Saga v2"]);
  expect(by("naruto")).toEqual(["進撃のNARUTO"]);
  const others = [comic("Batman 1"), comic("僕のヒーローAcademia")], from = (text: string) => ids(search(others, text).comics);
  expect(from("batman 001")).toEqual(["Batman 1"]);
  expect(from("academia")).toEqual(["僕のヒーローAcademia"]);      // the long vowel mark belongs to two scripts
});

test("grouped series are sorted by their own name when sorted by title", () => {
  const list = [comic("Aspen"), comic("Attack on Titan 1", { series: "Attack on Titan", series_key: "attack" }), comic("As it began", { series: "The Pulp", series_key: "pulp" }), comic("Zed")];
  const names = (sort: "title" | "year", descending: boolean) => groupsOf(sortComics(list, sort, descending), sort, descending).map((g) => g.name || g.comics[0]!.title);
  expect(names("title", false)).toEqual(["Aspen", "Attack on Titan", "The Pulp", "Zed"]);
  expect(names("title", true)).toEqual(["Zed", "The Pulp", "Attack on Titan", "Aspen"]);
  const by = [comic("b", { series: "B", series_key: "b", year: 1 }), comic("a", { series: "A", series_key: "a", year: 2 })];
  expect(groupsOf(by, "year", false).map((g) => g.name)).toEqual(["B", "A"]);
});

test("each filter", () => {
  const list = [
    comic("a", { genres: ["Manga"], tags: ["t"], authors: ["A", "B"], publisher: "P", direction: "rtl", unsure_pages: 2 }),
    comic("b", { place: { page: 1, panel: 0 }, state: "failed" }),
    comic("c", { place: { page: 1, panel: 0 }, finished: 1, state: "queued" }),
    comic("d", { state: "processing", missing: true }),
  ];
  const by = (kind: string, value = "") => ids(filterComics(list, [{ kind, value } as never]));
  expect(ids(filterComics(list, []))).toEqual(["a", "b", "c", "d"]);
  expect(by("genre", "Manga")).toEqual(["a"]);
  const filed = [comic("x", { genres: ["War"], labels: ["Loan", "Spies"] }), comic("y", { genres: ["Loan"] }), comic("z")];
  expect(filterComics(filed, [{ kind: "label", value: "Loan" }]).map((c) => c.id)).toEqual(["x"]);
  expect(filterComics(filed, [{ kind: "genre", value: "Loan" }]).map((c) => c.id)).toEqual(["y"]);
  expect(filterComics(filed, [{ kind: "genre", value: "Spies" }]).map((c) => c.id)).toEqual(["x"]);      // saved when it was a genre
  // What the other filters left does not decide whether it is one
  const some = filed.map((c) => (c.id === "x" ? { ...c, labels: ["Loan"], finished: 1 } : c));
  for (const filters of [[{ kind: "show", value: "finished" }, { kind: "genre", value: "Loan" }], [{ kind: "genre", value: "Loan" }, { kind: "show", value: "finished" }]] as never[])
    expect(filterComics(some, filters)).toEqual([]);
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
  expect(countNames(list, "genres")).toEqual([["Fantasy", 2], ["Manga", 1]]);
});

test("capitals make no other genre or tag", () => {
  const list = [comic("a", { genres: ["Manga"], labels: ["Élan"] }), comic("b", { genres: ["manga", "Manga"] }), comic("c", { genres: ["manga"], labels: ["élan"] }), comic("d", { genres: ["manga"] }), comic("e", { labels: ["élan"] })];
  expect(countNames(list, "genres")).toEqual([["manga", 4]]);      // as most have it
  expect(countNames(list, "labels")).toEqual([["élan", 3]]);
  for (const value of ["Manga", "manga", "MANGA"]) expect(ids(filterComics(list, [{ kind: "genre", value }]))).toEqual(["a", "b", "c", "d"]);
  expect(ids(filterComics(list, [{ kind: "label", value: "Élan" }]))).toEqual(["a", "c", "e"]);
  expect(ids(filterComics(list, [{ kind: "genre", value: "ÉLAN" }]))).toEqual(["a", "c", "e"]);       // from when tags were genres
  expect(sameFilter({ kind: "label", value: "Élan" }, { kind: "label", value: "élan" })).toBe(true);
  expect(sameFilter({ kind: "label", value: "Straße" }, { kind: "label", value: "STRASSE" })).toBe(true);
  expect(sameFilter({ kind: "label", value: "Élan" }, { kind: "genre", value: "Élan" })).toBe(false);
  expect(sameFilter({ kind: "author", value: "Ann" }, { kind: "author", value: "ann" })).toBe(false);
});

test("how far a series is, by the volumes that have a file", () => {
  const read = { finished: 5, place: { page: 9, panel: 0 } }, begun = { place: { page: 1, panel: 0 } };
  expect(readOf([comic("a", read), comic("b", begun), comic("c"), comic("d", { missing: true })])).toEqual({ read: 1, of: 3, state: "in progress" });
  expect(readOf([comic("a", begun), comic("b")])).toEqual({ read: 0, of: 2, state: "in progress" });
  expect(readOf([comic("a", read), comic("b", { missing: true })])).toEqual({ read: 1, of: 1, state: "finished" });
  expect(readOf([comic("a"), comic("b", { ...read, missing: true })])).toEqual({ read: 0, of: 1, state: "not started" });
  expect(readOf([comic("a", { missing: true })])).toEqual({ read: 0, of: 0, state: "not started" });
});

test("series are sorted and filtered", () => {
  const read = { finished: 5 }, of = (key: string, ...more: Partial<Comic>[]) => more.map((m, i) => comic(key + i, { series: key, series_key: key, position: i, ...m }));
  const groups = groupSeries([...of("b", read, { added: 9 }), ...of("a", {}, {}, { added: 3 }), ...of("C", { ...read, added: 5 })]);
  const names = (...args: [Parameters<typeof arrange>[1], boolean, Parameters<typeof arrange>[3]]) => arrange(groups, ...args).map((g) => g.name);
  expect(names("name", false, "")).toEqual(["a", "b", "C"]);
  expect(names("added", true, "")).toEqual(["b", "C", "a"]);
  expect(names("volumes", true, "")).toEqual(["a", "b", "C"]);
  expect(names("progress", true, "")).toEqual(["C", "b", "a"]);
  expect(names("name", true, "in progress")).toEqual(["b"]);
  expect([names("name", false, "finished"), names("name", false, "not started")]).toEqual([["C"], ["a"]]);
});

test("by age rating, and without one", () => {
  const list = [comic("all", { age: 0 }), comic("teen", { age: 13 }), comic("none")];
  expect(ids(filterComics(list, [{ kind: "age", value: "0" }]))).toEqual(["all"]);
  expect(ids(filterComics(list, [{ kind: "age", value: "13" }]))).toEqual(["teen"]);
  expect(ids(filterComics(list, [{ kind: "age", value: "" }]))).toEqual(["none"]);
});

test("all of several filters must match, one of a kind", () => {
  const list = [comic("a", { genres: ["War"], year: 1994, lacks: ["series"] }), comic("b", { genres: ["War"], year: 2001 }), comic("c", { year: 1990 })];
  const war = withFilter([], { kind: "genre", value: "War" }), nineties = withFilter(war, { kind: "decade", value: "1990" });
  expect([ids(filterComics(list, war)), ids(filterComics(list, nineties))]).toEqual([["a", "b"], ["a"]]);
  expect(withFilter(nineties, { kind: "genre", value: "Spy" })).toEqual([{ kind: "genre", value: "Spy" }, { kind: "decade", value: "1990" }]);
  expect(ids(filterComics(list, [{ kind: "lacks", value: "series" }]))).toEqual(["a"]);
});

test("sorting by size, pages and last read, and a leading A", () => {
  const list = [comic("A Zoo", { size: 5, page_count: 0, updated: 9 }), comic("An Ant", { size: 9, page_count: 30 }), comic("A", { size: 7, page_count: 20, updated: 4 })];
  expect(ids(sortComics(list, "title", false))).toEqual(["A", "An Ant", "A Zoo"]);
  expect(ids(sortComics(list, "size", true))).toEqual(["An Ant", "A", "A Zoo"]);
  expect(ids(sortComics(list, "pages", false))).toEqual(["A", "An Ant", "A Zoo"]);
  expect(ids(sortComics(list, "updated", true))).toEqual(["A Zoo", "A", "An Ant"]);
});

test("a random order stays with its seed", () => {
  const list = Array.from({ length: 30 }, (_, i) => comic(`c${i}`)), by = (seed: number) => ids(sortComics(list, "random", true, seed));
  expect(by(1)).toEqual(by(1));
  expect(by(1)).not.toEqual(by(2));
  expect(by(1)).not.toEqual(ids(list));
  expect([...by(1)].sort()).toEqual(ids(list).sort());
});

test("search finds letters that are not on every keyboard", () => {
  const list = ["Żółta łódź", "Straße", "Smørrebrød", "Ænima", "Đorđe", "Þór", "Kapı", "Volume １２", "ｶﾞﾝﾀﾞﾑ"].map((t) => comic(t));
  const by = (text: string) => ids(search(list, text).comics);
  for (const [typed, title] of [["zolta lodz", 0], ["łódź", 0], ["strasse", 1], ["STRAßE", 1], ["smorrebrod", 2], ["aenima", 3], ["dorde", 4], ["thor", 5], ["kapi", 6], ["12", 7], ["１２", 7], ["ガンダム", 8]] as const) {
    expect(by(typed), typed).toEqual([list[title]!.title]);
  }
  expect(ids(search([comic("กำ"), comic("กา")], "กา").comics)).toEqual(["กา"]);        // other vowels
});

test("comics and books can be told apart, and are called what they are", () => {
  const a = comic("a"), b = comic("b", { kind: "book" });
  expect(ids(filterComics([a, b], [{ kind: "kind", value: "book" }]))).toEqual(["b"]);
  expect([called([a]), called([a, a]), called([b]), called([b, b]), called([a, b]), called([])]).toEqual(["1 comic", "2 comics", "1 book", "2 books", "2 titles", "0 comics"]);
  const m = comic("m", { magazine: true });
  expect(["comic", "magazine", "book"].map((value) => ids(filterComics([a, b, m], [{ kind: "kind", value } as Filter])))).toEqual([["a"], ["m"], ["b"]]);
  expect([called([m]), called([m, m]), called([a, m]), called([b, m])]).toEqual(["1 magazine", "2 magazines", "2 titles", "2 titles"]);
  expect([[a], [m], [b], [a, b], [a, m], []].map((l) => kindsOf(l))).toEqual(["Comics", "Magazines", "Books", "Comics and books", "Titles", "Comics"]);
});

test("signs before a name do not decide its place", () => {
  const list = ["“Zebra”", "...And Justice", "#1 Fan", "¿Beta?", "???", "'The Cat'", "Dog"].map((t) => comic(t));
  expect(ids(sortComics(list, "title", false))).toEqual(["???", "#1 Fan", "...And Justice", "¿Beta?", "'The Cat'", "Dog", "“Zebra”"]);
  const authors = [comic("a", { authors: ["Zed"] }), comic("b", { authors: ["(Ann) Lee"] })];
  expect(ids(sortComics(authors, "author", false))).toEqual(["b", "a"]);
});

test("large numbers are easy to read", () => {
  expect(called([comic("a")], 21255)).toBe(`${(21255).toLocaleString()} comics`);
});

test("the letter a name is found under", () => {
  expect(["Élan", "“zoo”", "9 Lives", "Ørsted", "Ann", "進撃", "???"].map(letterOf)).toEqual(["E", "Z", "0–9", "O", "A", "Others", "Others"]);
});

test("authors by name, by how many titles they have, and by letter", () => {
  const authors: [string, Comic[]][] = [["Cy", [comic("1", { added: 1 })]], ["“Al”", [comic("2", { added: 9 })]], ["Bo", [comic("3", { added: 2 }), comic("4", { added: 3 })]]];
  const names = (...how: [Parameters<typeof arrangeAuthors>[1], boolean, string]) => arrangeAuthors(authors, ...how).map(([n]) => n);
  expect(names("name", false, "")).toEqual(["“Al”", "Bo", "Cy"]);
  expect(names("titles", true, "")).toEqual(["Bo", "“Al”", "Cy"]);
  expect(names("added", true, "")).toEqual(["“Al”", "Bo", "Cy"]);
  expect(names("name", false, "B")).toEqual(["Bo"]);
});

test("names that match what is typed, those that begin with it first", () => {
  const names = ["Alan Moore", "Davidson", "Moore, A", "Élan"];
  expect(suggest(names, "moo", 9)).toEqual({ names: ["Moore, A", "Alan Moore"], more: 0 });
  expect(suggest(names, "elan", 9).names).toEqual(["Élan"]);
  expect(suggest(names, "", 2)).toEqual({ names: ["Alan Moore", "Davidson"], more: 2 });
});

test("the progress of a book is by its text, not by its files", () => {
  const book = (place: Comic["place"]) => progress(comic("b", { kind: "book", page_count: 1, place }));
  expect(book({ page: 0, panel: 9, share: 0.4 })).toBe(0.4);
  expect(book({ page: 0, panel: 9, share: null })).toBe(0);      // saved by an earlier version
  expect(book(null)).toBe(0);
});


test("an author can be called constructor", () => {
  const c = { ...comic("One"), authors: ["constructor"], sorts: {} };
  expect(own({}, "constructor")).toBeUndefined();
  expect(own({ constructor: "x" } as unknown as Record<string, string>, "constructor")).toBe("x");
  expect(sortName(c, "constructor")).toBe("constructor");
  expect(arrangeAuthors([["constructor", [c]], ["Ann Lee", [c]]], "surname", false, "").map(([n]) => n)).toEqual(["constructor", "Ann Lee"]);
});
