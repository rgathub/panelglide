/** Comics and books kept on this device, to read without a connection. The service worker, sw.ts, answers with their pages. */
import { t } from "./i18n";
import { useEffect, useState } from "preact/hooks";
import { actingAs, api, coverUrl, pageUrl, Refused, refusedWith, track, unreachable } from "./api";
import { type Job, move, overlay, Queue, QUEUE, dayOf } from "./queue";
import { hasColumns } from "./down";
import { widthFor, widthToKeep } from "./reader/width";
import type { Contents } from "./book";
import { unshown } from "./text";
import type { Light, Me, OpenComic } from "./types";

export type Entry = { id: string; title: string; bytes: number; version: string; cover_version: string; book?: boolean; /** Its pages are kept wider then. */ magazine?: boolean; /** And wider still for these. */ columns?: boolean };
type Index = { me: Me | null; comics: Entry[] };
type Doing = { done: number; of: number; stop: () => void };

const NAME = "panelglide-kept", OUT = "panelglide-out", CACHE = "kept", AT_ONCE = 3, SOON = 5000;
/** Browsers allow it on https and on the computer itself only. */
export const POSSIBLE = globalThis.isSecureContext && "caches" in globalThis && "serviceWorker" in navigator;

function index(): Index {
  try {
    return { me: null, comics: [], ...JSON.parse(localStorage.getItem(NAME) ?? "{}") };
  } catch {
    return { me: null, comics: [] };
  }
}
/** What this user kept. Another one can have signed in from another tab. */
function mine(): Entry[] {
  const { me, comics } = index(), who = actingAs();
  return !who || !me || me.id === who ? comics : [];
}
/** Changes with every sign-out in this browser. */
const lastOut = () => globalThis.localStorage?.getItem(OUT) ?? "";
const listeners = new Set<() => void>();
const changed = () => { for (const f of listeners) f(); };
function write(next: Index) {
  const before = ownerBefore();
  if (next.comics.length) localStorage.setItem(NAME, JSON.stringify(next));
  else localStorage.removeItem(NAME);
  if (before && ownerBefore() !== before) {
    try {
      localStorage.setItem(OWNER, before);      // the list can only be moved when no other tab sends
    } catch {
      localStorage.removeItem(QUEUE);      // or it would go to the server as someone else's
    }
  }
  changed();
}

const doing = new Map<string, Doing>(), problems = new Map<string, string>();
export const isKept = (id: string) => mine().some((c) => c.id === id);
/** Something is on its way to this device, and would be cut off. */
export const isKeeping = () => doing.size > 0;
const keptComics = mine;
/** Who kept them, to open the app without a connection. */
export const keeperOf = () => index().me;

/** Follows what is kept, and what is on its way. */
export function useKept() {
  const [, redraw] = useState(0);
  useEffect(() => {
    const now = () => redraw((n) => n + 1);
    listeners.add(now);
    addEventListener("storage", now);
    now();       // it may have changed between drawing and here
    return () => { listeners.delete(now); removeEventListener("storage", now); };
  }, []);
  return { comics: mine(), doing, problems };
}

const pathOf = (id: string) => `comics/${encodeURIComponent(id)}`;
// The same addresses in sw.ts
const at = (id: string, what: string) => `/kept/${id}/${what}`;
const cache = () => caches.open(CACHE);

async function drop(id: string, but = new Set<string>(), part = "") {
  const c = await cache();
  for (const r of await c.keys()) {
    const path = new URL(r.url).pathname;
    if (path.startsWith(at(id, part)) && !but.has(path)) await c.delete(r);
  }
}
const save = async (c: OpenComic) => (await cache()).put(at(c.id, "comic"), new Response(JSON.stringify(c)));
const readKept = async (id: string) => (await (await cache()).match(at(id, "comic")))?.json() as Promise<OpenComic | undefined>;

/** The pictures in the text of a chapter: where they are, and the name to keep each under. The same in sw.ts */
const picturesIn = (html: string) => [...unshown(html).querySelectorAll("img[src]")].map((img) => {
  const url = img.getAttribute("src")!;
  return [url, `pictures/${encodeURIComponent(new URL(url, location.origin).searchParams.get("name") ?? "")}`] as const;
});

