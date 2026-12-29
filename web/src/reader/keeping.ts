import type { RefObject } from "preact";
import { useLayoutEffect } from "preact/hooks";
import { api, refusedWith, unreachable } from "../api";
import { forget, isAway, isKept, putPlace, putReading } from "../kept";
import { Keeper } from "../place";

type Hears = { onSaved: (saved: boolean) => void; /** It was hidden from this user meanwhile. */ onGone: () => void; /** Before the last place is sent. */ onClose: (keeper: Keeper) => void };

/** After this a request counts as failed. On a connection that hangs it would never end, and nothing newer would be sent. */
const SLOW = 15_000;

/** Saves the place and the reading time while something is open. `paged` is false for what has no pages to count. */
export function useKeeper(keeper: RefObject<Keeper | undefined>, id: string, { onSaved, onGone, onClose }: Hears, paged = true) {
  useLayoutEffect(() => {       // before the first key, or its step is not saved
    const send = (path: string, method: "PUT" | "POST", body: unknown) => api(`comics/${id}/${path}`, { method, body, keepalive: true, timeout: SLOW })
      .catch((e) => {
        // Hidden from this user meanwhile: there is no use in trying again
        if (!refusedWith(e, 404)) throw e;
        k.stop();
        if (isKept(id)) void forget(id);
        onGone();
      });
    const k = keeper.current = new Keeper(id, {
      // Of a kept comic, both are safe on this device first
      place: async (place, at) => isKept(id) ? putPlace(id, place, at) : send("place", "PUT", () => ({ ...place, age: Math.max(0, Date.now() - at) / 1000 })),
      finished: async (at) => isKept(id) ? putPlace(id, "finished", at) : send("finished", "PUT", () => ({ finished: true, age: Math.max(0, Date.now() - at) / 1000 })),
      // The page may be closing, and would not hear that the server is away
      reading: async (seconds, count, part, again) => isKept(id) && isAway() ? putReading(id, seconds, count, again ? part : undefined)
        : send("reading", "POST", { seconds, pages: paged ? count : 0, id: part })
          .catch((e) => { if (!isKept(id) || !unreachable(e)) throw e; putReading(id, seconds, count, part); }),
    }, onSaved);
    const seen = () => (document.hidden ? k.hidden() : k.shown());
    const gone = () => k.hidden();
    document.addEventListener("visibilitychange", seen);
    addEventListener("pagehide", gone);
    addEventListener("pageshow", seen);
    return () => {
      document.removeEventListener("visibilitychange", seen);
      removeEventListener("pagehide", gone);
      removeEventListener("pageshow", seen);
      onClose(k);
      k.close();
    };
  }, [id]);
}
