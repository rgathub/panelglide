/** Days, durations and sizes in words. */
import { t, tongue } from "./i18n";
const DAY = 86_400_000;

/** The last `n` days up to `today`, oldest first, as 2026-12-19. */
export const daysBack = (today: string, n: number) =>
  Array.from({ length: n }, (_, i) => new Date(Date.parse(today) - (n - 1 - i) * DAY).toISOString().slice(0, 10));

const DATE = new Intl.DateTimeFormat(tongue(), { dateStyle: "medium" });
/** The day of a time in seconds, as it goes after "last used". */
export function dayName(seconds: number, now = new Date()) {
  const then = new Date(seconds * 1000), midnight = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const days = (midnight(now) - midnight(then)) / DAY;
  return days === 0 ? t("today") : days === 1 ? t("yesterday") : t("on {{date}}", { date: DATE.format(then) });
}

/** "6 weeks ago", for what is weeks, months or years ago. */
export function ago(seconds: number, now = Date.now() / 1000) {
  const days = (now - seconds) / 86_400, whole = (n: number) => ({ count: Math.max(1, Math.floor(n)) });
  return days < 60 ? t("{{count}} weeks ago", whole(days / 7)) : days < 365 ? t("{{count}} months ago", whole(days / 30.4)) : t("{{count}} years ago", whole(days / 365.25));
}

export function duration(seconds: number) {
  const minutes = Math.round(seconds / 60);
  if (!minutes) return seconds > 0 ? t("<1 min") : t("{{minutes}} min", { minutes: 0 });
  const hours = Math.floor(minutes / 60);
  if (hours >= 24) return t("{{hours}} h", { hours: Math.round(minutes / 60) });
  return !hours ? t("{{minutes}} min", { minutes }) : minutes % 60 ? t("{{hours}} h {{minutes}} min", { hours, minutes: minutes % 60 }) : t("{{hours}} h", { hours });
}

/** The least that a full bar stands for, so that a few seconds do not look like a day of reading. */
export const FULL_DAY = 600, FULL_MONTH = 3600;

/** How dark a day is in the year: none, up to 10, 30 and 60 minutes, more. */
export const level = (seconds: number) => (seconds <= 0 ? 0 : seconds < 600 ? 1 : seconds < 1800 ? 2 : seconds < 3600 ? 3 : 4);

export function size(bytes: number) {
  const units = [t("bytes"), "KB", "MB", "GB", "TB"];
  let n = 0;
  while (bytes >= 1000 && n < units.length - 1) { bytes /= 1000; n++; }
  const digits = bytes >= 100 || !n ? 0 : 1;
  return `${bytes.toLocaleString(tongue(), { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: false })} ${units[n]}`;
}
