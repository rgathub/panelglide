import { expect, test, vi } from "vitest";
import { Refused } from "./api";
import { type Entry, PIECE, Queue, type Send } from "./upload";

const details = { title: "A", authors: [], series: "", series_index: null, guessed: [] };
const entry = (file: File, beside: Entry["beside"] = []): Entry => ({ file, details, beside });
const file = (name: string, size = 10) => new File([new Uint8Array(size)], name);

/** A server that keeps what it gets. `trouble` is thrown by the call with that number. */
function fake(trouble: Record<number, unknown> = {}) {
  const calls: string[] = [], got = new Map<string, number>();
  let n = 0, ids = 0;
  const call = (text: string) => { calls.push(text); const e = trouble[n++]; if (e) throw e; };
  const send: Send = {
    async start(library, name) { expect(library).toBe("main"); call(`start ${name}`); const id = `${ids++}`; got.set(id, 0); return { id }; },
    async beside(id, name) { call(`beside ${id} ${name}`); },
    async piece(id, at, data) {
      call(`piece ${id} ${at} ${data.size}`);
      if (at === got.get(id)) got.set(id, at + data.size);
      return { received: got.get(id)! };
    },
    async finish(id) { call(`finish ${id}`); return { name: `${id}.cbz`, id, known: false }; },
    async cancel(id) { calls.push(`cancel ${id}`); },
  };
  return { send, calls };
}
const run = (send: Send, ...files: File[]) => {
  const waited: number[] = [];
  const queue = new Queue("main", () => {}, send, async (ms) => { waited.push(ms); });
  queue.add(files.map((f) => entry(f)));
  return { queue, waited, done: () => vi.waitFor(() => expect(queue.left).toBe(false)) };
};
const lost = new TypeError("Failed to fetch");

