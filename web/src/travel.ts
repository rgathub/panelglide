/** Settings that go with the account: the look, how comics open, and how books look. Sizes stay with the device, as they depend on its screen. */
import { api } from "./api";
import { type BookLook, DEFAULTS, type OpenStrips, remember, settings, type Settings } from "./settings";

export type Travels = Pick<Settings, "shelves" | "follow" | "day" | "night" | "view"> & { strips: OpenStrips | null; book: Omit<BookLook, "size"> };
/** `at` counts the changes. */
export type Traveled = (Travels & { at: number }) | null;

export function travels({ shelves, follow, day, night, view, strips, book: { size: _, ...book } }: Settings): Travels {
  return { shelves, follow, day, night, view, strips: strips ?? null, book };
}
const same = (a: Travels, b: Travels) => (["shelves", "follow", "day", "night", "view", "strips"] as const).every((k) => a[k] === b[k])
  && (Object.keys(DEFAULTS.book) as (keyof BookLook)[]).every((k) => k === "size" || a.book[k] === b.book[k]);

/** What this device does when it hears from the server what the account of `user` has. */
export function meet(local: Settings, user: string, server: Traveled): { change: Partial<Settings>; send: boolean } {
  const take = ({ at, strips, book, ...rest }: Travels & { at: number }): Partial<Settings> => ({ ...rest, strips: strips ?? undefined, book: { ...book, size: local.book.size }, at });
  const mine = travels(local), usual = travels(DEFAULTS);
  if (local.user && local.user !== user) return { change: { ...take(server ?? { ...usual, at: 0 }), apart: false, unsent: false }, send: false };
  if (local.apart) return { change: {}, send: false };
  if (!server) return { change: {}, send: local.at !== 0 || !same(mine, usual) };
  if (local.unsent && local.at) return { change: {}, send: true };
  if (local.at) return { change: server.at > local.at ? take(server) : {}, send: false };
  // From before settings went with the account, or new
  return { change: same(mine, server) || same(mine, usual) ? take(server) : { apart: true }, send: false };
}

let sending = false, waiting: ReturnType<typeof setTimeout> | undefined;
/** Sends what this device has. What cannot be sent now is when the app next hears from the server. */
export async function send() {
  if (sending) return;
  sending = true;
  const user = settings.user, now = JSON.stringify(travels(settings));
  let done = false;
  try {
    const { at } = await api<{ at: number }>("me/settings", { method: "PUT", body: JSON.parse(now) });
    done = settings.user === user && !settings.apart;
    if (done) remember({ at, unsent: JSON.stringify(travels(settings)) !== now });
  } catch { /* later */ }
  sending = false;
  if (done && settings.unsent) void send();
}

/** Changes settings that go with the account. */
export function share(change: Partial<Settings>) {
  remember(settings.apart ? change : { ...change, unsent: true, at: settings.at || -1 });
  if (settings.apart) return;
  clearTimeout(waiting);
  waiting = setTimeout(send, 300);
}

/** Has other settings on this device, or no longer. The next answer of the server then has those of the account. */
export const setApart = (apart: boolean) => remember({ apart, unsent: false, at: apart ? 0 : -1 });
