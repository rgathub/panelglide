import { beforeAll, beforeEach, expect, test, vi } from "vitest";
import type { Settings } from "./settings";

let T: typeof import("./travel"), S: typeof import("./settings"), A: typeof import("./api");
const asked: { body: Record<string, unknown> }[] = [];
let answer: (body: Record<string, unknown>) => Promise<unknown>;
beforeAll(async () => {
  const el = { style: { removeProperty() {}, setProperty() {} }, dataset: {}, toggleAttribute() {} };
  vi.stubGlobal("document", { body: el, documentElement: el, querySelector: () => null });
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem() {} });
  A = await import("./api");
  vi.spyOn(A, "api").mockImplementation(((_: string, { body }: { body: Record<string, unknown> }) => { asked.push({ body }); return answer(body); }) as typeof A.api);
  S = await import("./settings");
  T = await import("./travel");
});
beforeEach(() => { asked.length = 0; });
const local = (change: Partial<Settings> = {}): Settings => ({ ...S.DEFAULTS, user: "me", ...change });
const server = (change: Partial<Settings> = {}) => T.travels(local(change));
const book = (change: Partial<Settings["book"]>) => ({ ...S.DEFAULTS.book, ...change });

test("text and cover size stay on the device", () => {
  expect(T.travels(local())).not.toHaveProperty("covers");
  expect(T.travels(local()).book).not.toHaveProperty("size");
});
test("the first device with choices of its own gives them to the account", () => {
  expect(T.meet(local({ shelves: "wood" }), "me", null).send).toBe(true);
  expect(T.meet(local(), "me", null).send).toBe(false);
});
test("the language goes with the account", () => {
  expect(T.meet(local(), "me", server({ language: "hi" })).change).toMatchObject({ language: "hi" });
  expect(T.meet(local({ base: server(), language: "hi" }), "me", server()).send).toBe(true);
});
test("a new device takes what the account has", () => {
  const { change, send } = T.meet(local({ book: book({ size: 6 }) }), "me", server({ shelves: "wood", book: book({ size: 1, font: "lora" }) }));
  expect(send).toBe(false);
  expect(change).toMatchObject({ shelves: "wood", book: { font: "lora", size: 6 } });
});
test("a device that was set up another way before stays apart", () => {
  expect(T.meet(local({ shelves: "wood" }), "me", server({ view: "scroll" }))).toEqual({ change: { apart: true }, send: false });
  expect(T.meet(local({ shelves: "wood", apart: true }), "me", server({ view: "scroll" }))).toEqual({ change: {}, send: false });
});
test("what was changed here and what was changed elsewhere both count", () => {
  const { change, send } = T.meet(local({ base: server(), view: "scroll", book: book({ font: "lora" }) }), "me", server({ shelves: "midnight", book: book({ paper: "sepia" }) }));
  expect(change).toMatchObject({ shelves: "midnight", view: "scroll", book: { font: "lora", paper: "sepia" } });
  expect(send).toBe(true);
});
test("a server restored from a copy counts too", () => {
  expect(T.meet(local({ base: server({ shelves: "wood" }), shelves: "wood" }), "me", server({ shelves: "midnight" }))).toMatchObject({ change: { shelves: "midnight" }, send: false });
});
test("what the server lacks is as usual", () => {
  expect(T.meet(local(), "me", { shelves: "wood" })).toMatchObject({ change: { shelves: "wood", view: "panels", book: { font: "serif" } }, send: false });
});
test("someone else on this device has their own", () => {
  const theirs = local({ shelves: "wood", view: "two", apart: true });
  expect(T.meet(theirs, "you", server({ shelves: "midnight" })).change).toMatchObject({ shelves: "midnight", apart: false, view: "panels" });
  expect(T.meet(theirs, "you", null)).toMatchObject({ change: { shelves: "slate", view: "panels", apart: false }, send: false });
});
test("only what changed is sent, and the size of text is not", async () => {
  S.remember(local({ base: server() }));
  S.remember({ book: book({ size: 7 }) });
  await T.send();
  expect(asked).toEqual([]);
  answer = async (body) => ({ ...server({ shelves: "midnight" }), ...body });
  S.remember({ view: "scroll" });
  await T.send();
  expect(asked).toEqual([{ body: { view: "scroll" } }]);
  expect(S.settings).toMatchObject({ shelves: "midnight", view: "scroll", book: { size: 7 } });
});
test("a change made while another is sent is sent too", async () => {
  S.remember(local({ base: server() }));
  let has = { ...server() };
  answer = async (body) => { if (asked.length === 1) S.remember({ view: "two" }); return has = { ...has, ...body }; };
  S.remember({ view: "scroll" });
  await T.send();
  expect(asked.map((a) => a.body)).toEqual([{ view: "scroll" }, { view: "two" }]);
  expect(S.settings.view).toBe("two");
});
test("what the server refuses is given up, what does not reach it is kept", async () => {
  S.remember(local({ base: server(), view: "scroll" }));
  answer = () => Promise.reject(new TypeError("no connection"));
  await T.send();
  expect(S.settings.view).toBe("scroll");
  answer = () => Promise.reject(new A.Refused("no", 422));
  await T.send();
  expect(S.settings.view).toBe("panels");
});
test("an answer from before a change was sent does not count", async () => {
  S.remember(local({ base: server(), view: "scroll" }));
  const early = T.asking();
  answer = async (body) => ({ ...server(), ...body });
  await T.send();
  expect([early(), T.asking()()]).toEqual([false, true]);
});
test("a look that is gone is Slate", () => {
  const own = { x1: { name: "Mine", background: "#000000", text: "#ffffff", accent: "#ffffff", shelf: "#333333" } };
  expect(S.lookNow(local({ shelves: "x1", looks: own }), true)).toBe("x1");
  for (const shelves of ["x2", "constructor"]) expect(S.lookNow(local({ shelves, looks: own }), true)).toBe("slate");
  expect([true, false].map((dark) => S.lookNow(local({ follow: true, day: "newsprint", night: "midnight" }), dark))).toEqual(["midnight", "newsprint"]);
});
test("a setting that is newer than what this device remembers is not taken for a change", () => {
  const { ask: _, ...base } = server();
  const met = T.meet(local({ base: base as ReturnType<typeof server> }), "me", { ask: false });
  expect(met.send).toBe(false);
  expect(met.change.ask).toBe(false);
});
