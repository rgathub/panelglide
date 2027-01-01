import { WIDEST } from "../across";
import { guided } from "../down";
import { frame, imageWidth, type Size, stops } from "../steps";
import type { Page } from "../types";

export const screenSize = (): Size => ({ w: innerWidth, h: innerHeight });

/** How wide a page is shown in Page width, zoomed by this much. */
export const wideOf = (scale: number) => Math.min(innerWidth, WIDEST) * scale;
/** The same, however the screen is held. */
export const widestOf = () => Math.min(Math.max(innerWidth, innerHeight), WIDEST);
/** The image width for a page shown this wide, but no more than the page has. */
export const sharpFor = (page: Page | undefined, shown: number) => imageWidth(Math.min(shown * devicePixelRatio, page?.width || Infinity), 1);

/** The image width that keeps this page's most enlarged panel sharp, but no more than the page has. `half` when another page is beside it. */
export function widthFor(page: Page | undefined, full: boolean, half = false, whole = screenSize()) {
  const screen = half ? { w: whole.w / 2, h: whole.h } : whole;
  if (!page?.width || !page.height) return imageWidth(screen.w, devicePixelRatio);
  const size = { w: page.width, h: page.height };
  const shown = (full || !stops(page).length ? [null] : stops(page)).map((b) => { const f = frame(size, b, screen); return f.w * f.scale; });
  return imageWidth(Math.min(Math.max(...shown) * devicePixelRatio, page.width), 1);
}

/** The image width for a page of a magazine that is kept on this device, however it is held, in page width and down its columns. */
export function widthToKeep(page: Page) {
  const { w, h } = screenSize();
  return Math.max(sharpFor(page, widestOf()), ...(page.flow ? [{ w, h }, { w: h, h: w }].map((screen) => widthFor(guided([page], screen)[0], false, false, screen)) : []));
}
