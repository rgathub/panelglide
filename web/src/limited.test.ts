import { expect, test } from "vitest";
import { limited } from "./limited";

const tick = () => new Promise((r) => setTimeout(r));

test("only so many run at once, and all get their turn", async () => {
  const run = limited(3), ends: (() => void)[] = [];
  let now = 0, most = 0;
  const all = Array.from({ length: 10 }, (_, i) => run(async () => {
    most = Math.max(most, ++now);
    await new Promise<void>((r) => ends.push(r));
    now--;
    if (i === 1) throw new Error("no");       // gives its place back too
    return i;
  }, new AbortController().signal).catch(() => -1));
  for (let i = 0; i < 10; i++) { await tick(); ends[i]!(); }
  expect(await Promise.all(all)).toEqual([0, -1, 2, 3, 4, 5, 6, 7, 8, 9]);
  expect(most).toBe(3);
});

test("one that is not wanted any more never starts", async () => {
  const run = limited(1), gone = new AbortController();
  let end = () => {}, started = false;
  const first = run(() => new Promise<void>((r) => { end = r; }), new AbortController().signal);
  const second = run(async () => { started = true; }, gone.signal).catch(() => "gone");
  const third = run(async () => "third", new AbortController().signal);
  await tick();
  gone.abort();
  end();
  await first;
  expect(await second).toBe("gone");
  expect(await third).toBe("third");
  expect(started).toBe(false);
});
