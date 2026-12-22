import { frame, imageWidth, type Size, stops } from "../steps";
import type { Page } from "../types";

export const screenSize = (): Size => ({ w: innerWidth, h: innerHeight });

/** The image width that keeps this page's most enlarged panel sharp, but no more than the page has. */
export function widthFor(page: Page | undefined, full: boolean) {
  if (!page?.width || !page.height) return imageWidth(innerWidth, devicePixelRatio);
  const size = { w: page.width, h: page.height };
  const shown = (full || !stops(page).length ? [null] : stops(page)).map((b) => { const f = frame(size, b, screenSize()); return f.w * f.scale; });
  return imageWidth(Math.min(Math.max(...shown) * devicePixelRatio, page.width), 1);
}
