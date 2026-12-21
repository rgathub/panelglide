import { describe, expect, it } from "vitest";
import { neighbours } from "./opened";

describe("neighbours", () => {
  const opened = { ids: ["a", "b", "c"], from: "#/library" };
  it("has none before the first", () => expect(neighbours(opened, "a")).toEqual({ previous: undefined, next: "b" }));
  it("has both in the middle", () => expect(neighbours(opened, "b")).toEqual({ previous: "a", next: "c" }));
  it("has none after the last", () => expect(neighbours(opened, "c")).toEqual({ previous: "b", next: undefined }));
  it("has none for a comic not in the list", () => expect(neighbours(opened, "z")).toEqual({}));
});
