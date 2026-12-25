import { afterEach, describe, expect, it, vi } from "vitest";
import { languages, named, nameIn } from "./languages";

afterEach(() => vi.restoreAllMocks());

describe("the names of languages", () => {
  it("are those of the browser", () => {
    expect(named("nl")).toBe("Dutch");
    expect(nameIn("nl", "nl")).toBe("Nederlands");
  });
  it("are in English where the browser has none, as Chrome for these", () => {
    vi.spyOn(Intl.DisplayNames.prototype, "of").mockImplementation((code) => code);
    expect(named("bo")).toBe("Tibetan");
    expect(nameIn("bo", "bo")).toBe("Tibetan");
    expect(languages([]).find(([code]) => code === "vo")).toEqual(["vo", "Volapük"]);
  });
  it("are the code if nothing is known, or it is not one", () => {
    vi.spyOn(Intl.DisplayNames.prototype, "of").mockImplementation((code) => code);
    expect(named("xx")).toBe("xx");
    vi.restoreAllMocks();
    expect(named("not a code")).toBe("not a code");
    expect(nameIn("not a code", "constructor")).toBe("constructor");
  });
});
