/** Auto-read: how long each step stays before the next one comes by itself. */
import { stops, type View } from "./steps";
import type { Box, Page } from "./types";

export const SLOWEST = .5, FASTEST = 3;
/** Seconds for the smallest panel, and how many more for one as large as the page. */
const LEAST = 2.5, MORE = 9;
/** For a whole page after its panels, which were read already. */
const AGAIN = 4;
const WHOLE = { x: 0, y: 0, w: 1, h: 1 };

/** By the root of its size: a panel twice as large has more to look at, but not twice as much. */
const forBox = (b: Box) => LEAST + MORE * Math.sqrt(b.w * b.h);

/** Seconds for what is shown: a panel, or one or two whole pages, which take as long as their panels together. */
export function stay(shown: (Page | undefined)[], panel: number, view: View, speed: number) {
  const panels = stops(shown[0]), all = (page: Page | undefined) => Math.max(forBox(WHOLE), stops(page).reduce((sum, b) => sum + forBox(b), 0));
  const seconds = view === "full" ? shown.reduce((sum, page) => sum + all(page), 0) : !panels.length ? forBox(WHOLE) : panels[panel] ? forBox(panels[panel]) : AGAIN;
  return seconds / Math.min(FASTEST, Math.max(SLOWEST, Number(speed) || 1));        // it comes from the device, where anything can have been written
}