/** The text of a chapter, or the contents of a book: from here when it is kept, else from the server. */
export async function bookPart<T>(book: OpenComic, what: string): Promise<T> {
  const entry = mine().find((k) => k.id === book.id && k.version === book.version);
  const saved = async () => (entry ? (await (await cache()).match(at(book.id, what)))?.json() as Promise<T> | undefined : undefined);
  // The contents can have been made since then
  if (entry && (isAway() || what !== "contents")) {
    const has = await saved();
    if (has) return has;
  }
  try {
    return await api<T>(`${pathOf(book.id)}/${what}`, entry && { timeout: SOON });
  } catch (e) {
    const has = unreachable(e) || isMissing(e) ? await saved() : undefined;
    if (has) return has;
    throw entry && unreachable(e) ? new Error(t("This part could not be read when the book was kept")) : e;
  }
}
/** The contents of a kept book are others now. */
export const saveContents = async (id: string, contents: Contents) => { if (isKept(id)) await (await cache()).put(at(id, "contents"), new Response(JSON.stringify(contents))); };

/** While something is kept, no tab may tidy it away. Several may keep it at once. */
const LOCK = "panelglide-keep/";
const whileKeeping = (id: string, work: () => Promise<void>): Promise<void> => (navigator.locks ? navigator.locks.request(LOCK + id, { mode: "shared" }, work) : work());

/** Removes what a download left that was cut off, as by closing the tab. */
async function tidy() {
  if (!navigator.locks || !await caches.has(CACHE)) return;
  const left = new Set<string>();
  for (const r of await (await cache()).keys()) {
    const [, , id, part] = new URL(r.url).pathname.split("/");
    if (id && (part === "new" || !isKept(id))) left.add(id);
  }
  for (const id of left) await navigator.locks.request(LOCK + id, { ifAvailable: true }, async (free) => { if (free) await drop(id, undefined, isKept(id) ? "new/" : ""); });
}

/** Downloads a comic or a book. It counts as kept once all of it is here. */
export async function keep(id: string, me: Me) {
  if (!doing.has(id)) await whileKeeping(id, () => download(id, me));
}

/** Ends at once when it is stopped. */
export const pause = (ms: number, stop: AbortSignal) => new Promise<void>((done) => {
  const end = () => { clearTimeout(timer); stop.removeEventListener("abort", end); done(); };
  const timer = setTimeout(end, ms);
  stop.addEventListener("abort", end);
  if (stop.aborted) end();
});

/** Asks again while the server is busy, for some minutes. `left` throws if it is not wanted any more. */
export async function patiently(ask: () => Promise<Response>, left: () => void, wait: (ms: number) => Promise<void>) {
  for (let i = 0; ; i++) {
    const response = await ask();
    if (response.status !== 429 || i >= 10) return response;
    await wait(Math.min(30_000, 2000 * 2 ** i));
    left();
  }
}

