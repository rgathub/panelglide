/** Coming back to something after a long time. */
import type { Spot } from "./types";

const LONG = 30 * 86_400;
/** Whether to ask if it starts over. `now` is in seconds. */
export const stale = ({ updated, finished, place }: { updated: number | null; finished: number | null; place?: Spot | null }, now = Date.now() / 1000) =>
  !!updated && !finished && !!place && !!(place.page || place.panel) && now - updated >= LONG;
