import { useEffect, useState } from "preact/hooks";
import { isLeaving } from "./api";

/** The parts of an address inside the app. */
export const routeOf = (hash: string) => {
  try {
    return hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  } catch {
    return [""];
  }
};
const parse = () => routeOf(location.hash);
/** An address inside the app, from its parts. */
export const to = (...parts: string[]) => `#/${parts.map(encodeURIComponent).join("/")}`;

const scrolled = new Map<string, number>();
/** Where the screen just opened goes, until it is there. The browser may move the page while that screen has nothing yet, which does not count. */
let aim: number | null = null, awaited = false;
let replacing = false, now = location.hash;

/** How many screens of the app are behind this one. Kept with each step of the history, so Back and a new tab know it too. */
let behind = 0;
const mark = (n: number) => { behind = n; history.replaceState({ ...history.state, behind: n }, ""); };

/** Called instead of leaving the screen, while it has changes that are not saved. */
let guard: (() => void) | null = null;

/** While `on`, links, Back and closing the tab ask first. */
export function useGuard(on: boolean, ask: () => void) {
  useEffect(() => {
    if (!on) return;
    const closing = (e: BeforeUnloadEvent) => { if (!isLeaving()) e.preventDefault(); };
    guard = ask;
    addEventListener("beforeunload", closing);
    return () => { guard = null; removeEventListener("beforeunload", closing); };
  }, [on]);
}

/** A screen has changes that are not saved. */
export const isGuarded = () => guard !== null;

/** The person chose to lose the changes: the next step goes without asking. */
export function dropGuard() {
  guard = null;
}

/** Goes where the guard stopped the way. */
export function leaveGuarded() {
  guard = null;
  history.back();
}

export function useRoute() {
  const [route, setRoute] = useState(parse);
  useEffect(() => {
    mark(history.state?.behind ?? 0);
    const changed = () => {
      mark(history.state?.behind ?? (replacing ? behind : behind + 1));
      if (guard && !isLeaving() && location.hash !== now) {
        // Return to the screen that is still shown; Back from it leads to the wanted one
        replacing = false;
        history.pushState({ behind: ++behind }, "", now || "#/");
        return guard();
      }
      replacing = false; now = location.hash; aim = scrolled.get(now) ?? 0; awaited = false; setRoute(parse());
    };
    // The browser may scroll before the new screen is drawn, so only note it for the screen still shown
    const scroll = () => { if (aim === null && location.hash === now && !now.startsWith("#/read/")) scrolled.set(now, scrollY); };
    addEventListener("hashchange", changed);
    if (location.hash !== now) changed();      // it changed after the first screen was drawn, before this listened
    addEventListener("scroll", scroll, { passive: true });
    return () => { removeEventListener("hashchange", changed); removeEventListener("scroll", scroll); };
  }, []);
  // After the effects of the screen itself: one that does not say when it is ready is there at once
  useEffect(() => { if (!awaited) arrive(); }, [route]);
  return route;
}

function arrive() {
  if (aim !== null) scrollTo(0, aim);
  aim = null;
}

/** Returns to where a screen was left, once its content is there. */
export function useScroll(ready: boolean) {
  useEffect(() => {
    awaited = true;
    if (ready) arrive();
  }, [ready, location.hash]);
}

/** Goes on without leaving a step to come back to. */
export function replace(address: string) {
  replacing = address !== location.hash;
  location.replace(address);
}

/** Back a step, and there to this address if it is another one. For a screen that is done, which Back should not show again. */
export function goTo(address: string) {
  guard = null;
  if (!behind) return replace(address);
  addEventListener("hashchange", () => { if (location.hash !== address) replace(address); }, { once: true });
  history.back();
}

/** Back to the screen before, or to the given one if the app was opened here. After Read next,
 * the screen before can be the page of an earlier volume: the given one then takes its place. */
export function leave(otherwise: string) {
  if (!behind) return replace(otherwise);
  const comic = "#/comic/";
  if (otherwise.startsWith(comic)) {
    addEventListener("hashchange", () => { if (location.hash.startsWith(comic) && location.hash !== otherwise) replace(otherwise); }, { once: true });
  }
  history.back();
}