async function download(id: string, me: Me) {
  if (doing.has(id)) return;
  const abort = new AbortController(), had = isKept(id), state: Doing = { done: 0, of: 0, stop: () => abort.abort() };
  const out = lastOut(), left = () => { if (lastOut() !== out) abort.abort(); abort.signal.throwIfAborted(); };      // signed out in another tab
  doing.set(id, state);
  problems.delete(id);
  changed();
  // An update stays apart until all of it is here, so that the copy before it is whole until then
  const stored = new Set<string>(), apart = had ? "new/" : "";
  try {
    await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    void navigator.storage?.persist?.().catch(() => {});       // or the browser may clear it when space is short
    const comic = await api<OpenComic>(pathOf(id), { signal: abort.signal }), store = await cache();
    let bytes = 0;
    const book = comic.kind === "book", pictures = new Map<string, string>();
    const files = [[coverUrl(comic, 800), "cover"], ...(book ? [[`/api/${pathOf(id)}/contents`, "contents"]] : []),
      ...comic.pages.map((p, i) => (book ? [`/api/${pathOf(id)}/chapters/${i}`, `chapters/${i}`] : [pageUrl(comic, i, comic.magazine ? widthToKeep(p) : widthFor(p, false)), `pages/${i}`]))] as [string, string][];
    state.of = files.length;
    const load = async () => {
      for (let next = files.shift(); next; next = files.shift()) {
        left();
        const [url, what] = next, response = await patiently(() => fetch(url, { signal: abort.signal, headers: { "PanelGlide-User": me.id } }), left, (ms) => pause(ms, abort.signal));
        if (response.ok) {
          bytes += (await response.clone().blob()).size;
          if (what.startsWith("chapters/")) for (const [address, name] of picturesIn((await response.clone().json() as { html: string }).html)) pictures.set(address, name);
          await store.put(at(id, apart + what), response);
          stored.add(at(id, what));
        } else if (response.status !== 422 && !(book && what === "cover")) throw new Refused(t("The server answered {{status}}", { status: String(response.status) }), response.status);     // 422 is a page that cannot be read anywhere
        state.done++;
        changed();
      }
    };
    const all = () => Promise.all(Array.from({ length: AT_ONCE }, () => load().catch((e) => { files.length = 0; throw e; })));
    await all();
    if (pictures.size) {
      files.push(...pictures);
      state.of += pictures.size;
      await all();
    }
    left();
    if (had) for (const path of stored) {
      const from = at(id, apart) + path.slice(at(id, "").length), file = await store.match(from);
      if (file) await store.put(path, file);
      await store.delete(from);
    }
    await save(comic);
    stored.add(at(id, "comic"));
    if (had) await drop(id, stored);
    left();      // removed, or signed out, meanwhile
    write({ me, comics: [...mine().filter((c) => c.id !== id), { id, title: comic.title, bytes, version: comic.version, cover_version: comic.cover_version, book: comic.kind === "book", magazine: !!comic.magazine, columns: hasColumns(comic) }] });
  } catch (e) {
    const stopped = abort.signal.aborted;
    abort.abort();
    await (isKept(id) ? drop(id, undefined, "new/") : drop(id)).catch(() => {});
    if (!stopped) problems.set(id, (e as Error).name === "QuotaExceededError" ? t("There is not enough space on this device") : e instanceof Refused ? e.message : t("The download stopped. Check the connection and try again"));
  } finally {
    doing.delete(id);
    changed();
  }
}

export async function forget(id: string) {
  doing.get(id)?.stop();
  queue.forget(id);      // first, as it is not known any more whose the older list is once nothing is kept
  if (isKept(id)) write({ ...index(), comics: mine().filter((c) => c.id !== id) });
  await drop(id);
}

/** For signing out, here or from another device: also what was not sent. */
export async function forgetAll() {
  const ids = [actingAs(), index().me?.id], before = ownerBefore();      // nobody is known yet when the app has just opened
  for (const id of ids) if (id) localStorage.removeItem(`${QUEUE}/${id}`);
  if (!before || ids.includes(before)) for (const key of [QUEUE, OWNER]) localStorage.removeItem(key);
  await forgetKept();
}

/** When someone else signed in. What the one before did waits until they are back. */
async function forgetKept() {
  for (const d of doing.values()) d.stop();
  write({ me: null, comics: [] });
  localStorage.setItem(OUT, String(Date.now()));
  if (POSSIBLE) await caches.delete(CACHE);      // the service worker stays, and has nothing to answer with
}

// --- without a connection ---

let away = false;
export const setAway = (on: boolean) => { away = on; };
/** There is no use in asking the server. */
export const isAway = () => away || !navigator.onLine;

