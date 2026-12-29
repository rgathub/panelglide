import { heard } from "./heard";
import { t } from "./i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import type { Comic, Shelf } from "./types";

type Options = { method?: "GET" | "POST" | "PUT" | "DELETE"; /** A function is called for each try. */ body?: unknown; /** Sent as it is, instead of a body. */ file?: Blob; keepalive?: boolean; /** The answer as bytes. */ bytes?: boolean; signal?: AbortSignal; /** For each try, in milliseconds. */ timeout?: number; /** Fails when signed out, and does not wait for the sign-in. */ now?: boolean };

let who = "", leaving = false;
/** The page is about to load again for someone else, so nothing may hold it. */
export const isLeaving = () => leaving;
/** From now on requests are for this user, and the server refuses them once someone else is signed in. */
export const actAs = (user: string) => { who = user; };
export const actingAs = () => who;

let signedIn: (() => void) | null = null, waiting: Promise<void> | null = null, /** How often someone signed in. */ times = 0;
let showSignIn: (show: boolean) => void = () => {};
export const onSignIn = (show: (show: boolean) => void) => { showSignIn = show; };

/** Shows the sign-in form over the current screen; resolves once signed in. */
function askToSignIn() {
  waiting ??= new Promise<void>((resolve) => { signedIn = resolve; });
  showSignIn(true);
  return waiting;
}

let onEnded: () => Promise<unknown> = async () => {};
/** Hears that this device was signed out from another one. */
export const onSignedOutElsewhere = (then: () => Promise<unknown>) => { onEnded = then; };

/** The server's answer to something it did not do. */
export class Refused extends Error {
  constructor(message: string, readonly status: number, /** The one that is not right. */ readonly field?: string, /** Of several sent at once. */ readonly row?: number,
    /** It came from what is in front of the server, such as a proxy. */ readonly foreign = false) { super(message); }
}

async function problem(response: Response) {
  const { detail, field, row } = (await response.json().catch(() => null)) ?? {};
  return new Refused(typeof detail === "string" ? heard(detail) : t("The server answered {{status}}", { status: String(response.status) }), response.status, field, typeof row === "number" ? row : undefined,
    response.status >= 400 && response.status < 500 && typeof detail !== "string");       // the server always says why
}

/** What says that the server is away, from a proxy or Cloudflare. The same in sw.ts */
const AWAY = [502, 503, 504, 520, 521, 522, 523, 524, 530];

/** The server was not there to answer, or what is in front of it said so. */
export const unreachable = (e: unknown) => !(e instanceof Refused) || e.foreign || AWAY.includes(e.status);
/** The server itself refused it with one of these. A proxy says 404 too while the server is stopped, and that must not remove anything. */
export const refusedWith = (e: unknown, ...status: number[]) => e instanceof Refused && !e.foreign && status.includes(e.status);

const changes = new Set<Promise<unknown>>();
/** What screens load right now. Only until the next change, as an answer from before it is old. */
const loading = new Map<string, { at: number; answer: Promise<unknown> }>();
/** Loads a path once for all that ask for it at the same time. One that hangs holds up nobody who asks later. */
export function shared<T>(path: string, /** The server may have something new, so not what is on its way. */ anew = false): Promise<T> {
  const now = loading.get(path);
  if (now && !anew && Date.now() - now.at < SLOW) return now.answer as Promise<T>;
  const answer = api<T>(path), done = () => { if (loading.get(path)?.answer === answer) loading.delete(path); };
  loading.set(path, { at: Date.now(), answer });
  answer.then(done, done);
  return answer;
}
/** Lists wait for this change before they load. */
export function track<T>(change: Promise<T>) {
  changes.add(change);
  loading.clear();
  const done = () => { changes.delete(change); loading.clear(); };
  change.then(done, done);
  return change;
}

/** Waits for changes still on their way, such as the place of a comic just closed, but not for long. */
export async function settled() {
  const end = Date.now() + 2000;
  while (changes.size && Date.now() < end) {
    await Promise.race([Promise.allSettled(changes), new Promise((r) => setTimeout(r, end - Date.now()))]);
  }
}

let answering = true;
const asked = new Set<{ at: number }>();
/** The server was there the last time it was asked, and nothing has waited for it for long. */
export const isAnswering = () => answering && ![...asked].some(({ at }) => Date.now() - at > SLOW);
const SLOW = 3000;

/** Calls the server. When signed out, waits for the sign-in and then goes on. */
export function api<T = null>(path: string, options: Options = {}): Promise<T> {
  const answer = call<T>(path, options);
  return options.method && options.method !== "GET" ? track(answer) : answer;
}

