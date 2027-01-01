/** Page width, the view for magazines: the page is as wide as the screen, and a step goes down by nearly a screen. */
import type { Frame, Size } from "./steps";

/** On a large screen the page is no wider than this, or its lines are too long to follow. */
export const WIDEST = 1100;
/** How much of a screen a step goes down. The rest is seen twice, so that the eye finds its line. */
export const STEP = 0.9;
/** What stays from page to page: the zoom by hand, and which part of the page's width is in the middle of the screen. */
export type Hold = { scale: number; x: number };

/** How much of the screen is behind the controls. */
export type Behind = { top: number; bottom: number };
const OPEN: Behind = { top: 0, bottom: 0 };

/** Where a page goes when it opens: at its top, or at its `end` when one came back to it. `from` is the part of it above the screen, for one that was open before the screen changed. */
export function across(page: Size, screen: Size, { scale, x }: Hold, end = false, from: number | null = null): Frame {
  const w = Math.min(screen.w, WIDEST), h = (w * page.h) / page.w, broad = w * scale, high = h * scale, lowest = screen.h - high;
  return {
    w, h, scale,
    x: broad <= screen.w ? (screen.w - broad) / 2 : Math.min(0, Math.max(screen.w - broad, screen.w / 2 - x * broad)),
    y: lowest >= 0 ? lowest / 2 : from !== null ? Math.min(0, Math.max(lowest, -from * high)) : end ? lowest : 0,
  };
}

/** Where the top of the page is after going down by this part of a screen, or up if it is negative. Null at the end of the page.
 * What was not `behind` the controls counts as seen, and nothing else. `then` is what is behind them after the step, as they can go. */
export function down({ h, y, scale }: Frame, screen: Size, part: number, behind = OPEN, then = behind): number | null {
  const high = h * scale, clear = Math.max(1, screen.h - behind.top - behind.bottom);
  if (part > 0 ? y + high <= screen.h - behind.bottom + 1 : y >= behind.top - 1) return null;
  const highest = then.top, lowest = screen.h - then.bottom - high;
  if (lowest >= highest) return (lowest + highest) / 2;
  const to = part > 0 ? y - behind.top - part * clear + then.top : y - behind.top - (1 + part) * clear + screen.h - then.bottom;
  return Math.min(highest, Math.max(lowest, to));
}