test("one file after the other, in pieces", async () => {
  const { send, calls } = fake(), { queue, done } = run(send, file("a.cbz", PIECE + 5), file("b.cbz"));
  expect(queue.left).toBe(true);
  await done();
  expect(calls).toEqual(["start a.cbz", `piece 0 0 ${PIECE}`, `piece 0 ${PIECE} 5`, "finish 0", "start b.cbz", "piece 1 0 10", "finish 1"]);
  expect(queue.items.map((i) => [i.state, i.sent, i.answer?.id])).toEqual([["done", PIECE + 5, "0"], ["done", 10, "1"]]);
});
test("goes on after the connection was lost", async () => {
  const { send, calls } = fake({ 1: lost, 2: new Refused("busy", 502), 4: lost }), { queue, waited, done } = run(send, file("a.cbz"));
  await done();
  expect(calls).toEqual(["start a.cbz", "piece 0 0 10", "piece 0 0 10", "piece 0 0 10", "finish 0", "finish 0"]);
  expect(waited).toEqual([2000, 4000, 2000]);
  expect(queue.items[0]!.state).toBe("done");
});
test("goes on after a proxy did not find the server", async () => {
  const away = new Refused("The server answered 404", 404, undefined, undefined, true);
  const { send, calls } = fake({ 1: away, 2: away }), { queue, done } = run(send, file("a.cbz"));
  await done();
  expect(calls).toEqual(["start a.cbz", "piece 0 0 10", "piece 0 0 10", "piece 0 0 10", "finish 0"]);
  expect(queue.items[0]!.state).toBe("done");
});
test("goes on when the server is busy, and keeps what is there if it stays so", async () => {
  const busy = new Refused("The server is busy. Try again in a moment", 429);
  const one = fake({ 2: busy, 3: busy }), first = run(one.send, file("a.cbz"));
  await first.done();
  expect(one.calls).toEqual(["start a.cbz", "piece 0 0 10", "finish 0", "finish 0", "finish 0"]);
  expect(first.queue.items[0]!.state).toBe("done");
  const two = fake({ 2: busy, 3: busy, 4: busy, 5: busy, 6: busy, 7: busy }), second = run(two.send, file("a.cbz"));
  await second.done();
  expect(second.queue.items[0]).toMatchObject({ state: "failed", again: true });
  expect(two.calls.filter((c) => c.startsWith("cancel"))).toEqual([]);
  second.queue.retry(0);
  await second.done();
  expect(two.calls.slice(8)).toEqual(["finish 0"]);
  expect(second.queue.items[0]!.state).toBe("done");
});
test("too many uploads at once are said at once", async () => {
  const { send, calls } = fake({ 0: new Refused("Too many uploads at once", 429) }), { queue, done } = run(send, file("a.cbz"));
  await done();
  expect(calls).toEqual(["start a.cbz"]);
  expect(queue.items[0]).toMatchObject({ state: "failed", again: true });
});
test("a file that is too large for the proxy is not sent again", async () => {
  const { send, calls } = fake({ 1: new Refused("The server answered 413", 413, undefined, undefined, true) }), { queue, done } = run(send, file("a.cbz"));
  await done();
  expect(calls).toEqual(["start a.cbz", "piece 0 0 10", "cancel 0"]);
  expect(queue.items[0]).toMatchObject({ state: "failed", again: false });
});
test("a piece whose answer was lost is not sent twice into the file", async () => {
  const { send } = fake();
  let first = true;
  const piece = send.piece;
  send.piece = async (id, at, data) => { const r = await piece(id, at, data); if (first) { first = false; throw lost; } return r; };
  const { queue, done } = run(send, file("a.cbz", PIECE + 1));
  await done();
  expect(queue.items[0]!.sent).toBe(PIECE + 1);
});
test("gives up after a while, and tries again when asked", async () => {
  const { send, calls } = fake({ 0: lost, 1: lost, 2: lost, 3: lost, 4: lost, 5: lost }), { queue, done } = run(send, file("a.cbz"), file("b.cbz"));
  await done();
  expect(queue.items.map((i) => [i.state, i.problem, i.again])).toEqual([["failed", "The connection was lost", true], ["done", "", false]]);
  queue.retry(0);
  await done();
  expect(queue.items[0]!.state).toBe("done");
  expect(calls.at(-1)).toBe("finish 1");
});
test("trying again goes on where the connection was lost", async () => {
  const trouble: Record<number, unknown> = {};
  for (let i = 2; i < 8; i++) trouble[i] = lost;
  const { send, calls } = fake(trouble), { queue, done } = run(send, file("a.cbz", PIECE * 2 + 1));
  await done();
  expect(queue.items[0]).toMatchObject({ state: "failed", again: true, sent: PIECE });
  expect(calls.some((c) => c.startsWith("cancel"))).toBe(false);
  calls.length = 0;
  queue.retry(0);
  await done();
  expect(calls).toEqual([`piece 0 ${PIECE} ${PIECE}`, `piece 0 ${PIECE * 2} 1`, "finish 0"]);
  expect(queue.items[0]!.state).toBe("done");
});
test("what could have gone on is given up when the file is removed or the screen is left", async () => {
  const trouble: Record<number, unknown> = {};
  for (let i = 1; i < 7; i++) trouble[i] = lost;
  for (const leave of [(q: Queue) => q.remove(0), (q: Queue) => q.stop()]) {
    const { send, calls } = fake(trouble), { queue, done } = run(send, file("a.cbz"));
    await done();
    leave(queue);
    expect(calls.at(-1)).toBe("cancel 0");
  }
});
test("a file that is refused does not stop the others", async () => {
  const { send } = fake({ 0: new Refused("Only CBZ and CBR files can be uploaded", 422) }), { queue, waited, done } = run(send, file("a.pdf"), file("b.cbz"));
  await done();
  expect(queue.items.map((i) => [i.state, i.again])).toEqual([["failed", false], ["done", false]]);
  expect(waited).toEqual([]);
});
test("a full disk is said at once", async () => {
  const { send, calls } = fake({ 1: new Refused("There is not enough space", 507) }), { queue, waited, done } = run(send, file("a.cbz"));
  await done();
  expect(queue.items[0]).toMatchObject({ state: "failed", again: true, problem: "There is not enough space" });
  expect([waited, calls.at(-1)]).toEqual([[], "cancel 0"]);
});
test("starts again once if the server lost the upload", async () => {
  const gone = new Refused("gone", 404);
  const { send, calls } = fake({ 1: gone }), { queue, done } = run(send, file("a.cbz"));
  await done();
  expect(queue.items[0]!.state).toBe("done");
  expect(calls.filter((c) => c.startsWith("start"))).toHaveLength(2);
  const twice = run(fake({ 1: gone, 3: gone }).send, file("a.cbz"));
  await twice.done();
  expect(twice.queue.items[0]!.state).toBe("failed");
});
test("removing a file or leaving gives up what is on its way", async () => {
  const { send, calls } = fake();
  let go = () => {}, sending = false;
  const held = new Promise<void>((r) => { go = r; }), piece = send.piece;
  send.piece = async (id, at, data) => { sending = true; await held; return piece(id, at, data); };
  const { queue, done } = run(send, file("a.cbz", PIECE * 3), file("b.cbz"));
  await vi.waitFor(() => expect(sending).toBe(true));
  queue.remove(0);
  go();
  await done();
  expect(calls).toEqual(["start a.cbz", "cancel 0", `piece 0 0 ${PIECE}`, "start b.cbz", "piece 1 0 10", "finish 1"]);

  const left = fake();
  left.send.piece = () => new Promise(() => {});
  const other = run(left.send, file("a.cbz"), file("b.cbz"));
  await vi.waitFor(() => expect(left.calls).toEqual(["start a.cbz"]));
  await new Promise((r) => setTimeout(r));
  other.queue.stop();
  expect(left.calls).toEqual(["start a.cbz", "cancel 0"]);
});

const withBoth = (name: string) => entry(file(name), [{ name: "cover.jpg", file: file("front.png") }, { name: "metadata.opf", file: file("book.opf") }]);
test("the cover and details go first, and the comic does without one that is refused", async () => {
  const { send, calls } = fake({ 1: new Refused("This is not a picture", 422) }), queue = new Queue("main", () => {}, send, async () => {});
  expect(queue.add([withBoth("a.cbz")])).toEqual([0]);
  await vi.waitFor(() => expect(queue.left).toBe(false));
  expect(calls).toEqual(["start a.cbz", "beside 0 cover.jpg", "beside 0 metadata.opf", "piece 0 0 10", "finish 0"]);
  expect(queue.items[0]).toMatchObject({ state: "done", notes: ["front.png was not used: This is not a picture"] });
});
test("a cover is sent again after the connection was lost", async () => {
  const { send, calls } = fake({ 1: lost }), queue = new Queue("main", () => {}, send, async () => {});
  queue.add([withBoth("a.cbz")]);
  await vi.waitFor(() => expect(queue.left).toBe(false));
  expect(calls.filter((c) => c.startsWith("beside"))).toEqual(["beside 0 cover.jpg", "beside 0 cover.jpg", "beside 0 metadata.opf"]);
  expect(queue.items[0]).toMatchObject({ state: "done", notes: [] });
});
