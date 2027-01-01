/** Page width, the view for magazines: the page is as wide as the screen, and a step goes down by nearly a screen. */
import type { Frame, Size } from "./steps";

/** On a large screen the page is no wider than this, or its lines are too long to follow. */
export const WIDEST = 1100;
/** How much of a screen a step goes down. The rest is seen twice, so that the eye finds its line. */
export const STEP = 0.9;
/** What stays from page to page: the zoom by hand, and which part of the page's width is in the middle of the screen. */
export type Hold = { scale: number; x: number };

/** Where a page goes when it opens: at its top, or at its `end` when one came back to it. */
export function across(page: Size, screen: Size, { scale, x }: Hold, end = false): Frame {
  const w = Math.min(screen.w, WIDEST), h = (w * page.h) / page.w, broad = w * scale, high = h * scale;
  return {
    w, h, scale,
    x: broad <= screen.w ? (screen.w - broad) / 2 : Math.min(0, Math.max(screen.w - broad, screen.w / 2 - x * broad)),
    y: high <= screen.h ? (screen.h - high) / 2 : end ? screen.h - high : 0,
  };
}

/** Where the top of the page is after going down by this part of a screen, or up if it is negative. Null at the end of the page. */
export function down({ h, y, scale }: Frame, screen: Size, part: number): number | null {
  const lowest = screen.h - h * scale;
  if (lowest >= -1 || (part > 0 ? y <= lowest + 1 : y >= -1)) return null;
  return Math.min(0, Math.max(lowest, y - part * screen.h));
}