/** It is still in the library, and its file can come back. */
const isMissing = (e: unknown) => refusedWith(e, 410);
const NEVER = [400, 404, 422];
const going = new Map<string, Promise<unknown>>();
/** Done when no place of this kept comic is on its way to the server. */
export const placeSent = (comic: string) => going.get(comic);
/** Where the changes of this user wait. */
const queueOf = () => (actingAs() ? `${QUEUE}/${actingAs()}` : QUEUE);
/** Whose the list from before version 2.0 is, once someone else has signed in. */
const OWNER = `${QUEUE}-owner`;
/** Before version 2.0 there was one list for all: it is of who kept the comics. A tab of the old version can still add to it. */
const ownerBefore = () => (globalThis.localStorage?.getItem(QUEUE) != null ? localStorage.getItem(OWNER) ?? index().me?.id : undefined);
/** Moves that list to its user. Only while no other tab sends, or this could put back what that one has sent. */
async function moveBefore() {
  const owner = ownerBefore();
  if (!owner) return;
  try {
    move(localStorage, QUEUE, `${QUEUE}/${owner}`);
    localStorage.removeItem(OWNER);
  } catch { return; }      // there is no space, so it stays where it is
  await new Promise((r) => setTimeout(r, 200));      // other tabs can see the change a moment later, and must not move it again
}
const queue = new Queue(globalThis.localStorage, (j: Job) => {
  const path = pathOf(j.comic), options = { keepalive: true, timeout: 15_000, now: true };
  if (j.kind === "reading") return api(`${path}/reading`, { ...options, method: "POST", body: { seconds: j.seconds, pages: j.pages, day: j.day, id: j.id } });
  if (j.kind === "mark") return sendMark(j.comic, j.page, j.panel, j.note, options);
  if (j.kind === "light") return sendLight(j.comic, j.id, j.light, options);
  const age = () => Math.max(0, Date.now() - j.at) / 1000;
  const sent = j.spot === "finished" ? api(`${path}/finished`, { ...options, method: "PUT", body: () => ({ finished: true, age: age() }) })
    : api(`${path}/place`, { ...options, method: "PUT", body: () => ({ ...(j.spot as object), age: age() }) });
  going.set(j.comic, sent.catch(() => {}));
  return sent;
}, (e) => refusedWith(e, ...NEVER), queueOf, () => (actingAs() && ownerBefore() === actingAs() ? QUEUE : null));

const sendMark = (comic: string, page: number, panel: number, note: string | null, options = {}) =>
  api(`${pathOf(comic)}/bookmarks/${page}/${panel}`, { ...options, ...(note === null ? { method: "DELETE" as const } : { method: "PUT" as const, body: { note } }) });

const sendLight = (comic: string, id: string, light: Light | null, options = {}) => {
  const { id: _, created: __, ...body } = light ?? {} as Partial<Light>;
  return api(`${pathOf(comic)}/highlights/${id}`, { ...options, ...(light ? { method: "PUT" as const, body } : { method: "DELETE" as const }) });
};

let again: ReturnType<typeof setTimeout> | undefined;
/** Sends what waits, and tries again later if that fails. */
export function sendWaiting() {
  clearTimeout(again);
  if (away || !actingAs() || (queue.empty && !ownerBefore())) return Promise.resolve();      // before it is known who is here, it could go to someone else
  // One tab at a time, or reading time would count twice
  const all = async () => {
    await moveBefore();
    const about = await queue.flush();
    if (!ownerBefore()) return about;
    await moveBefore();      // there was no space until now, or a tab of the old version added to it
    return new Set([...about, ...await queue.flush()]);
  };
  const sent = (navigator.locks ? navigator.locks.request("panelglide-queue", all) : all()).then(async (about) => { for (const id of about) await renew(id); }, () => { again = setTimeout(sendWaiting, 30_000); });
  return track(sent);
}

/** Kept first, so that nothing is lost when the app closes before the server answers. */
export function putPlace(comic: string, spot: Extract<Job, { kind: "place" }>["spot"], when: number) {
  const job: Job = { kind: "place", comic, spot, at: when };
  if (document.hidden && !isAway() && !queue.undoing(comic)) return void track(queue.now(job));     // the page may be closing: there is no time to wait for other tabs
  queue.put(job);
  void sendWaiting();
}
/** With an `id` when it was sent before, and only the answer may be missing. */
export const putReading = (comic: string, seconds: number, pages: number, id?: string) => {
  queue.put({ kind: "reading", comic, day: dayOf(new Date()), seconds, pages, ...(id && { id }) });
  void sendWaiting();
};
export const dropWaitingPlace = (comic: string) => queue.dropPlace(comic);

const inLine = new Map<string, Promise<unknown>>();
/** Lets those go that wait for the one before. */
const held = new Set<() => void>();
// The page may be closing: sent together they may still arrive in order, and later not at all
globalThis.addEventListener?.("pagehide", () => { for (const go of held) go(); });
/** Sends the changes of one bookmark or highlight one after the other: together, the older one could arrive last and win.
 * There is no time limit, as the server can still do later what this gave up on. */
