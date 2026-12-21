/** Runs at most this many at once; the others wait for their turn. One that is not wanted any more by then does not start. */
export function limited(most: number) {
  let running = 0;
  const waiting: (() => void)[] = [];
  return async <T>(work: () => Promise<T>, signal: AbortSignal): Promise<T> => {
    if (running < most) running++;
    else await new Promise<void>((go) => { waiting.push(go); });      // the place is handed over
    try {
      if (signal.aborted) throw new Error("Not wanted any more");
      return await work();
    } finally {
      const next = waiting.shift();
      if (next) next(); else running--;
    }
  };
}
