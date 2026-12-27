/** Answers for the server with the app's own files and the pages of kept comics and the pictures of kept books, and with nothing else. Built as /sw.js, see vite.config.ts.
 * It may not import anything: browsers run it as a plain script. */
declare const __FILES__: string[];
/** Fonts for books, which are saved when they are first used: few people want them all. */
declare const __LATER__: string[];
type Waiting = Event & { waitUntil(what: Promise<unknown>): void };
type Fetching = Waiting & { request: Request; respondWith(answer: Promise<Response>): void };
const worker = self as unknown as { skipWaiting(): Promise<void>; clients: { claim(): Promise<void> } };
const on = <E extends Event>(name: string, act: (e: E) => void) => self.addEventListener(name, act as unknown as EventListener);

const APP = "app", KEPT = "kept", SOON = 4000, REST = 15_000;
/** Until then the server is not asked for pages that are here. */
let down = 0;

on<Waiting>("install", (e) => e.waitUntil((async () => {
  await (await caches.open(APP)).addAll(__FILES__.map((f) => new Request(f, { cache: f === "/" ? "reload" : "default" })));
  await worker.skipWaiting();
})()));

on<Waiting>("activate", (e) => e.waitUntil((async () => {
  const app = await caches.open(APP);
  for (const r of await app.keys()) if (![...__FILES__, ...__LATER__].includes(new URL(r.url).pathname)) await app.delete(r);
  await worker.clients.claim();
})()));

/** The server says why it refuses something. A proxy also says 404 while the server is stopped. */
const isOurs = async (answer: Response) => typeof (await answer.clone().json().catch(() => null))?.detail === "string";

/** Fails when the server does not answer soon, or something in front of it says that it is not there. */
async function ask(request: Request) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, no) => { timer = setTimeout(() => no(new Error("late")), SOON); });
  try {
    const answer = await Promise.race([fetch(request), late]);
    if ([502, 503, 504, 520, 521, 522, 523, 524, 530].includes(answer.status)) throw new Error("away");
    if (answer.status === 404 && !await Promise.race([isOurs(answer), late])) throw new Error("away");
    return answer;
  } finally {
    clearTimeout(timer);
  }
}

async function start(request: Request) {
  try {
    return await ask(request);
  } catch (e) {
    const saved = await caches.match("/", { cacheName: APP });
    if (saved) return saved;
    throw e;
  }
}

async function file(request: Request, path: string) {
  const saved = await caches.match(path, { cacheName: APP });
  if (saved) return saved;
  const answer = await fetch(request);
  if (answer.ok && __LATER__.includes(path)) await (await caches.open(APP)).put(path, answer.clone()).catch(() => {});      // without room it is only not saved
  return answer;
}

async function picture(request: Request, url: URL, id: string, what: string) {
  const kept = await caches.match(`/kept/${id}/${what}`, { cacheName: KEPT });
  if (!kept) return fetch(request);
  const has = new URL(kept.url), number = (u: URL) => Number(u.searchParams.get("width"));
  const same = has.searchParams.get("v") === url.searchParams.get("v");
  if ((same && number(has) >= number(url)) || Date.now() < down) return kept;
  try {
    const answer = await ask(request);
    return answer.status === 410 ? kept : answer;       // the file is missing on the server
  } catch {
    down = Date.now() + REST;
    return kept;
  }
}

on<Fetching>("fetch", (e) => {
  const { request } = e, url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin) return;
  if (request.mode === "navigate") {
    if (url.pathname === "/") e.respondWith(start(request));
    return;
  }
  if (url.pathname.startsWith("/assets/")) return e.respondWith(file(request, url.pathname));
  const [, id, what] = /^\/api\/comics\/([^/]+)\/(pages\/\d+|cover|pictures)$/.exec(url.pathname) ?? [];
  // The app asks with its user when it downloads to keep, and must get the server's own answer
  if (id && what && !request.headers.has("PanelGlide-User") && !url.searchParams.has("found")) e.respondWith(picture(request, url, id, what === "pictures" ? `pictures/${encodeURIComponent(url.searchParams.get("name") ?? "")}` : what));
});
