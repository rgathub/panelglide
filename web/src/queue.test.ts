import { beforeEach, expect, test } from "vitest";
import { dayOf, type Job, move, overlay, Queue } from "./queue";
import type { OpenComic } from "./types";

let kept: Map<string, string>, sent: Job[], ids: string[], answer: () => Promise<unknown>, queue: Queue;
const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => { kept.set(k, v); }, removeItem: (k: string) => { kept.delete(k); } };
const place = (page: number, at: number): Job => ({ kind: "place", comic: "a", spot: { page, panel: 0 }, at });
const read = (seconds: number, pages = 1, day = "2026-12-20"): Job => ({ kind: "reading", comic: "a", day, seconds, pages });
beforeEach(() => {
  kept = new Map(); sent = []; ids = []; answer = () => Promise.resolve();
  queue = new Queue(store, (job) => { const { id, ...rest } = job as Job & { id?: string }; if (id) ids.push(id); sent.push(rest as Job); return answer(); }, (e) => (e as Error).message === "never");
});

test("the newest place wins, and time adds up by day", async () => {
  for (const j of [place(1, 10), place(2, 20), read(30), read(40, 2), read(5, 1, "2026-12-21")]) queue.put(j);
  expect(await queue.flush()).toEqual(new Set(["a"]));
  expect(sent).toEqual([place(2, 20), read(70, 3), read(5, 1, "2026-12-21")]);
  expect(queue.empty).toBe(true);
});
test("stays when the server cannot be reached, also for the next time the app opens", async () => {
  answer = () => Promise.reject(new Error("offline"));
  queue.put(place(1, 10));
  await expect(queue.flush()).rejects.toThrow("offline");
  expect(Object.keys(new Queue(store, answer, () => false).jobs())).toEqual(["place/a"]);
});
test("what the server will never take is dropped", async () => {
  answer = () => Promise.reject(new Error("never"));
  queue.put(place(1, 10));
  await queue.flush();
  expect(queue.empty).toBe(true);
});
test("a long time goes in parts the server takes", async () => {
  queue.put(read(1500, 30));
  await queue.flush();
  expect(sent.map((j) => j.kind === "reading" && [j.seconds, j.pages])).toEqual([[600, 30], [600, 0], [300, 0]]);
});
test("time goes again as it was, when the answer was lost, also after the app was closed", async () => {
  queue.put(read(30));
  answer = () => Promise.reject(new Error("lost"));
  await expect(queue.flush()).rejects.toThrow("lost");
  queue.put(read(20, 2));
  answer = () => Promise.resolve();
  const next = new Queue(store, (job) => { const { id, ...rest } = job as Job & { id?: string }; ids.push(id!); sent.push(rest as Job); return answer(); }, () => false);
  await next.flush();
  expect(sent).toEqual([read(30), read(30), read(20, 2)]);
  expect(ids[1]).toBe(ids[0]);
  expect(ids[2]).not.toBe(ids[0]);
  expect(next.empty).toBe(true);
});
test("time the reader tried to send itself keeps its number", async () => {
  queue.put(read(5));
  queue.put({ ...read(60), id: "a" } as Job); queue.put({ ...read(61), id: "b" } as Job);
  await queue.flush();
  expect(sent).toEqual([read(5), read(60), read(61)]);
  expect(ids.slice(1)).toEqual(["a", "b"]);
});
test("what is added while it is sent is sent too", async () => {
  queue.put(place(1, 10)); queue.put(read(30));
  let first = true;
  answer = async () => { if (first) { first = false; queue.put(place(5, 50)); queue.put(read(20)); } };
  await queue.flush();
  expect(sent.filter((j) => j.kind === "place")).toEqual([place(1, 10), place(5, 50)]);
  expect(sent.reduce((n, j) => n + (j.kind === "reading" ? j.seconds : 0), 0)).toBe(50);
});
test("a comic with what is not sent yet", () => {
  const comic = { id: "a", place: null, finished: 3, updated: 3, bookmarks: [{ page: 4, panel: 0, note: "x", created: 1 }, { page: 6, panel: 0, note: "", created: 1 }] } as unknown as OpenComic;
  queue.put(place(2, 9000));
  queue.put({ kind: "mark", comic: "a", page: 4, panel: 0, note: null, at: 9000 });
  queue.put({ kind: "mark", comic: "a", page: 1, panel: 2, note: "new", at: 9000 });
  queue.put({ kind: "mark", comic: "b", page: 0, panel: 0, note: "other", at: 9000 });
  const now = overlay(comic, queue.jobs());
  expect([now.place, now.finished]).toEqual([{ page: 2, panel: 0 }, null]);
  expect(now.bookmarks.map((m) => [m.page, m.note])).toEqual([[1, "new"], [6, ""]]);
  expect(overlay({ ...comic, updated: 10 }, queue.jobs(), true).place).toEqual({ page: 2, panel: 0 });       // nothing newer can be known; the clock may be slow
  expect(overlay({ ...comic, updated: 10 }, queue.jobs()).finished).toBe(3);       // read on since, on another device
});
test("the day is that of the reader", () => expect(dayOf(new Date(2026, 0, 5, 23, 59))).toBe("2026-01-05"));

