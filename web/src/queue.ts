/** What was read and marked in kept comics, and is not on the server yet. It is on the device, so it survives closing the app. */
import type { Light, Mark, OpenComic, Spot } from "./types";

export type Job =
  | { kind: "place"; comic: string; spot: Spot | "finished"; at: number }
  | { kind: "reading"; comic: string; day: string; seconds: number; pages: number;
      /** The server counts the time with this number once. Without one, it can still grow. */ id?: string;
      /** What of it was sent. It goes again as it was until the server answers, as only the answer may be lost. */ part?: { id: string; seconds: number; pages: number } }
  | { kind: "mark"; comic: string; page: number; panel: number; /** Nothing when the bookmark was removed. */ note: string | null; at: number }
  | { kind: "light"; comic: string; id: string; /** Nothing when the highlight was removed. */ light: Light | null; at: number };
type Jobs = Record<string, Job>;
type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export const QUEUE = "panelglide-queue";
const MOST = 600, MOST_PAGES = 1000;

const keyOf = (j: Job) => (j.kind === "place" ? `${j.spot !== "finished" && j.spot.undo ? "undo" : "place"}/${j.comic}` : j.kind === "reading" ? `reading/${j.comic}/${j.day}${j.id ? `/${j.id}` : ""}` : j.kind === "light" ? `light/${j.comic}/${j.id}` : `mark/${j.comic}/${j.page}/${j.panel}`);

/** A number for some reading time. `randomUUID` needs https. */
export const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");

/** A day where the reader is, as 2026-12-19. */
export const dayOf = (at: Date) => `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}-${String(at.getDate()).padStart(2, "0")}`;

const read = (store: Store, name: string): Jobs => {
  try {
    return JSON.parse(store.getItem(name) ?? "{}") ?? {};
  } catch {
    return {};
  }
};

/** The newest place and note win, and reading time adds up. Taking back a finish stays, and goes before the places after it. */
function add(jobs: Jobs, job: Job) {
  const key = keyOf(job), before = jobs[key];
  if (key.startsWith("undo/")) delete jobs[`place/${job.comic}`];
  if (job.kind !== "reading" || before?.kind !== "reading" || job.id) { jobs[key] = job; return; }
  let { seconds, pages, part } = job;
  if (part && before.part) {       // both were on their way, so each goes again with its own number
    add(jobs, { kind: "reading", comic: job.comic, day: job.day, ...part });
    seconds -= part.seconds;
    pages = Math.max(0, pages - part.pages);
    part = undefined;
  }
  jobs[key] = { ...before, seconds: before.seconds + seconds, pages: before.pages + pages, ...(part && { part }) };
}

/** Two lists as one, in the order things were done. Each keeps its own order, as the clock can have been set back. */
function together(older: Jobs, newer: Jobs) {
  const jobs: Jobs = {}, at = (j: Job) => ("at" in j ? j.at : 0), a = Object.values(older), b = Object.values(newer);
  while (a.length || b.length) add(jobs, (!b.length || (a.length && at(a[0]!) <= at(b[0]!)) ? a : b).shift()!);
  return jobs;
}

/** Adds one list to another. Only one tab may do so at a time, or it could put back what another one has sent. */
export function move(store: Store, from: string, to: string) {
  const jobs = together(read(store, from), read(store, to));
  if (Object.keys(jobs).length) store.setItem(to, JSON.stringify(jobs));
  store.removeItem(from);
}

export class Queue {
  private sending: Promise<Set<string>> | null = null;
  /** `drop` tells if the server will never take what it refused with this. */
  constructor(private store: Store, private send: (job: Job) => Promise<unknown>, private drop: (error: unknown) => boolean, /** Where it is kept: each user has their own. */ private name = () => QUEUE,
    /** An older list of the same user, until it is moved here. */ private older: () => string | null = () => null) {}

  /** All that waits, also in the older list. */
  jobs(): Jobs {
    const older = this.older();
    return older ? together(read(this.store, older), this.own()) : this.own();
  }

  private own() { return read(this.store, this.name()); }

  private write(jobs: Jobs, name = this.name()) {
    if (Object.keys(jobs).length) this.store.setItem(name, JSON.stringify(jobs));
    else this.store.removeItem(name);
  }

