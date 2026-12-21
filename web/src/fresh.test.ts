import { describe, expect, it, vi } from "vitest";
import { freshness } from "./fresh";

const setUp = (versions: (string | null)[], safe = true) => {
  let now = 0, ok = safe;
  const ask = vi.fn(async () => versions.shift() ?? null), reload = vi.fn();
  const fresh = freshness({ ask, reload, safe: () => ok, clock: () => now });
  return { fresh, ask, reload, later: (ms: number) => { now += ms; }, safeNow: (v: boolean) => { ok = v; } };
};

describe("an open app after an update", () => {
  it("reloads when the tab is shown again and the server has another version", async () => {
    const { fresh, reload } = setUp(["a", "a", "b"]);
    await fresh.start();
    await fresh.shown();
    expect(reload).not.toHaveBeenCalled();
    await fresh.shown();
    expect(reload).toHaveBeenCalledOnce();
  });

  it("waits for the next screen while reading or with changes not saved", async () => {
    const { fresh, reload, safeNow } = setUp(["a", "b"], false);
    await fresh.start();
    await fresh.shown();
    expect(reload).not.toHaveBeenCalled();
    fresh.moved();
    expect(reload).not.toHaveBeenCalled();      // a place is still being saved
    safeNow(true);
    fresh.moved();
    expect(reload).toHaveBeenCalledOnce();
  });

  it("asks at most once a minute on screen changes", async () => {
    const { fresh, ask, reload, later } = setUp(["a", "b"]);
    await fresh.start();
    fresh.moved();
    expect(ask).toHaveBeenCalledOnce();
    later(61_000);
    await fresh.moved();
    expect(ask).toHaveBeenCalledTimes(2);
    expect(reload).not.toHaveBeenCalled();      // it found out on the way to this screen
    fresh.moved();
    expect(reload).toHaveBeenCalledOnce();
  });

  it("does nothing when the version cannot be told", async () => {
    const { fresh, reload } = setUp([null, "b", "c"]);
    await fresh.start();
    await fresh.shown();
    expect(reload).not.toHaveBeenCalled();
  });
});
