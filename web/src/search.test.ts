import { expect, test } from "vitest";
import { fold, matches } from "./search";
import { placeOf } from "./text";

const find = (text: string, words: string, most = 200) => matches(text, fold(text), words, most);
const texts = (text: string, words: string) => find(text, words).map((m) => text.slice(m.start, m.end));

test("capitals and accents do not matter, either way", () => {
  expect(texts("Élan, elan and ELAN", "elan")).toEqual(["Élan", "elan", "ELAN"]);
  expect(texts("The cafe\u0301 is a cafe", "café")).toEqual(["cafe\u0301", "cafe"]);
  expect(texts("Straße, strasse", "straße")).toEqual(["Straße"]);
});

test("quotes, dashes and line breaks do not matter", () => {
  expect(texts("“Don’t\n   go”—she", "don't go\"-she")).toEqual(["Don’t\n   go”—she"]);
  expect(texts("a hy\u00adphen", "hyphen")).toEqual(["hy\u00adphen"]);
});

test("letters outside the basic plane keep the places right", () => {
  expect(texts("😀😀 word 😀 word", "word")).toEqual(["word", "word"]);
  expect(texts("ﬁne print", "print")).toEqual(["print"]);
  expect(texts("東京の夜", "の夜")).toEqual(["の夜"]);
});

test("nothing to look for finds nothing, and there is an end", () => {
  expect(find("some text", "  ")).toEqual([]);
  expect(find("some text", "\u0301")).toEqual([]);
  expect(find("a ".repeat(500), "a", 20)).toHaveLength(20);
});

test("what is around it ends at a word", () => {
  const [m] = find(`${"before ".repeat(20)}here${" after".repeat(20)}`, "here");
  expect(m!.before.startsWith("…before")).toBe(true);
  expect(m!.before.endsWith("before ")).toBe(true);
  expect(m!.after).toMatch(/^( after)+…$/);
  expect(find("just here", "here")[0]).toMatchObject({ before: "just ", text: "here", after: "" });
});

test("a highlight is found again when the text has moved", () => {
  expect(placeOf("one two three", { start: 4, end: 7, text: "two" })).toEqual({ start: 4, end: 7 });
  expect(placeOf("two. a one two three", { start: 13, end: 16, text: "two" })).toEqual({ start: 11, end: 14 });
  expect(placeOf("one three", { start: 4, end: 7, text: "two" })).toBeNull();
});
