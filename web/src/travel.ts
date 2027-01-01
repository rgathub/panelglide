/** Settings that go with the account: the look, how comics open, and how books look. Sizes stay with the device, as they depend on its screen.
 *
 * Each device remembers what the account had when it last heard, its `base`. What differs from that was changed here: only this is sent, and only
 * this wins over what was changed elsewhere meanwhile. */
import { api, Refused } from "./api";
import { type BookLook, DEFAULTS, type OpenStrips, remember, settings, type Settings, wear } from "./settings";

type Book = Omit<BookLook, "size">;
export type Travels = Pick<Settings, "language" | "shelves" | "follow" | "day" | "night" | "view" | "magazines" | "columns" | "ask"> & { strips: OpenStrips | null; book: Book };
type Change = Partial<Omit<Travels, "book">> & { book?: Partial<Book> };
/** As the server has them. It keeps what it was sent. */
export type Traveled = Change | null;

export function travels({ language, shelves, follow, day, night, view, magazines, columns, ask, strips, book: { font, align, lines, margins, paper, flow } }: Settings): Travels {
  return { language, shelves, follow, day, night, view, magazines, columns, ask, strips: strips ?? null, book: { font, align, lines, margins, paper, flow } };
}
const usual = travels(DEFAULTS);
const onto = (all: Travels, change: Change): Travels => ({ ...all, ...change, book: { ...all.book, ...change.book } });
const unlike = <T extends object>(from: T, to: T) => Object.fromEntries(Object.entries(to).filter(([k, v]) => v !== from[k as keyof T])) as Partial<T>;
/** What has to change in the first to get the second. */
function changes(from: Travels, to: Travels): Change {
  const { book: before, ...rest } = from, { book: after, ...others } = to, book = unlike(before, after);
  return { ...unlike(rest, others), ...(Object.keys(book).length && { book }) };
}
const same = (a: Travels, b: Travels) => !Object.keys(changes(a, b)).length;

/** What this device does when it hears from the server what the account of `user` has. */
export function meet(local: Settings, user: string, server: Traveled): { change: Partial<Settings>; send: boolean } {
  const take = ({ strips, book, ...rest }: Travels): Partial<Settings> => ({ ...rest, strips: strips ?? undefined, book: { ...book, size: local.book.size } });
  const mine = travels(local), theirs = onto(usual, server ?? {});
  if (local.user && local.user !== user) return { change: { ...take(theirs), base: theirs, apart: false }, send: false };
  if (local.apart) return { change: {}, send: false };
  // The first device gives what it has
  if (!server) return { change: { base: usual }, send: !same(usual, mine) };
  // From before settings went with the account
  if (!local.base && !same(usual, mine) && !same(theirs, mine)) return { change: { apart: true }, send: false };
  // It may remember nothing yet of a setting that is new in this version
  const now = local.base ? onto(theirs, changes(onto(usual, local.base), mine)) : theirs;
  return { change: { ...take(now), base: theirs }, send: !same(theirs, now) };
}

const listeners = new Set<() => void>();
/** Hears that settings came from the account. Returns how to stop. */
export function onArrived(then: () => void) {
  listeners.add(then);
  return () => { listeners.delete(then); };
}
function use(change: Partial<Settings>) {
  const before = settings;
  remember(change);
  if ((["shelves", "follow", "day", "night"] as const).some((k) => before[k] !== settings[k])) wear();
  for (const f of listeners) f();
}

let sending = false, sends = 0, waiting: ReturnType<typeof setTimeout> | undefined;
/** Asks before the server is asked. The function then says whether its answer counts, or may be from before a change that was sent meanwhile. */
export function asking() {
  const before = sends, busy = sending;
  return () => !busy && !sending && before === sends;
}

/** The answer of the server came. */
export function arrive(user: string, server: Traveled) {
  const { change, send: first } = meet(settings, user, server);
  use(change);
  if (first) void send();
}

/** Sends what was changed here. What cannot be sent now is when the app next hears from the server. */
export async function send() {
  if (sending) return;
  sending = true;
  const user = settings.user, still = () => settings.user === user && !settings.apart && settings.base;
  try {
    for (let base = still(); base; base = still()) {
      const change = changes(base, travels(settings));
      if (!Object.keys(change).length) break;
      const answer = await api<Traveled>("me/settings", { method: "PUT", body: change });
      if (still()) use(meet({ ...settings, base: onto(base, change) }, user, answer).change);
    }
  } catch (e) {
    const base = still();
    // It will never take this
    if (base && e instanceof Refused && e.status === 422) use(meet({ ...settings, base: travels(settings) }, user, base).change);
  }
  sending = false;
  sends++;
}

/** Changes settings that go with the account. */
export function share(change: Partial<Settings>) {
  remember(change);
  clearTimeout(waiting);
  waiting = setTimeout(send, 300);
}

/** Has other settings on this device, or no longer. The next answer of the server then has those of the account. */
export const setApart = (apart: boolean) => remember({ apart, base: apart ? undefined : travels(settings) });
