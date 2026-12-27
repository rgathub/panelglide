import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { dropPlace, keepPlace, Keeper, unsaved } from "./place";

let ids: string[], repeats: string[], calls: unknown[][], fail: boolean, saved: boolean[], keeper: Keeper;
const answer = (...call: unknown[]) => { calls.push(call); return fail ? Promise.reject(new Error("offline")) : Promise.resolve(); };
const at = (page: number, panel = 0) => ({ page, panel });
const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms);
const of = (kind: string) => calls.filter((c) => c[0] === kind).map((c) => c.slice(1));

beforeEach(() => {
  vi.useFakeTimers();
  ids = []; repeats = []; calls = []; fail = false; saved = [];
  keeper = new Keeper("a", {
    place: (spot) => answer("place", spot), finished: () => answer("finished"),
    reading: (seconds, pages, id, again) => { ids.push(id); if (again) repeats.push(id); return answer("reading", seconds, pages); },
  }, (value) => saved.push(value));
});
afterEach(() => { keeper.close(); vi.useRealTimers(); });

test("saves half a second after the last move, once", async () => {
  keeper.moved(at(0, 1)); await wait(400);
  keeper.moved(at(0, 2)); await wait(499);
  expect(of("place")).toEqual([]);
  await wait(5000);
  expect(of("place")).toEqual([[at(0, 2)]]);
});
test("saves at once when hidden or closed", async () => {
  keeper.moved(at(1)); keeper.hidden();
  expect(of("place")).toEqual([[at(1)]]);
  await wait(1);
  keeper.shown(); keeper.moved(at(2)); keeper.close();
  expect(of("place")).toEqual([[at(1)], [at(2)]]);
});
test("a failed save is tried again after 2, 4, 8, then every 30 seconds, with the newest place only", async () => {
  fail = true;
  keeper.moved(at(1)); await wait(500);
  expect(saved).toEqual([false]);
  for (const [seconds, tries] of [[2, 2], [4, 3], [8, 4], [30, 5], [30, 6]] as const) {
    await wait(seconds * 1000 - 10);
    expect(of("place").length).toBe(tries - 1);
    await wait(10);
    expect(of("place").length).toBe(tries);
  }
  keeper.moved(at(2)); fail = false;
  await wait(500);
  expect(of("place").at(-1)).toEqual([at(2)]);
  expect(saved).toEqual([false, true]);
  await wait(60_000);
  expect(of("place").length).toBe(7);
});
test("a place still waits its turn behind one being sent", async () => {
  let done = () => {};
  const sent: number[] = [];
  const slow = new Keeper("b", { place: (s) => { sent.push(s.page); return new Promise<void>((r) => { done = r; }); },
    finished: async () => { sent.push(-1); }, reading: async () => {} }, () => {});
  slow.moved(at(1)); await wait(500);
  slow.moved(at(2)); await wait(500);
  slow.finish(); await wait(1);
  expect(sent).toEqual([1]);
  done(); await wait(1);
  expect(sent).toEqual([1, -1]);
  slow.close();
});
test("finish drops a waiting place, and nothing follows unless the reader moves again", async () => {
  keeper.moved(at(9)); keeper.finish(); await wait(5000);
  keeper.hidden();
  expect(of("place")).toEqual([]);
  expect(of("finished").length).toBe(1);
  keeper.shown(); keeper.moved(at(8)); await wait(500);
  expect(of("place")).toEqual([[at(8)]]);
});
test("counts time only while visible, and stops 2 minutes after the last input", async () => {
  keeper.active(); await wait(30_000);
  keeper.hidden(); await wait(600_000);
  keeper.shown(); await wait(600_000);
  keeper.hidden();
  const total = of("reading").reduce((sum, [seconds]) => sum + (seconds as number), 0);
  expect(total).toBeCloseTo(150);
});
test("sends reading time each minute and on close, and keeps it if sending fails", async () => {
  keeper.moved(at(1)); keeper.moved(at(2)); fail = true;
  await wait(60_000);
  expect(of("reading")).toEqual([[60, 2]]);
  fail = false;
  await wait(60_000);
  expect(of("reading")[1]).toEqual([60, 2]);      // the same again: the server may have it, and only the answer was lost
  expect(ids[1]).toBe(ids[0]);
  expect(repeats).toEqual([ids[0]]);
  keeper.active(); await wait(10_000); keeper.close();
  expect(of("reading")[2]).toEqual([70, 0]);
  expect(ids[2]).not.toBe(ids[0]);
});
test("on leaving, what failed and what is new both go out", async () => {
  keeper.moved(at(1)); fail = true;
  await wait(60_000);
  fail = false; await wait(10_000);
  keeper.close();
  expect(of("reading")).toEqual([[60, 1], [60, 1], [10, 0]]);
  expect(new Set(ids).size).toBe(2);
});
test("a comic finished without a connection says when", async () => {
  const when: number[] = [];
  let down = true;
  const other = new Keeper("c", { place: async () => {}, reading: async () => {},
    finished: async (time) => { when.push(time); if (down) throw new Error("offline"); } }, () => {});
  const now = Date.now();
  other.finish(); await wait(1000); down = false; await wait(5000);
  expect(when).toEqual([now, now]);
  other.close();
});
test("opening a comic without moving saves no place", async () => {
  await wait(10_000); keeper.hidden(); keeper.close();
  expect(of("place")).toEqual([]);
});
test("an unsaved place moves on to the next reader of the same comic", async () => {
  fail = true;
  keeper.moved(at(3)); await wait(500);
  keeper.close(); await wait(1);
  expect(unsaved("a")).toEqual(at(3));
  expect(unsaved("other")).toBe(null);
  const sent: unknown[] = [], heard: boolean[] = [];
  const second = new Keeper("a", { place: async (spot, when) => { sent.push(spot, when); }, finished: async () => { sent.push("finished"); },
    reading: async () => {} }, (value) => heard.push(value));
  const before = calls.length;
  await wait(60_000);
  expect(of("place").length + of("reading").length).toBe(calls.length);
  expect(calls.length).toBe(before);
  expect(sent[0]).toEqual(at(3));
  expect(Date.now() - (sent[1] as number)).toBeGreaterThanOrEqual(60_500);
  expect(heard).toEqual([false, true]);
  expect(unsaved("a")).toBe(null);
  second.close();
});
test("a dropped place is not sent again", async () => {
  fail = true;
  keeper.moved(at(3)); await wait(500); keeper.close(); await wait(1);
  dropPlace("a"); fail = false;
  const before = of("place").length;
  await wait(60_000);
  expect(of("place").length).toBe(before);
});
test("pages passed with the slider are not counted as read", async () => {
  for (let page = 1; page < 50; page++) { keeper.looked(page); keeper.moved(at(page), false); }
  keeper.moved(at(50)); await wait(60_000);
  expect(of("reading")).toEqual([[60, 2]]);      // the one the slider was left on, and the next
  expect(of("place").at(-1)).toEqual([at(50)]);
});
test("a page reached with the slider counts once it is read", async () => {
  keeper.moved(at(1));
  keeper.looked(30); keeper.moved(at(30), false);
  keeper.moved(at(30, 1)); keeper.moved(at(30, 2)); await wait(60_000);
  expect(of("reading")).toEqual([[60, 2]]);
  keeper.looked(40); keeper.looked(30); keeper.moved(at(30, 3)); await wait(60_000);
  expect(of("reading").at(-1)![1]).toBe(0);       // back where it was: nothing new
  keeper.looked(40); keeper.finish(); await wait(60_000);
  expect(of("reading").at(-1)![1]).toBe(1);
});
test("two pages side by side both count as read", async () => {
  keeper.moved(at(1), true, 2); keeper.moved(at(1, 0), true, 2); keeper.moved(at(3), true, 2);
  keeper.looked(7, 2); keeper.moved(at(9), true, 1);
  await wait(2000); keeper.close();
  expect(of("reading").map((r) => r[1])).toEqual([7]);
});

