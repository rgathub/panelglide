import { useEffect, useState } from "preact/hooks";

const parse = () => {
  try {
    return location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  } catch {
    return [""];
  }
};
/** An address inside the app, from its parts. */
export const to = (...parts: string[]) => `#/${parts.map(encodeURIComponent).join("/")}`;

const scrolled = new Map<string, number>();
let moves = 0, replacing = false, now = location.hash;

export function useRoute() {
  const [route, setRoute] = useState(parse);
  useEffect(() => {
    const changed = () => { if (!replacing) moves++; replacing = false; now = location.hash; setRoute(parse()); };
    // The browser may scroll before the new screen is drawn, so only note it for the screen still shown
    const scroll = () => { if (location.hash === now && !now.startsWith("#/read/")) scrolled.set(now, scrollY); };
    addEventListener("hashchange", changed);
    addEventListener("scroll", scroll, { passive: true });
    return () => { removeEventListener("hashchange", changed); removeEventListener("scroll", scroll); };
  }, []);
  return route;
}

/** Returns to where a screen was left, once its content is there. */
export function useScroll(ready: boolean) {
  useEffect(() => { if (ready) scrollTo(0, scrolled.get(location.hash) ?? 0); }, [ready, location.hash]);
}

/** Goes on without leaving a step to come back to. */
export function replace(address: string) {
  replacing = address !== location.hash;
  location.replace(address);
}

/** Back to the screen before, or to the given one if the app was opened here. */
export function leave(otherwise: string) {
  if (moves) history.back();
  else location.replace(otherwise);
}
