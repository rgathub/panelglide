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

export class Queue {
  private sending: Promise<Set<string>> | null = null;
  /** `drop` tells if the server will never take what it refused with this. */
  constructor(private store: Store, private send: (job: Job) => Promise<unknown>, private drop: (error: unknown) => boolean, /** Where it is kept: each user has their own. */ private name = () => QUEUE) {}

  jobs(): Jobs {
    try {
      return JSON.parse(this.store.getItem(this.name()) ?? "{}");
    } catch {
      return {};
    }
  }

  private write(jobs: Jobs) {
    if (Object.keys(jobs).length) this.store.setItem(this.name(), JSON.stringify(jobs));
    else this.store.removeItem(this.name());
  }

  get empty() { return !Object.keys(this.jobs()).length; }

  /** The newest place and note win, and reading time adds up. Taking back a finish stays, and goes before the places after it. */
  put(job: Job) {
    const jobs = this.jobs(), key = keyOf(job), before = jobs[key];
    if (key.startsWith("undo/")) delete jobs[`place/${job.comic}`];
    jobs[key] = job.kind === "reading" && before?.kind === "reading" && !job.id
      ? { ...before, seconds: before.seconds + job.seconds, pages: before.pages + job.pages } : job;
    this.write(jobs);
  }

  /** Something newer was decided about its place. */
  dropPlace(comic: string) {
    const jobs = this.jobs();
    if (!jobs[`place/${comic}`] && !jobs[`undo/${comic}`]) return;
    delete jobs[`place/${comic}`];
    delete jobs[`undo/${comic}`];
    this.write(jobs);
  }

  /** Taking back that it was finished waits here. */
  undoing(comic: string) { return !!this.jobs()[`undo/${comic}`]; }

  forget(comic: string) {
    this.write(Object.fromEntries(Object.entries(this.jobs()).filter(([, j]) => j.comic !== comic)));
  }

  clear() { this.store.removeItem(this.name()); }

  /** It is on the server. What was added to it meanwhile stays. */
  private done(key: string, sent: Job) {
    const jobs = this.jobs(), now = jobs[key];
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
      const jobs = this.jobs(), [key, job] = Object.entries(jobs)[0] ?? [];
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