function after(key: string, send: () => Promise<unknown>) {
  const before = inLine.get(key);
  const turn = before && new Promise<void>((done) => {
    const go = () => { held.delete(go); done(); };
    held.add(go);
    before.then(go, go);
  });
  const sent = turn ? turn.then(send) : send();
  inLine.set(key, sent);
  const done = () => { if (inLine.get(key) === sent) inLine.delete(key); };
  sent.then(done, done);
  return track(sent);
}

/** Sets a bookmark or its note, or removes it with nothing as the note. */
export async function mark(comic: string, page: number, panel: number, note: string | null) {
  if (!isKept(comic)) return after(`mark/${comic}/${page}/${panel}`, () => sendMark(comic, page, panel, note, { keepalive: true }));
  queue.put({ kind: "mark", comic, page, panel, note, at: Date.now() });
  void sendWaiting();
}

/** Sets a highlight, or removes it with nothing in its place. */
export async function setLight(comic: string, id: string, light: Light | null) {
  if (!isKept(comic)) return after(`light/${comic}/${id}`, () => sendLight(comic, id, light, { keepalive: true }));
  queue.put({ kind: "light", comic, id, light, at: Date.now() });
  void sendWaiting();
}

/** What a kept comic could not be renewed to. That is not tried again at every page, but after a while or with the next connection. */
const failed = new Map<string, { what: string; at: number }>(), LATER = 10 * 60_000;

/** Takes over what changed about a kept comic. */
export async function renew(id: string) {
  if (!isKept(id)) return;
  try {
    const c = await api<OpenComic>(pathOf(id), { timeout: 15_000 });
    const entry = mine().find((k) => k.id === id), me = keeperOf();
    if (!entry || !me) return;
    if (c.version !== entry.version || c.cover_version !== entry.cover_version || !!c.magazine !== !!entry.magazine || hasColumns(c) && !entry.columns) {
      const what = [c.version, c.cover_version, !!c.magazine, hasColumns(c)].join();
      const before = failed.get(id);
      if (doing.has(id) || before?.what === what && Date.now() - before.at < LATER) return;
      await keep(id, me);
      const now = mine().find((k) => k.id === id);
      if (now && [now.version, now.cover_version, !!now.magazine, !!now.columns].join() !== what) failed.set(id, { what, at: Date.now() });
    }
    else {
      await save(c);
      if (c.kind === "book") await saveContents(id, await api<Contents>(`${pathOf(id)}/contents`, { timeout: 15_000 }));
    }
  } catch (e) {
    if (refusedWith(e, 404)) await forget(id);     // deleted, or hidden from this user
  }
}

/** A comic to read: from the server, or as it was kept. */
export async function openComic(id: string) {
  const has = isKept(id);
  if (!has) {
    return api<OpenComic>(pathOf(id)).catch((e) => { throw unreachable(e) ? new Error(t("PanelGlide cannot be reached, and this is not kept on this device")) : e; });
  }
  if (!away) {
    try {
      const c = await api<OpenComic>(pathOf(id), { timeout: SOON });
      if (c.version === mine().find((k) => k.id === id)?.version) void save(c).catch(() => {});
      return overlay(c, queue.jobs());
    } catch (e) {
      if (!unreachable(e) && !isMissing(e)) {
        if (refusedWith(e, 404)) await forget(id);
        throw e;
      }
    }
  }
  const saved = await readKept(id);
  if (!saved) throw new Error(t("This comic is not on this device any more"));
  return overlay(saved, queue.jobs(), true);
}

/** The kept comics, for the screen without a connection. */
export const openKept = async () => {
  const all = await Promise.all(keptComics().map((k) => readKept(k.id)));
  return all.filter((c): c is OpenComic => !!c).map((c) => overlay(c, queue.jobs(), true));
};

/** The server answered as this user: send what waits, and bring what is kept up to date. */
export async function connected(me: Me) {
  if (POSSIBLE) await tidy().catch(() => {});
  const { me: owner, comics } = index();       // only now, as something can be removed meanwhile
  if (owner && owner.id !== me.id) await forgetKept();
  if (!comics.length || owner?.id !== me.id) return sendWaiting();
  write({ me, comics });
  if (!POSSIBLE) return;
  await navigator.serviceWorker.register("/sw.js").catch(() => {});
  await sendWaiting();
  failed.clear();
  for (const c of comics) await renew(c.id);
}