async function call<T>(path: string, { method = "GET", body, file, keepalive, bytes, signal, timeout, now }: Options): Promise<T> {
  for (;;) {
    if (leaving) return new Promise(() => {});
    const content = typeof body === "function" ? body() : body;
    const request = { at: Date.now() }, before = times;
    if (!file && !bytes) asked.add(request);      // those take long anyway
    const response = await fetch(`/api/${path}`, {
      method, keepalive, signal: timeout ? AbortSignal.timeout(timeout) : signal, body: file ?? (content === undefined ? undefined : JSON.stringify(content)),
      headers: { ...(file ? { "Content-Type": "application/octet-stream" } : body !== undefined && { "Content-Type": "application/json" }), ...(who && { "PanelGlide-User": who }) },
    }).catch((e) => { if (e.name !== "AbortError") answering = false; throw e.name === "AbortError" ? e : new TypeError(t("PanelGlide cannot be reached")); }).finally(() => asked.delete(request));
    answering = !AWAY.includes(response.status);
    if (response.status === 401) {
      const { ended } = (await response.json().catch(() => null)) ?? {};
      // Sent before the sign-in and answered after it: the form would come back for nothing, and what this device keeps would go
      if (before !== times) continue;
      if (ended) await onEnded().catch(() => {});
      if (before !== times) continue;      // signed in while that went on
      const signed = askToSignIn();
      if (now) throw new Refused(t("The server answered {{status}}", { status: "401" }), 401);
      await signed;
    }
    else if (!response.ok) {
      const e = await problem(response);
      answering = !unreachable(e);
      throw e;
    }
    else if (bytes) return response.blob() as Promise<T>;
    else return response.status === 200 ? response.json() : (null as T);
  }
}

export async function signIn(name: string, password: string) {
  const response = await fetch("/api/login", {
    method: "POST", body: JSON.stringify({ name, password }), headers: { "Content-Type": "application/json" },
  });
  if (!response.ok) throw await problem(response);
  const now = await response.json() as { id: string; must_change: boolean };
  if (who && (now.id !== who || now.must_change)) {
    // Start again, and drop what was loaded or not saved yet: it belongs to someone else
    leaving = true;
    location.hash = "#/";
    return location.reload();
  }
  times++;
  showSignIn(false);
  signedIn?.();
  signedIn = waiting = null;
}

const known = new Map<string, unknown>();

/** A comic was marked as finished or unread. What was loaded before says so too, as it shows until the new answer is there. */
export function remarkKnown(id: string, finished: boolean) {
  const now = Date.now() / 1000;
  const fix = <T extends Comic>(c: T): T => (c.id !== id ? c : finished
    ? { ...c, place: c.place ?? { page: 0, panel: 0 }, started: c.started ?? now, finished: now, updated: now }
    : { ...c, place: null, started: null, finished: null, updated: null });
  const left = finished ? ["Continue reading", "Continue series", "New in series"] : ["Continue reading", "Read again"];
  for (const [path, data] of known) {
    if (/^comics(\?|$)/.test(path)) known.set(path, (data as Comic[]).map(fix));
    else if (path === `comics/${encodeURIComponent(id)}`) known.set(path, fix(data as Comic));
    else if (/^home(\?|$)/.test(path)) {
      known.set(path, (data as Shelf[]).map((s) => ({ ...s, comics: s.comics.filter((c) => c.id !== id || !left.includes(s.name)).map(fix) })).filter((s) => s.comics.length));
    }
  }
}

/** These were deleted, so the lists of before do not show them until the new ones are there: their covers are gone too. */
export function forgetKnown(ids: string[]) {
  const stays = (c: Comic) => !ids.includes(c.id);
  for (const [path, data] of known) {
    if (/^comics(\?|$|\/[^/]+\/like$)/.test(path)) known.set(path, (data as Comic[]).filter(stays));
    else if (/^home(\?|$)/.test(path)) known.set(path, (data as Shelf[]).map((s) => ({ ...s, comics: s.comics.filter(stays) })).filter((s) => s.comics.length));
  }
  for (const id of ids) known.delete(`comics/${encodeURIComponent(id)}`);
}

const mounted = new Set<() => Promise<void>>();
/** Loads all that is on the screen again. */
export const reloadAll = () => Promise.all([...mounted].map((load) => load()));

/** Loads a path, if there is one, showing what it gave last time until the new answer is there. */
export function useLoad<T>(path: string) {
  const [, redraw] = useState(0);
  const [error, setError] = useState(""), loaded = useRef(new Set<string>());
  const load = async (anew = false) => {
    if (!path) return;
    try {
      await settled();
      known.set(path, await shared<T>(path, anew));
      loaded.current.add(path);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
    redraw((n) => n + 1);
  };
  useEffect(() => {
    setError("");
    load();
    const again = () => load();
    mounted.add(again);
    return () => { mounted.delete(again); };
  }, [path]);
  return { data: known.get(path) as T | undefined, error, /** Loaded since this screen is open, so not from an earlier one. */ fresh: loaded.current.has(path), reload: () => load(true) };
}

export const coverUrl = (c: Comic, width: number) => `/api/comics/${c.id}/cover?width=${width}&v=${c.cover_version}`;
export const pageUrl = (c: Comic, page: number, width: number) =>
  `/api/comics/${c.id}/pages/${page}?width=${width}&v=${c.cover_version}`;