test("taking back a finish is sent before what is read after it, and replaces what was read before", async () => {
  const undo: Job = { kind: "place", comic: "a", spot: { page: 18, panel: 0, undo: true }, at: 20 };
  for (const j of [place(17, 10), undo, place(3, 30), place(4, 40)]) queue.put(j);
  expect(queue.undoing("a")).toBe(true);
  expect(overlay({ id: "a", updated: 0, finished: 5, bookmarks: [] } as unknown as OpenComic, queue.jobs())).toMatchObject({ place: { page: 4 }, finished: null });
  await queue.flush();
  expect(sent).toEqual([undo, place(4, 40)]);
  queue.put(undo); queue.put(place(3, 30));
  queue.dropPlace("a");
  expect(queue.empty).toBe(true);
});


test("each user has their own", async () => {
  let who = "a";
  const mine = new Queue(store, (job) => { sent.push(job); return Promise.resolve(); }, () => false, () => `q/${who}`);
  mine.put(place(1, 10));
  who = "b";
  expect(mine.empty).toBe(true);
  await mine.flush();
  expect(sent).toEqual([]);
  who = "a";
  await mine.flush();
  expect(sent).toEqual([place(1, 10)]);
});

test("an older list counts before it is moved, and nothing of either is lost when it is", async () => {
  const send = (job: Job) => { sent.push(job); return Promise.resolve(); };
  const old = new Queue(store, send, () => false, () => "old"), mine = new Queue(store, send, () => false, () => "mine", () => (kept.has("old") ? "old" : null));
  const undo: Job = { kind: "place", comic: "a", spot: { page: 18, panel: 0, undo: true }, at: 20 };
  for (const j of [place(1, 10), read(30)]) old.put(j);
  for (const j of [undo, read(40, 2)]) mine.put(j);
  old.put(place(2, 30));
  expect([Object.keys(mine.jobs()), mine.undoing("a")]).toEqual([["undo/a", "reading/a/2026-12-20", "place/a"], true]);
  move(store, "old", "mine");
  expect(kept.has("old")).toBe(false);
  await mine.flush();
  expect(sent.map((j) => ({ ...j, id: undefined }))).toEqual([undo, read(70, 3), place(2, 30)]);
});
test("time that was on its way in both lists goes again with both numbers", async () => {
  const send = (job: Job) => { sent.push(job); return Promise.resolve(); }, mine = new Queue(store, send, () => false, () => "mine");
  const key = "reading/a/2026-12-20", part = (id: string, seconds: number) => ({ id, seconds, pages: 1 });
  kept.set("old", JSON.stringify({ [key]: { ...read(50, 2), part: part("x", 20) } }));
  kept.set("mine", JSON.stringify({ [key]: { ...read(70, 1), part: part("y", 70) } }));
  move(store, "old", "mine");
  await mine.flush();
  const got = sent.map((j) => j.kind === "reading" ? [j.id, j.seconds, j.pages] : []);
  expect(got).toContainEqual(["x", 20, 1]);
  expect(got).toContainEqual(["y", 70, 1]);
  expect(got.reduce((n, [, s]) => n + Number(s), 0)).toBe(120);
  expect(mine.empty).toBe(true);
});
test("a clock that was set back loses no place when lists are moved", () => {
  const undo: Job = { kind: "place", comic: "a", spot: { page: 18, panel: 0, undo: true }, at: 100 };
  const mine = new Queue(store, answer, () => false, () => "mine");
  mine.put(undo); mine.put(place(3, 40));
  kept.set("old", JSON.stringify({ "mark/b/0/0": { kind: "mark", comic: "b", page: 0, panel: 0, note: "", at: 60 } }));
  move(store, "old", "mine");
  expect(Object.keys(mine.jobs())).toEqual(["mark/b/0/0", "undo/a", "place/a"]);
});
test("what is dropped goes from the older list too", () => {
  const old = new Queue(store, answer, () => false, () => "old"), mine = new Queue(store, answer, () => false, () => "mine", () => "old");
  for (const q of [old, mine]) { q.put(place(1, 10)); q.put(read(30)); }
  mine.dropPlace("a");
  expect(Object.keys(mine.jobs())).toEqual(["reading/a/2026-12-20"]);
  mine.forget("a");
  expect([mine.empty, kept.size]).toEqual([true, 0]);
});
