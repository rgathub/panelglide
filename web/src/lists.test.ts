import { beforeEach, expect, test, vi } from "vitest";
import { listFor, moved, nextIn, withGaps } from "./lists";
import type { Collection } from "./types";

const gap = (id: number, at: number) => ({ id, at, series: "Saga", number: String(id), volume: "", year: "" });
const war: Collection = { id: "w", name: "War", comics: ["a", "b", "c"], shared: false, owner: null, gaps: [gap(1, 0), gap(2, 2), gap(3, 2), gap(4, 3)] };

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal("sessionStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => kept.set(k, v), removeItem: (k: string) => kept.delete(k) });
});

test("the next one is that of the list, also across series", () => {
  expect(nextIn([war], "w", "a")).toEqual({ name: "War", next: ["b", "c"] });
  expect(nextIn([war], "w", "c")).toEqual({ name: "War", next: [] });
  expect(nextIn([war], "w", "x")).toBeNull();
  expect(nextIn([war], "gone", "a")).toBeNull();
});

test("a list is read on from while only its titles are open", () => {
  moved(["collections", "w"]);
  moved(["comic", "a"]);
  moved(["read", "a"]);
  moved(["edit", "a"]);
  expect(listFor()).toBe("w");
  moved(["library"]);
  expect(listFor()).toBeNull();
  moved(["collections", "w"]);
  moved(["collections"]);
  expect(listFor()).toBeNull();
});

test("gaps are shown where they belong", () => {
  expect(withGaps(["a", "b", "c"], war.gaps).map((x) => (typeof x === "string" ? x : x.id))).toEqual([1, "a", "b", 2, 3, "c", 4]);
  expect(withGaps([], war.gaps)).toHaveLength(4);
});