  /** Takes out of both lists what nobody wants any more. */
  private without(unwanted: (key: string, job: Job) => boolean) {
    for (const name of [this.older(), this.name()]) {
      if (!name) continue;
      const jobs = Object.entries(read(this.store, name)), left = jobs.filter(([key, job]) => !unwanted(key, job));
      if (left.length < jobs.length) this.write(Object.fromEntries(left), name);
    }
  }

  get empty() { return !Object.keys(this.jobs()).length; }

  put(job: Job) {
    const jobs = this.own();
    add(jobs, job);
    this.write(jobs);
  }

  /** Something newer was decided about its place. */
  dropPlace(comic: string) { this.without((key) => key === `place/${comic}` || key === `undo/${comic}`); }

  /** Taking back that it was finished waits here. */
  undoing(comic: string) { return !!this.jobs()[`undo/${comic}`]; }

  forget(comic: string) { this.without((_, job) => job.comic === comic); }

  clear() { this.store.removeItem(this.name()); }

  /** It is on the server. What was added to it meanwhile stays. */
  private done(key: string, sent: Job) {
    const jobs = this.own(), now = jobs[key];
    if (!now) return;
    if (now.kind === "reading" && sent.kind === "reading") {
      if (!now.id && now.part?.id !== sent.id) return;       // another tab was first
      delete now.part;
      now.seconds -= sent.seconds;
      now.pages = Math.max(0, now.pages - sent.pages);
      if (now.seconds < 1) delete jobs[key];
    } else if ("at" in now && "at" in sent && now.at === sent.at) delete jobs[key];
    this.write(jobs);
  }

  /** Sends one at once, while the page closes. It stays here unless the answer still arrives. */
  async now(job: Job) {
    this.put(job);
    await this.send(job).then(() => this.done(keyOf(job), job), () => {});
  }

  /** Sends all of it, one after the other. Returns the comics it was about; fails when the server cannot be reached. */
  flush(): Promise<Set<string>> {
    return (this.sending ??= this.all().finally(() => { this.sending = null; }));
  }

  private async all() {
    const about = new Set<string>();
    for (;;) {
      const jobs = this.own(), [key, job] = Object.entries(jobs)[0] ?? [];
      if (!key || !job) return about;
      let part = job;
      if (job.kind === "reading" && !job.id) {
        if (!job.part) {
          job.part = { id: newId(), seconds: Math.min(MOST, job.seconds), pages: Math.min(MOST_PAGES, job.pages) };
          this.write(jobs);
        }
        part = { kind: "reading", comic: job.comic, day: job.day, ...job.part };
      }
      try {
        await this.send(part);
      } catch (e) {
        if (!this.drop(e)) throw e;
      }
      this.done(key, part);
      about.add(job.comic);
    }
  }
}

/** The comic with what is not on the server yet. `newest` when nothing newer can be known, whatever the clocks say. */
export function overlay(comic: OpenComic, jobs: Jobs, newest = false): OpenComic {
  const c = { ...comic };
  for (const place of [jobs[`undo/${c.id}`], jobs[`place/${c.id}`]]) if (place?.kind === "place" && (newest || place.at > (c.updated ?? 0) * 1000)) {
    c.updated = place.at / 1000;
    if (place.spot === "finished") c.finished = c.updated;
    else { c.place = place.spot; c.finished = null; }
  }
  const marks = new Map(c.bookmarks.map((m) => [`${m.page}/${m.panel}`, m]));
  for (const j of Object.values(jobs)) {
    if (j.kind !== "mark" || j.comic !== c.id) continue;
    const key = `${j.page}/${j.panel}`;
    if (j.note === null) marks.delete(key);
    else marks.set(key, { page: j.page, panel: j.panel, note: j.note, created: marks.get(key)?.created ?? j.at / 1000 });
  }
  c.bookmarks = sorted([...marks.values()]);
  const lights = new Map((c.highlights ?? []).map((h) => [h.id, h]));      // one that was kept before there were any has none
  for (const j of Object.values(jobs)) {
    if (j.kind !== "light" || j.comic !== c.id) continue;
    if (j.light) lights.set(j.id, j.light);
    else lights.delete(j.id);
  }
  c.highlights = [...lights.values()];
  return c;
}

export const sorted = (marks: Mark[]) => [...marks].sort((a, b) => a.page - b.page || a.panel - b.panel);
