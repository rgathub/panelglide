import { afterEach, expect, test, vi } from "vitest";

let closing = () => {};
vi.stubGlobal("addEventListener", (name: string, act: () => void) => { if (name === "pagehide") closing = act; });
const { mark, patiently, pause, setLight } = await import("./kept");

afterEach(() => { vi.unstubAllGlobals(); });
const tick = () => new Promise((r) => setTimeout(r));

/** A server that answers when it is told to. */
function slow() {
  const sent: [string, string, (status: number) => void][] = [];
  vi.stubGlobal("fetch", (path: string, { method, body }: RequestInit) => new Promise((done) => {
    sent.push([`${method} ${path}`, String(body ?? ""), (status) => done(new Response(status === 204 ? null : JSON.stringify({ detail: "No" }), { status }))]);
  }));
  return sent;
}

test("a note goes after the bookmark it belongs to, or the empty one could come last and win", async () => {
  const sent = slow(), both = [mark("a", 0, 9, ""), mark("a", 0, 9, "Here")];
  await tick();
  expect(sent.map(([, body]) => body)).toEqual(['{"note":""}']);
  const other = mark("a", 1, 0, "");      // another one does not wait
  await tick();
  expect(sent.length).toBe(2);
  sent[0]![2](204);
  await tick();
  expect(sent[2]!.slice(0, 2)).toEqual(["PUT /api/comics/a/bookmarks/0/9", '{"note":"Here"}']);
  sent[1]![2](204); sent[2]![2](204);
  await Promise.all([...both, other]);
});
test("the next change of a bookmark is sent also when the one before failed", async () => {
  const sent = slow(), first = mark("b", 0, 9, "").catch((e) => e.message), second = mark("b", 0, 9, null);
  await tick();
  expect(sent.length).toBe(1);
  sent[0]![2](500);
  expect(await first).toBe("No");
  await tick();
  expect(sent[1]![0]).toBe("DELETE /api/comics/b/bookmarks/0/9");
  sent[1]![2](204);
  await second;
});
test("changes of a highlight go one after the other", async () => {
  const sent = slow(), light = { id: "x", note: "" } as Parameters<typeof setLight>[2], both = [setLight("a", "x", light), setLight("a", "x", null)];
  await tick();
  expect(sent.length).toBe(1);
  sent[0]![2](204);
  await tick();
  expect(sent[1]![0]).toBe("DELETE /api/comics/a/highlights/x");
  sent[1]![2](204);
  await Promise.all(both);
});
test("a note that waits is sent when the page closes", async () => {
  const sent = slow(), both = [mark("c", 0, 9, ""), mark("c", 0, 9, "Here")];
  await tick();
  closing();
  await Promise.resolve();
  expect(sent.map(([, body]) => body)).toEqual(['{"note":""}', '{"note":"Here"}']);
  for (const [, , answer] of sent) answer(204);
  await Promise.all(both);
  expect(sent.length).toBe(2);
});
test("a download waits while the server is busy", async () => {
  const waited: number[] = [], wait = async (ms: number) => { waited.push(ms); };
  let n = 0;
  const answer = (busy: number) => async () => new Response("", { status: n++ < busy ? 429 : 200 });
  expect((await patiently(answer(2), () => {}, wait)).status).toBe(200);
  expect(waited).toEqual([2000, 4000]);
  n = 0;
  expect((await patiently(answer(99), () => {}, wait)).status).toBe(429);
  expect(n).toBe(11);
  n = 0;
  await expect(patiently(answer(1), () => { throw new Error("stopped"); }, wait)).rejects.toThrow("stopped");
});
test("a pause ends when the download is stopped", async () => {
  const stop = new AbortController(), began = Date.now(), waiting = pause(60_000, stop.signal);
  stop.abort();
  await waiting;
  await pause(60_000, stop.signal);
  expect(Date.now() - began).toBeLessThan(5000);
});
