import { describe, expect, it, test } from "vitest";
import { listed, neighbours, openedFor, openEdit } from "./opened";

describe("neighbours", () => {
  const opened = { ids: ["a", "b", "c"], from: "#/library" };
  it("has none before the first", () => expect(neighbours(opened, "a")).toEqual({ previous: undefined, next: "b" }));
  it("has both in the middle", () => expect(neighbours(opened, "b")).toEqual({ previous: "a", next: "c" }));
  it("has none after the last", () => expect(neighbours(opened, "c")).toEqual({ previous: "b", next: undefined }));
  it("has none for a comic not in the list", () => expect(neighbours(opened, "z")).toEqual({}));
});

test("a window opened on another comic, from a link, does not use the old list", () => {
  Object.assign(globalThis, { location: { hash: "" } });     // no browser here
  listed(["a", "b"]);
  openEdit("a", "#/library");
  expect(openedFor("b").ids).toEqual(["a", "b"]);
  expect(openedFor("z")).toEqual({ ids: [], from: "#/comic/z" });
});
