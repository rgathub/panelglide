/** Who is signed in, and the library they are looking at. */
import { createContext } from "preact";
import { useContext } from "preact/hooks";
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

export const useComics = () => useLoad<Comic[]>(within("comics", useMe().library));
