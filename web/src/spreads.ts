/** Two pages side by side, as in the printed comic. */
import type { Size } from "./steps";

/** A picture this wide is two pages already. */
const wide = (s: Size | undefined) => !!s && s.w > s.h;

/** The pages that are shown together, in reading order. The cover stands alone, and pairing starts again after each wide picture.
 * `sizes` has nothing for a page whose size is not known yet. `shifted` has the first pages of the stretches that are paired the other way. */
export function spreads(sizes: (Size | undefined)[], shifted: number[] = []): number[][] {
  const all: number[][] = [];
  let start = 0;
  for (let i = 0; i < sizes.length;) {
    if (wide(sizes[i])) {
      all.push([i++]);
      start = i;
      continue;
    }
    const alone = i === start && (start === 0) !== shifted.includes(start);
    const pair = !alone && i + 1 < sizes.length && !wide(sizes[i + 1]);
    all.push(pair ? [i, i + 1] : [i]);
    i += pair ? 2 : 1;
  }
  return all;
}

/** Which of them has this page. */
export const spreadOf = (all: number[][], page: number) => Math.max(0, all.findIndex((s) => s.includes(page)));

/** Pairs the pages around this one the other way: those up to the wide pictures before and after it. */
export function shift(sizes: (Size | undefined)[], shifted: number[], page: number) {
  let start = page;
  if (wide(sizes[start])) start++;
  else while (start > 0 && !wide(sizes[start - 1])) start--;
  return shifted.includes(start) ? shifted.filter((s) => s !== start) : [...shifted, start];
}

/** Closing a comic here finishes it: in its last tenth, with few pages left. */
export const MOST_LEFT = 5;
export const nearEnd = (last: number, pages: number) => pages - 1 - last <= MOST_LEFT && (pages - 1 - last) * 10 < pages;
