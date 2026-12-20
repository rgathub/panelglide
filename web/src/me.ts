/** Who is signed in, and the library they are looking at. */
import { createContext } from "preact";
import { useContext, useEffect } from "preact/hooks";
import { useLoad } from "./api";
import type { Comic, Me } from "./types";

export type SessionValue = {
  me: Me; /** Its id, or nothing if they have none. */ library: string;
  pick: (library: string) => void; refresh: () => Promise<void>;
};
export const Session = createContext<SessionValue>(null!);
export const useMe = () => useContext(Session);

/** The library to show: the one chosen on this device, if this user has it. */
export const current = (me: Me, chosen: string) => (me.libraries.find((l) => l.id === chosen) ?? me.libraries[0])?.id ?? "";

export const within = (path: string, library: string) => (library ? `${path}?library=${encodeURIComponent(library)}` : path);

/** Goes to the library that has what is not in this one: opening a comic changes the library, and then Back leads here.
 * True until it is clear that there is none. */
export function useElsewhere(missing: boolean, has: (c: Comic) => boolean) {
  const { me, library, pick } = useMe(), look = missing && me.libraries.length > 1;
  const { data, error } = useLoad<Comic[]>(look ? "comics" : "");
  const there = look && data?.find((c) => c.library !== library && has(c) && me.libraries.some((l) => l.id === c.library))?.library;
  useEffect(() => { if (there) pick(there); }, [there]);
  return look && (!!there || (!data && !error));
}

export const useComics = () => useLoad<Comic[]>(within("comics", useMe().library));
