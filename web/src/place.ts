/** Saves the place and the reading time of one opened comic. */
import { api, remarkKnown, settled, unreachable } from "./api";
import { dropWaitingPlace, placeSent, renew } from "./kept";
import { newId } from "./queue";
import type { Spot } from "./types";

export type Send = {
  /** `at` is when the reader was there. */
  place(spot: Spot, at: number): Promise<unknown>;
  finished(at: number): Promise<unknown>;
  /** `id` is the same when this time is sent `again`. */
  reading(seconds: number, pages: number, id: string, again: boolean): Promise<unknown>;
};

const SETTLE = 500, IDLE = 120_000, MINUTE = 60_000, RETRIES = [2000, 4000, 8000, 30_000], MOST = 600, SLOW = 15_000;

type Job = { spot: Spot | "finished"; at: number };

// A closed keeper goes on trying to save its last place, until the same comic gets another one
const keepers = new Map<string, Keeper>();

/** The place of this comic that is not on the server yet. */
export const unsaved = (comic: string) => keepers.get(comic)?.next()?.spot ?? null;

/** Some place is not on the server yet. */
export const anyUnsaved = () => [...keepers.values()].some((k) => k.next());

/** Gives up on an unsaved place, because something newer was decided elsewhere. */
export const dropPlace = (comic: string) => { keepers.get(comic)?.stop(); dropWaitingPlace(comic); };

/** Nothing that was read comes after this. A place on its way would, and bring it back. */
async function quiet(comic: string) {
  dropPlace(comic);
  await Promise.race([Promise.all([keepers.get(comic)?.sent, placeSent(comic)]), new Promise((r) => setTimeout(r, SLOW))]);
  await settled();
}

/** Marks a comic as finished or unread, whatever its place was. */
export async function setFinished(comic: string, finished: boolean) {
  await quiet(comic);
  await api(`comics/${comic}/finished`, { method: "PUT", body: { finished }, timeout: SLOW });
  remarkKnown(comic, finished);
  void renew(comic);
}

/** Comics that counted as finished because they were closed near the end, until their page was seen. */
const early = new Map<string, { spot: Spot; left: number }>();
export const finishedEarly = (comic: string) => early.get(comic);
export const noteEarly = (comic: string, spot: Spot, left: number) => { early.set(comic, { spot, left }); };
export const forgetEarly = (comic: string) => { early.delete(comic); };

/** Takes that back, and keeps the place. */
export async function keepPlace(comic: string, spot: Spot) {
  await quiet(comic);
  try {
    await api(`comics/${comic}/place`, { method: "PUT", body: { ...spot, undo: true }, timeout: SLOW });
  } catch (e) {
    const keeper = keepers.get(comic);
    if (!keeper || !unreachable(e)) throw e;
    keeper.moved({ ...spot, undo: true }, false);      // goes on trying
  }
  forgetEarly(comic);
  void renew(comic);
}

/** Whether what is opened next is read without saving too, as "Read next" was pressed while that was on. Asking ends it. */
let carried = false;
export const carry = (on: boolean) => { carried = on; };
export const wasCarried = () => { const on = carried; carried = false; return on; };

export class Keeper {
  private waiting: Job | null = null;
  /** Takes back a finish. It goes before `waiting`, which must not replace it. */
  private undo: Job | null = null;
  private sending = false;
  /** Done when nothing is on its way to the server. */
  sent: Promise<unknown> = Promise.resolve();
  private failures = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private minute = setInterval(() => this.sendTime(), MINUTE);
  private visible = true;
  private input = Date.now();
  private counted = Date.now();
  private seconds = 0;
  private pages = 0;
  /** Reading time the server has not answered for. */
  private parts: { id: string; seconds: number; pages: number; going: boolean; again: boolean }[] = [];
  private page: number | null = null;       // the last one counted
  private landed: { page: number; together: number } | null = null;     // where the slider was left

  private off = false;

