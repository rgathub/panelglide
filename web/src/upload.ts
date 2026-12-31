/** Sends chosen files one after another, in pieces, and goes on by itself after a short break in the connection. */
import { t } from "./i18n";
import { api, Refused, refusedWith } from "./api";
import type { Sent } from "./gather";

export const PIECE = 4 * 1024 * 1024;
const WAITS = [2000, 4000, 8000, 16_000, 30_000];

type Answer = { name: string; /** Nothing if they may not see it. */ id: string | null; /** It was there before. */ known: boolean; /** Its folder in the library. */ place?: string | null };
/** A comic to send, with what is known about it and the files for its folder. */
export type Entry = { file: File; details: Sent; beside: { name: "cover.jpg" | "metadata.opf"; file: File }[] };
export type Item = {
  key: number; file: File; details: Sent; beside: Entry["beside"]; /** Files beside it that were refused, and why. */ notes: string[];
  state: "waiting" | "sending" | "checking" | "done" | "failed"; sent: number;
  problem: string; /** Could work with another try. */ again: boolean; answer: Answer | null;
};
export type Send = {
  start(library: string, name: string, size: number, details: Sent): Promise<{ id: string }>;
  beside(id: string, name: string, data: Blob): Promise<unknown>;
  piece(id: string, at: number, data: Blob): Promise<{ received: number }>;
  finish(id: string): Promise<Answer>;
  cancel(id: string): Promise<unknown>;
};

export const server: Send = {
  start: (library, name, size, details) => api("uploads", { method: "POST", body: { library, name, size, details } }),
  beside: (id, name, data) => api(`uploads/${id}/files/${name}`, { method: "PUT", file: data }),
  piece: (id, at, data) => api(`uploads/${id}?at=${at}`, { method: "PUT", file: data }),
  finish: (id) => api(`uploads/${id}/finish`, { method: "POST" }),
  cancel: (id) => api(`uploads/${id}`, { method: "DELETE", keepalive: true }),
};

const pause = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const GONE = 404, BUSY = 429;
/** The server said no, and would say so again. A proxy that does not find the server says 404 too, but its other answers, such as 413, stay. */
const final = (e: unknown) => e instanceof Refused && e.status < 500 && e.status !== BUSY && !(e.foreign && e.status === GONE);

export class Queue {
  items: Item[] = [];
  private keys = 0;
  private busy = false;
  private stopped = false;
  /** What the server has of each file, until it is finished or given up. */
  private open = new Map<number, string>();

  constructor(private library: string, private changed: () => void, private send: Send = server, private wait = pause) {}

  /** Returns the key of each. */
  add(entries: Iterable<Entry>): number[] {
    const more = [...entries].map((e): Item => ({ ...e, key: this.keys++, notes: [], state: "waiting", sent: 0, problem: "", again: false, answer: null }));
    this.items = [...this.items, ...more];
    this.changed();
    this.run();
    return more.map((i) => i.key);
  }

  retry(key: number) {
    this.set(key, { state: "waiting", problem: "", again: false });
    this.run();
  }

  remove(key: number) {
    this.items = this.items.filter((i) => i.key !== key);
    this.forget(key);
    this.changed();
  }

  /** The screen is left: what is not finished is given up. */
  stop() {
    this.stopped = true;
    for (const key of [...this.open.keys()]) this.forget(key);
  }

  get left() { return this.items.some((i) => i.state === "waiting" || i.state === "sending" || i.state === "checking"); }

  private forget(key: number) {
    const id = this.open.get(key);
    if (id === undefined) return;
    this.open.delete(key);
    this.send.cancel(id).catch(() => {});
  }

  private set(key: number, next: Partial<Item>) {
    this.items = this.items.map((i) => (i.key === key ? { ...i, ...next } : i));
    if (!this.stopped) this.changed();
  }

  private wanted = (key: number) => !this.stopped && this.items.some((i) => i.key === key);

  private async run() {
    if (this.busy) return;
    this.busy = true;
    for (let item; !this.stopped && (item = this.items.find((i) => i.state === "waiting"));) await this.one(item);
    this.busy = false;
  }

  private async one(item: Item) {
    const { key, file } = item;
    this.set(key, { state: "sending" });
    try {
      for (let start = 0; ; start++) {
        try {
          const answer = await this.sendFile(item);
          if (!answer) return;
          this.open.delete(key);
          this.set(key, { state: "done", answer, sent: file.size });
          return;
        } catch (e) {
          // The server lost it, such as after a day: from the beginning, once
          if (start || !refusedWith(e, GONE) || !this.wanted(key)) throw e;
          this.open.delete(key);
        }
      }
    } catch (e) {
      const problem = e instanceof TypeError ? t("The connection was lost") : (e as Error).message;
      if (final(e) || (e as Refused).status === 507) this.forget(key);      // else it can go on from here
      this.set(key, { state: "failed", problem, again: !final(e) });
    }
  }

  /** Nothing if it is not wanted any more. */
  private async sendFile({ key, file, details, beside }: Item): Promise<Answer | null> {
    let id = this.open.get(key)!, at = this.items.find((i) => i.key === key)!.sent;
    if (id === undefined) {
      at = 0;
      this.set(key, { sent: 0 });
      ({ id } = await this.keepTrying(key, () => this.send.start(this.library, file.name, file.size, details)));
      this.open.set(key, id);
      if (!this.wanted(key)) return this.forget(key), null;
    }
    if (!at) {      // else they are there already
      const notes: string[] = [];
      for (const each of beside) {
        try {
          await this.keepTrying(key, () => this.send.beside(id, each.name, each.file));
        } catch (e) {
          // The comic can do without. Not if the whole upload is gone, or the connection
          if (!(e instanceof Refused) || (e.status !== 413 && e.status !== 422)) throw e;
          notes.push(t("{{file}} was not used: {{problem}}", { file: each.file.name, problem: e.message }));
        }
        if (!this.wanted(key)) return null;
      }
      this.set(key, { notes });
    }
    while (at < file.size) {
      const from = at;
      at = (await this.keepTrying(key, () => this.send.piece(id, from, file.slice(from, from + PIECE)))).received;
      if (!this.wanted(key)) return null;
      this.set(key, { sent: at });
    }
    this.set(key, { state: "checking" });
    return this.keepTrying(key, () => this.send.finish(id));
  }

  private async keepTrying<T>(key: number, send: () => Promise<T>): Promise<T> {
    for (let i = 0; ; i++) {
      try {
        return await send();
      } catch (e) {
        // 507: no space left, which a moment does not change. Nor are the other uploads done by then, if there are too many to start one
        if (final(e) || (refusedWith(e, BUSY) && !this.open.has(key)) || (e as Refused).status === 507 || i >= WAITS.length || !this.wanted(key)) throw e;
        await this.wait(WAITS[i]!);
        if (!this.wanted(key)) throw e;
      }
    }
  }
}
