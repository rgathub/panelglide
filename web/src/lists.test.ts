import { beforeEach, expect, test, vi } from "vitest";
import { keepOrder, listFor, moved, nextIn, orderOf, withGaps } from "./lists";
import type { Collection } from "./types";

const gap = (id: number, at: number) => ({ id, at, series: "Saga", number: String(id), volume: "", year: "" });
const war: Collection = { id: "w", name: "War", comics: ["a", "b", "c"], shared: false, owner: null, library: "main", gaps: [gap(1, 0), gap(2, 2), gap(3, 2), gap(4, 3)] };

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal("sessionStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => kept.set(k, v), removeItem: (k: string) => kept.delete(k) });
});

test("the next one is that of the list, also across series", () => {
  expect(nextIn(war, "a")).toEqual({ name: "War", next: ["b", "c"] });
  expect(nextIn(war, "c")).toEqual({ name: "War", next: [] });
  expect(nextIn(war, "x")).toBeNull();
  expect(nextIn(undefined, "a")).toBeNull();
  expect(nextIn(null, "a")).toBeNull();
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

test("the order of one that fills itself stays while it is read, also when a title left it", () => {
  moved(["collections", "d"]);
  keepOrder("d", "Unread", ["a", "b", "c"], 0);
  moved(["read", "a"]);
  expect(nextIn(orderOf("d"), "a")).toEqual({ name: "Unread", next: ["b", "c"] });
  expect(orderOf("other")).toBeNull();
  moved(["library"]);
  expect(orderOf("d")).toBeNull();
});

test("the page to make one is no collection", () => {
  moved(["collections", "w"]);
  moved(["collections", "new"]);
  expect(listFor()).toBeNull();
});

test("an order that does not fit is kept from where one reads, or not at all", () => {
  const kept = new Map<string, string>();
  const small = (most: number) => vi.stubGlobal("sessionStorage", { getItem: (k: string) => kept.get(k) ?? null, removeItem: (k: string) => kept.delete(k),
    setItem: (k: string, v: string) => { if (v.length > most) throw new Error("full"); kept.set(k, v); } });
  const all = Array.from({ length: 7400 }, (_, i) => `t${i}`);
  small(10_000);
  keepOrder("d", "Long", all, 7000);
  expect(orderOf("d")!.comics).toEqual(all.slice(7000, 7500));
  keepOrder("d", "Long", all, 100);
  expect(orderOf("d")!.comics).toEqual(all.slice(100, 600));
  small(5);
  keepOrder("d", "Long", all, 0);
  expect(orderOf("d")).toBeNull();
});

test("what another version kept is not trusted", () => {
  for (const broken of ["{", "null", "[]", '{"id":"d"}', '{"id":"d","name":"x","comics":5}']) {
    sessionStorage.setItem("panelglide-order", broken);
    expect(orderOf("d")).toBeNull();
  }
});