  /** `onSaved` hears false when the place could not be saved, and true once it is. */
  constructor(comic: string, private send: Send, private onSaved: (saved: boolean) => void) {
    const before = keepers.get(comic);
    keepers.set(comic, this);
    if (before) this.sent = before.sent;
    if (!before?.next()) return;
    this.waiting = before.waiting;
    this.undo = before.undo;
    this.failures = 1;
    before.stop();
    onSaved(false);
    this.later(0);
  }

  /** While on, nothing that is read is saved. What was read before still is. */
  silent(on: boolean) {
    if (on === this.off) return;
    if (on) { this.count(); void this.flush(); this.sendTime(true); }
    this.counted = this.input = Date.now();
    this.landed = null;
    this.off = on;
  }

  /** The newest that is not on the server yet. */
  next() { return this.waiting ?? this.undo; }

  /** The slider is on this page. It counts as read once the reader goes on from it. */
  looked(page: number, together = 1) {
    if (this.off) return;
    this.active();
    this.landed = { page, together };
  }

  private read(page: number, together: number) {
    if (page !== this.page) this.pages += together;
    this.page = page;
  }

  private landing() {
    if (this.landed) this.read(this.landed.page, this.landed.together);
    this.landed = null;
  }

  /** `read` is false for a place chosen with the slider, see `looked`. `together` is how many pages are shown there. */
  moved(spot: Spot, read = true, together = 1) {
    if (this.off) return;
    this.active();
    if (read) { this.landing(); this.read(spot.page, together); }
    const job = { spot, at: Date.now() };
    if (spot.undo) this.undo = job;
    this.waiting = spot.undo ? null : job;
    this.later(SETTLE);
  }

  finish() {
    if (this.off) return;
    this.active();
    this.landing();
    this.waiting = { spot: "finished", at: Date.now() };
    this.flush();
  }

  /** Call on any input, so that time spent away from the screen is not counted. */
  active() {
    this.count();
    this.input = Date.now();
  }

  hidden() {
    this.count();
    this.visible = false;
    this.flush();
    this.sendTime(true);
  }

  shown() {
    this.visible = true;
    this.input = this.counted = Date.now();
  }

  close() {
    clearInterval(this.minute);
    this.hidden();
  }

  stop() {
    this.waiting = this.undo = null;
    clearTimeout(this.timer);
  }

  private later(ms: number) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), ms);
  }

  private async flush() {
    clearTimeout(this.timer);
    const job = this.undo ?? this.waiting;
    if (!job || this.sending) return;   // what is waiting goes out when the one being sent is done
    this.sending = true;
    try {
      const going = job.spot === "finished" ? this.send.finished(job.at) : this.send.place(job.spot, job.at);
      this.sent = going.catch(() => {});
      await going;
      if (this.undo === job) this.undo = null;
      if (this.waiting === job) this.waiting = null;
      if (this.failures) this.onSaved(true);
      this.failures = 0;
    } catch {
      if (!this.next()) return;
      if (!this.failures) this.onSaved(false);
      this.later(RETRIES[Math.min(this.failures++, RETRIES.length - 1)]!);
      return;
    } finally {
      this.sending = false;
    }
    if (this.next()) this.flush();
  }

  private count() {
    const now = Date.now();
    if (this.visible && !this.off) this.seconds += Math.max(0, Math.min(now, this.input + IDLE) - this.counted) / 1000;
    this.counted = now;
  }

  /** What failed goes again as it was, as the server may have it. New time waits for that, unless the page may be `closing`. */
  private sendTime(closing = false) {
    this.count();
    if (this.seconds >= 1 && (closing || this.parts.every((p) => p.going))) {
      const seconds = Math.min(MOST, this.seconds), pages = Math.min(1000, this.pages);
      this.seconds -= seconds;
      this.pages -= pages;
      this.parts.push({ id: newId(), seconds, pages, going: false, again: false });
    }
    for (const part of this.parts.filter((p) => !p.going)) {
      part.going = true;
      this.send.reading(part.seconds, part.pages, part.id, part.again).then(
        () => { this.parts = this.parts.filter((p) => p !== part); }, () => { part.going = false; part.again = true; });
    }
  }
}
