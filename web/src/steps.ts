/** Moving through a comic, and where the page goes on the screen. */
import type { Box, Page, Spot } from "./types";

export type View = "panels" | "full";
export type Size = { w: number; h: number };
export type Frame = Size & { x: number; y: number; scale: number };

const WIDTHS = [400, 800, 1200, 1600, 2400, 3200];
export const MAX_SCALE = 5;

/** The panels to stop at; none means the page is shown whole. */
export const stops = (page: Page | undefined): Box[] => (page?.mode === "panels" && page.panels) || [];
export const count = (page: Page | undefined, view: View) => (view === "full" ? 1 : Math.max(1, stops(page).length));

export function open(pages: Page[], saved: Spot | null, finished: boolean): Spot {
  if (!saved || finished) return { page: 0, panel: 0 };
  if (saved.page >= pages.length) return { page: Math.max(0, pages.length - 1), panel: 0 };
  return { page: saved.page, panel: saved.panel < stops(pages[saved.page]).length ? saved.panel : 0 };
}

export function next(pages: Page[], at: Spot, view: View): Spot | "end" {
  if (view === "panels" && at.panel + 1 < count(pages[at.page], view)) return { page: at.page, panel: at.panel + 1 };
  return at.page + 1 < pages.length ? { page: at.page + 1, panel: 0 } : "end";
}

export function back(pages: Page[], at: Spot, view: View): Spot {
  if (view === "panels" && at.panel > 0) return { page: at.page, panel: at.panel - 1 };
  return at.page > 0 ? { page: at.page - 1, panel: count(pages[at.page - 1], view) - 1 } : at;
}

/** The fitted page size, and the scale and offset that bring the box to the middle of the screen. */
export function frame(page: Size, box: Box | null, screen: Size): Frame {
  const fit = Math.min(screen.w / page.w, screen.h / page.h);
  const w = page.w * fit, h = page.h * fit;
  const b = box ?? { x: 0, y: 0, w: 1, h: 1 };
  const scale = box ? Math.min((screen.w * 0.95) / (b.w * w), (screen.h * 0.93) / (b.h * h), MAX_SCALE) : 1;
  return { w, h, scale, x: screen.w / 2 - (b.x + b.w / 2) * w * scale, y: screen.h / 2 - (b.y + b.h / 2) * h * scale };
}

/** The image width to ask for, so that a page this wide on screen is sharp. */
export const imageWidth = (shown: number, ratio: number) => WIDTHS.find((w) => w >= shown * ratio) ?? WIDTHS.at(-1)!;
