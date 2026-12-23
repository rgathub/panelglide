import { expect, test } from "vitest";
import { credited, fitting, type Found, fromNames, gather, place, toSend, typed, wrong } from "./gather";

const f = (path: string): Found => {
  const at = path.lastIndexOf("/") + 1;
  return { folder: path.slice(0, at), file: new File(["x"], path.slice(at)) };
};
const sorted = (...paths: string[]) => {
  const { groups, unused } = gather(paths.map(f));
  return [groups.map((g) => [g.folder + g.file.name, g.cover?.name, g.opf?.name]), unused.map((u) => u.folder + u.file.name)];
};

test("a comic with its cover and details is one", () => {
  expect(sorted("cover.jpg", "Lost Girls.CBR", "metadata.opf")).toEqual([[["Lost Girls.CBR", "cover.jpg", "metadata.opf"]], []]);
  expect(sorted("a.cbz", "front.PNG", "book.opf", "notes.txt")).toEqual([[["a.cbz", "front.PNG", "book.opf"]], ["notes.txt"]]);
  expect(sorted("a.cbz", "1.jpg", "2.jpg", "cover.jpg")).toEqual([[["a.cbz", "cover.jpg", undefined]], ["1.jpg", "2.jpg"]]);
  expect(sorted("a.cbz", "1.jpg", "2.jpg")[0]).toEqual([["a.cbz", undefined, undefined]]);
});
test("a tree gives one for each folder", () => {
  expect(sorted("A/One (1)/1.cbz", "A/One (1)/cover.jpg", "A/Two (2)/2.cbz", "A/Two (2)/metadata.opf", "metadata.db")).toEqual([
    [["A/One (1)/1.cbz", "cover.jpg", undefined], ["A/Two (2)/2.cbz", undefined, "metadata.opf"]], ["metadata.db"]]);
});
test("several comics in a folder share nothing", () => {
  expect(sorted("S/1.cbz", "S/2.cbz", "S/cover.jpg")).toEqual([[["S/1.cbz", undefined, undefined], ["S/2.cbz", undefined, undefined]], ["S/cover.jpg"]]);
});
test("files of the system are not mentioned", () => {
  expect(sorted("A/.DS_Store", "A/Thumbs.db", "__MACOSX/a.cbz", "A/@eaDir/b.jpg", ".hidden/c.cbz", "A/desktop.ini")).toEqual([[], []]);
});
test("names", () => {
  expect(fromNames("", "Saga_v02.cbz")).toEqual({ title: "Saga v02", authors: [], series: "Saga", series_index: 2 });
  expect(fromNames("Alan Moore/Lost Girls, Vol 1 (12)/", "Lost Girls - Alan Moore.cbr")).toEqual({ title: "Lost Girls, Vol 1", authors: ["Alan Moore"], series: "Lost Girls", series_index: 1 });
  expect(fromNames("Batman (2016)/", "Batman - Year One.cbr")).toMatchObject({ title: "Batman - Year One", authors: [] });
  expect(fromNames("Comics/Batman (2016)/", "Batman 001.cbz")).toMatchObject({ title: "Batman 001", authors: [] });
  expect(fromNames("Downloads/Mine/", "A - B.cbz")).toEqual({ title: "A - B", authors: [], series: "", series_index: null });
});
test("an author at the end of a name, if known", () => {
  const known = fromNames("", "Saga v02 - Some One.cbz");
  expect(known).toMatchObject({ title: "Saga v02 - Some One", series: "Saga", series_index: 2 });
  expect(credited(known, ["Other", "Some one"])).toEqual({ title: "Saga v02", authors: ["Some one"], series: "Saga", series_index: 2 });
  expect(credited(known, ["Other"])).toBe(known);
  expect(credited(fromNames("", "Year One - Some One.cbz"), ["Some One"]).authors).toEqual([]);
});
test("only what was typed counts as typed", () => {
  const known = { title: "A", authors: ["Moore, Alan"], series: "", series_index: null };
  expect(typed(known).authors).toBe('"Moore, Alan"');
  expect(toSend(known, typed(known))).toEqual({ ...known, guessed: ["title", "authors", "series", "series_index"] });
  expect(toSend(known, { title: " B ", authors: "X, Y", series: "S", series_index: "1.5" })).toEqual({ title: "B", authors: ["X", "Y"], series: "S", series_index: 1.5, guessed: [] });
});
test("what is wrong", () => {
  const fields = { title: "A", authors: "", series: "", series_index: "" };
  expect([wrong(fields), wrong({ ...fields, series_index: "0.5" })]).toEqual(["", ""]);
  expect(wrong({ ...fields, title: " " })).toMatch("title");
  for (const n of ["x", "-1", "100001"]) expect(wrong({ ...fields, series_index: n })).toMatch("number");
});
test("the folder, as the server names it", () => {
  const at = (title: string, authors: string, series: string) => place({ title, authors, series, series_index: "" });
  expect(at("Lost Girls 1", "Alan Moore", "Lost Girls")).toBe("Alan Moore/Lost Girls/Lost Girls 1/");
  expect(at("../../x", "..", "a/b\\c")).toBe("a_b_c/_.._x/");
  expect(at("What?", "A: B, C", ". .")).toBe("A_ B, C/What_/");
});

test("an author with a comma stays one when another is added", () => {
  const known = { title: "A", authors: ["Moore, Alan"], series: "", series_index: null }, fields = typed(known);
  expect(toSend(known, { ...fields, authors: `${fields.authors}, Bo` }).authors).toEqual(["Moore, Alan", "Bo"]);
});
test("details from a file fit what the server takes", () => {
  const long = fitting({ title: "😀".repeat(600), series: "s".repeat(600), authors: Array.from({ length: 150 }, () => "a".repeat(300)), series_index: 2 });
  expect([[...long.title!].length, long.series!.length, long.authors!.length, long.authors![0]!.length, long.series_index]).toEqual([500, 500, 100, 200, 2]);
  expect(fitting({ title: "A" })).toEqual({ title: "A" });
});
