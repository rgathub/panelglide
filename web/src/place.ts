/** Saves the place and the reading time of one opened comic. */
import type { Spot } from "./types";

export type Send = {
  place(spot: Spot): Promise<unknown>;
  finished(): Promise<unknown>;
  reading(seconds: number, pages: number): Promise<unknown>;
};

const SETTLE = 500, IDLE = 120_000, MINUTE = 60_000, RETRIES = [2000, 4000, 8000, 30_000], MOST = 600;

export class Keeper {
  private waiting: Spot | "finished" | null = null;
  private sending = false;
  private failures = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private minute = setInterval(() => this.sendTime(), MINUTE);
  private visible = true;
  private input = Date.now();
  private counted = Date.now();
  private seconds = 0;
  private pages = 0;
  private page: number | null = null;

  /** `onSaved` hears false when the place could not be saved, and true once it is. */
  constructor(private send: Send, private onSaved: (saved: boolean) => void) {}

  moved(spot: Spot) {
    this.active();
    if (spot.page !== this.page) this.pages++;
    this.page = spot.page;
    this.waiting = spot;
    this.later(SETTLE);
  }

  finish() {
    this.active();
    this.waiting = "finished";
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
    this.sendTime();
  }

  shown() {
    this.visible = true;
    this.input = this.counted = Date.now();
  }

  close() {
    clearInterval(this.minute);
    this.hidden();
  }

  private later(ms: number) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), ms);
  }

  private async flush() {
    clearTimeout(this.timer);
    const job = this.waiting;
    if (!job || this.sending) return;   // what is waiting goes out when the one being sent is done
    this.sending = true;
    try {
      await (job === "finished" ? this.send.finished() : this.send.place(job));
      if (this.waiting === job) this.waiting = null;
      if (this.failures) this.onSaved(true);
      this.failures = 0;
    } catch {
      if (!this.failures) this.onSaved(false);
      this.later(RETRIES[Math.min(this.failures++, RETRIES.length - 1)]!);
      return;
    } finally {
      this.sending = false;
    }
    if (this.waiting) this.flush();
  }

  private count() {
    const now = Date.now();
    if (this.visible) this.seconds += Math.max(0, Math.min(now, this.input + IDLE) - this.counted) / 1000;
    this.counted = now;
  }

  private async sendTime() {
    this.count();
    const seconds = Math.min(MOST, this.seconds), pages = Math.min(1000, this.pages);
    if (seconds < 1) return;
    this.seconds -= seconds;
    this.pages -= pages;
    try {
      await this.send.reading(seconds, pages);
    } catch {
      this.seconds += seconds;
      this.pages += pages;
    }
  }
}