test("taking back a finish is sent before what is read after it", async () => {
  const sent: unknown[] = []; let fail = true;
  const answer = (what: unknown) => { sent.push(what); return fail ? Promise.reject(new Error("away")) : Promise.resolve(); };
  const make = () => new Keeper("undoing", { place: answer, finished: () => answer("finished"), reading: () => Promise.resolve() }, () => {});
  const first = make(), undo = { page: 18, panel: 0, undo: true };
  first.moved({ page: 17, panel: 0 });
  first.moved(undo, false);
  await vi.advanceTimersByTimeAsync(600);
  expect(sent).toEqual([undo]);
  first.close();
  const next = make();
  next.moved({ page: 19, panel: 0 });
  expect(unsaved("undoing")).toEqual({ page: 19, panel: 0 });
  next.finish();
  fail = false; sent.length = 0;
  await vi.advanceTimersByTimeAsync(40_000);
  expect(sent).toEqual([undo, "finished"]);
  expect(unsaved("undoing")).toBe(null);
  next.close();
});

test("nothing is saved of what is read in private, and what was read before is", async () => {
  keeper.moved(at(3)); await wait(5000);
  keeper.moved(at(4)); keeper.silent(true); await wait(1);
  expect(of("place")).toEqual([[at(3)], [at(4)]]);
  expect(of("reading").length).toBe(1);
  keeper.moved(at(5)); keeper.looked(8); keeper.active(); await wait(90_000);
  keeper.finish(); keeper.hidden(); await wait(1);
  expect(of("place").length).toBe(2);
  expect(of("reading").length).toBe(1);
  expect(of("finished")).toEqual([]);
  expect(unsaved("a")).toBeNull();
});
test("saving goes on after reading in private, without the time in between", async () => {
  keeper.silent(true); await wait(60_000);
  keeper.silent(false); keeper.moved(at(6)); await wait(10_000); keeper.hidden();
  expect(of("place")).toEqual([[at(6)]]);
  expect(of("reading")).toEqual([[10, 1]]);
});
test("taking back a finish on a connection that hangs goes on trying", async () => {
  const limit = vi.spyOn(AbortSignal, "timeout").mockImplementation(() => AbortSignal.abort(new DOMException("", "TimeoutError")));
  vi.stubGlobal("fetch", (_: string, { signal }: RequestInit) => new Promise((_, no) => { if (signal?.aborted) no(signal.reason); }));
  const kept = keepPlace("a", at(3));
  await wait(1000);
  await kept;
  expect(limit).toHaveBeenCalledWith(15_000);
  expect(of("place")).toEqual([[{ ...at(3), undo: true }]]);
  limit.mockRestore();
  vi.unstubAllGlobals();
});
