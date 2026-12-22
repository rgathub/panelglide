import { beforeEach, expect, test } from "vitest";
import { dayOf, type Job, overlay, Queue } from "./queue";
import type { OpenComic } from "./types";

let kept: Map<string, string>, sent: Job[], answer: () => Promise<unknown>, queue: Queue;
const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => { kept.set(k, v); }, removeItem: (k: string) => { kept.delete(k); } };
const place = (page: number, at: number): Job => ({ kind: "place", comic: "a", spot: { page, panel: 0 }, at });
const read = (seconds: number, pages = 1, day = "2026-12-20"): Job => ({ kind: "reading", comic: "a", day, seconds, pages });
beforeEach(() => {
  kept = new Map(); sent = []; answer = () => Promise.resolve();
  queue = new Queue(store, (job) => { sent.push(job); return answer(); }, (e) => (e as Error).message === "never");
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
