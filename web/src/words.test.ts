import { expect, test } from "vitest";
import { oneWord, wiktionary } from "./words";

test("one word, with the marks around it left out", () => {
  expect(["mouse", " mouse, ", "“Don’t”", "well-known", "Müller’s", "naïve"].map(oneWord)).toEqual(["mouse", "mouse", "Don’t", "well-known", "Müller’s", "naïve"]);
});
test("nothing for more than a word, or none", () => {
  expect(["two words", "a\nb", "…", "", "1984", "x".repeat(61)].map(oneWord)).toEqual(["", "", "", "", "", ""]);
});
test("Wiktionary in the language of the book", () => {
  expect(wiktionary("mouse", undefined)).toBe("https://en.wiktionary.org/wiki/mouse");
  expect(wiktionary("été", "fr")).toBe("https://fr.wiktionary.org/wiki/%C3%A9t%C3%A9");
  expect(wiktionary("a/b?c", "en")).toBe("https://en.wiktionary.org/wiki/a%2Fb%3Fc");
});
