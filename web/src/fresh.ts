/** Notices that the server runs a newer build of the app than this open one, and reloads it when no harm is done. */
type Parts = {
  /** The version the server tells, or null when it cannot be told. */
  ask(): Promise<string | null>;
  reload(): void;
  /** Not reading, and nothing waits to be saved. */
  safe(): boolean;
  clock?: () => number;
};

const EVERY = 60_000;

export function freshness({ ask, reload, safe, clock = Date.now }: Parts) {
  let known: string | null = null, newer = false, asked = -Infinity;
  const check = async () => {
    asked = clock();
    const told = await ask().catch(() => null);
    if (!told) return;
    if (!known) known = told;
    else if (told !== known) newer = true;
  };
  return {
    start: check,
    /** The tab is shown again. */
    async shown() {
      await check();
      if (newer && safe()) reload();
    },
    /** Another screen is shown: a good moment, as nothing on it is lost. */
    async moved() {
      if (newer) {
        if (safe()) reload();
        return;
      }
      if (clock() - asked >= EVERY) await check();
    },
  };
}
