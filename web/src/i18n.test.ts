import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { best, blank, check, draft, locale, sorted, speak, t, tongue } from "./i18n";

describe("choosing a language", () => {
  const has = ["en", "de", "fr", "pt-BR", "hi"];
  it("takes the first of the browser's languages that the app has", () => {
    expect(best(["nl", "fr-CA", "de"], has)).toBe("fr");
    expect(best(["hi-IN"], has)).toBe("hi");
  });
  it("takes a relative with a region when there is no closer one", () => expect(best(["pt"], has)).toBe("pt-BR"));
  it("is English when there is none", () => expect(best(["ja"], has)).toBe("en"));
});

describe("texts", () => {
  beforeEach(() => speak("en", {}));
  it("are the English ones without a translation", () => {
    expect(t("Mark as finished")).toBe("Mark as finished");
    speak("de", { Home: "Start" });
    expect(t("Home")).toBe("Start");
    expect(t("Mark as finished")).toBe("Mark as finished");
  });
  it("may have full stops and colons in them", () => {
    speak("de", { "Note: a. b": "Hinweis: a. b" });
    expect(t("Note: a. b")).toBe("Hinweis: a. b");
  });
  it("hold values as they are", () => expect(t("Delete {{name}}", { name: "<b> & co" })).toBe("Delete <b> & co"));
  it("do not read a value as something else", () => expect(t("Delete {{name}}", { name: "$t(Home) {{name}} $&" })).toBe("Delete $t(Home) {{name}} $&"));
  it("write numbers as the language does", () => {
    speak("de", { "{{count}} titles_other": "{{count}} Titel" });
    expect(t("{{count}} titles", { count: 21255 })).toBe("21.255 Titel");
  });
  it("follow the English number", () => {
    expect(t("{{count}} titles", { count: 1 })).toBe("1 title");
    expect(t("{{count}} titles", { count: 21255 })).toBe("21,255 titles");
  });
  it("follow the number of a language with more forms", () => {
    speak("pl", { "{{count}} titles_one": "{{count}} tytuł", "{{count}} titles_few": "{{count}} tytuły", "{{count}} titles_many": "{{count}} tytułów" });
    expect([1, 3, 5].map((count) => t("{{count}} titles", { count }))).toEqual(["1 tytuł", "3 tytuły", "5 tytułów"]);
  });
  it("have the English number when the form is not translated", () => {
    speak("de", {});
    expect(t("{{count}} titles", { count: 1 })).toBe("1 title");
    expect(tongue()).toBe("de");
  });
});

describe("a file of a language", () => {
  const english = { Home: "Home", "Delete {{name}}": "Delete {{name}}", "{{count}} titles_one": "{{count}} title", "{{count}} titles_other": "{{count}} titles" };
  it("starts with every text, and the numbers that the language needs", () => expect(Object.keys(blank("pl", english))).toEqual(
    ["Home", "Delete {{name}}", "{{count}} titles_one", "{{count}} titles_few", "{{count}} titles_many", "{{count}} titles_other"]));
  it("says what is missing, unknown, or lost a value", () => expect(check("de", { Home: "", "Delete {{name}}": "Löschen", Old: "Alt" }, english)).toEqual(
    { missing: ["Home", "{{count}} titles_one", "{{count}} titles_other"], unknown: ["Old"], wrong: ["Delete {{name}}"] }));
});

it("notices a link that was lost in a translation", () => {
  expect(check("de", { "Open <a>Settings</a>": "Einstellungen" }, { "Open <a>Settings</a>": "Open <a>Settings</a>" }).wrong).toEqual(["Open <a>Settings</a>"]);
});

describe("a language that someone adds", () => {
  const english = { Home: "Home", "Delete {{name}}": "Delete {{name}}", "{{count}} titles_one": "{{count}} title", "{{count}} titles_other": "{{count}} titles" };
  it("begins with a file of every text, with what is translated already", () => expect(draft("nl", { Home: "Thuis", Old: "Oud" }, english)).toEqual(
    { Home: "Thuis", "Delete {{name}}": "", "{{count}} titles_one": "", "{{count}} titles_other": "" }));
  it("has only the texts that can be shown", () => expect(sorted("nl", { Home: "Thuis", "Delete {{name}}": "Weg {{naam}}", Old: "Oud", "{{count}} titles_other": " " }, english)).toEqual(
    { good: { Home: "Thuis" }, missing: ["Delete {{name}}", "{{count}} titles_one", "{{count}} titles_other"], unknown: ["Old"], wrong: ["Delete {{name}}"] }));
});

describe("dates and numbers", () => {
  afterEach(() => { vi.unstubAllGlobals(); });
  it("follow the region of the browser, when it is of the same language", () => {
    vi.stubGlobal("navigator", { languages: ["fr-CH", "en-GB"] });
    speak("en", {});
    expect(locale()).toBe("en-GB");
    speak("fr", { "{{count}} titles_other": "{{count}} titres" });
    expect(locale()).toBe("fr-CH");
    speak("de", {});
    expect(locale()).toBe("de");
  });
});
