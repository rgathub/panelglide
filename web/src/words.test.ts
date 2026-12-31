import { expect, test } from "vitest";
import { oneWord, wiktionary } from "./words";

test("one word, with the marks around it left out", () => {
  expect(["mouse", " mouse, ", "“Don’t”", "well-known", "Müller’s", "naïve"].map(oneWord)).toEqual(["mouse", "mouse", "Don’t", "well-known", "Müller’s", "naïve"]);
});
test("nothing for more than a word, or none", () => {
  expect(["two words", "a\nb", "…", "", "1984", "x".repeat(61)].map(oneWord)).toEqual(["", "", "", "", "", ""]);
});
test("a very long selection is no word, and that is known at once", () => {
  const began = performance.now();
  expect(oneWord("a" + ",".repeat(200_000) + "a")).toBe("");
  expect(performance.now() - began).toBeLessThan(500);
});
test("Wiktionary in the language of the book", () => {
  expect(wiktionary("mouse", undefined)).toBe("https://en.wiktionary.org/wiki/mouse");
  expect(wiktionary("été", "fr")).toBe("https://fr.wiktionary.org/wiki/%C3%A9t%C3%A9");
  expect(wiktionary("a/b?c", "en")).toBe("https://en.wiktionary.org/wiki/a%2Fb%3Fc");
});
