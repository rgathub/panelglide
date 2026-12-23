/** Long lists: only as much as was scrolled to is drawn, as a library can have tens of thousands. */
import { useEffect, useReducer, useRef } from "preact/hooks";

const FIRST = 200, MORE = 300;
/** How many of each list were drawn, so that Back finds its place again. */
const drawn = new Map<string, number>();

/** `key` is what is listed: another order or filter starts from the top again. Put `end` after the list. */
export function useMore<T>(list: T[], key: string): { some: T[]; end: preact.JSX.Element | null } {
  const name = `${location.hash} ${key}`, count = drawn.get(name) ?? FIRST, [, redraw] = useReducer((n: number) => n + 1, 0);
  const sentinel = useRef<HTMLDivElement>(null), left = list.length > count;
  useEffect(() => {
    if (!left) return;
    // It is seen again each time the list grew, as long as the end is near
    const observer = new IntersectionObserver((seen) => {
      if (!seen.some((e) => e.isIntersecting)) return;
      drawn.set(name, count + MORE);
      redraw(0);
    }, { rootMargin: "2500px" });
    observer.observe(sentinel.current!);
    return () => observer.disconnect();
  }, [name, count, left]);
  return { some: left ? list.slice(0, count) : list, end: left ? <div ref={sentinel} class="list-end" /> : null };
}
