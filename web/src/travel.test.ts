import { beforeAll, expect, test, vi } from "vitest";
import type { Settings } from "./settings";

let T: typeof import("./travel"), S: typeof import("./settings");
beforeAll(async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem() {} });
  S = await import("./settings");
  T = await import("./travel");
});
const local = (change: Partial<Settings> = {}): Settings => ({ ...S.DEFAULTS, user: "me", ...change });
const server = (change: Partial<Settings> = {}, at = 5) => ({ ...T.travels(local(change)), at });

test("text and cover size stay on the device", () => {
  expect(T.travels(local())).not.toHaveProperty("covers");
  expect(T.travels(local()).book).not.toHaveProperty("size");
});
test("the first device with choices of its own gives them to the account", () => {
  expect(T.meet(local({ shelves: "wood" }), "me", null)).toEqual({ change: {}, send: true });
  expect(T.meet(local(), "me", null)).toEqual({ change: {}, send: false });
});
test("a new device takes what the account has", () => {
  const { change, send } = T.meet(local({ book: { ...S.DEFAULTS.book, size: 6 } }), "me", server({ shelves: "wood", book: { ...S.DEFAULTS.book, size: 1, font: "lora" } }));
  expect(send).toBe(false);
  expect(change).toMatchObject({ shelves: "wood", at: 5, book: { font: "lora", size: 6 } });
});
test("a device that was set up another way before stays apart", () => {
  expect(T.meet(local({ shelves: "wood" }), "me", server({ view: "scroll" }))).toEqual({ change: { apart: true }, send: false });
  expect(T.meet(local({ shelves: "wood" }), "me", server({ shelves: "wood" }))).toMatchObject({ change: { at: 5 }, send: false });
  expect(T.meet(local({ shelves: "wood", apart: true }), "me", server({ view: "scroll" }, 9))).toEqual({ change: {}, send: false });
});
test("the newest counts, and a late answer does not undo a change", () => {
  expect(T.meet(local({ at: 4, shelves: "wood" }), "me", server({ shelves: "midnight" })).change).toMatchObject({ shelves: "midnight", at: 5 });
  expect(T.meet(local({ at: 6, shelves: "wood" }), "me", server({ shelves: "midnight" }))).toEqual({ change: {}, send: false });
  expect(T.meet(local({ at: 4, shelves: "wood", unsent: true }), "me", server({ shelves: "midnight" }))).toEqual({ change: {}, send: true });
});
test("no longer apart takes the account's", () => {
  expect(T.meet(local({ at: -1, shelves: "wood" }), "me", server({ shelves: "midnight" })).change).toMatchObject({ shelves: "midnight" });
  expect(T.meet(local({ at: -1, shelves: "wood" }), "me", null).send).toBe(true);
});
test("someone else on this device has their own", () => {
  const theirs = local({ shelves: "wood", view: "two", apart: true, unsent: true, at: 7 });
  expect(T.meet(theirs, "you", server({ shelves: "midnight" }, 2)).change).toMatchObject({ shelves: "midnight", at: 2, apart: false, unsent: false, view: "panels" });
  expect(T.meet(theirs, "you", null)).toMatchObject({ change: { shelves: "slate", view: "panels", at: 0, apart: false, unsent: false }, send: false });
});
test("a look that is gone is Slate", () => {
  const own = { x1: { name: "Mine", background: "#000000", text: "#ffffff", accent: "#ffffff", shelf: "#333333" } };
  expect(S.lookNow(local({ shelves: "x1", looks: own }), true)).toBe("x1");
  expect(S.lookNow(local({ shelves: "x2", looks: own }), true)).toBe("slate");
  expect([true, false].map((dark) => S.lookNow(local({ follow: true, day: "newsprint", night: "midnight" }), dark))).toEqual(["midnight", "newsprint"]);
});
