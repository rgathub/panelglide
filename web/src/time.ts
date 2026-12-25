/** Days, durations and sizes in words. */
const DAY = 86_400_000;

/** The last `n` days up to `today`, oldest first, as 2026-12-19. */
export const daysBack = (today: string, n: number) =>
  Array.from({ length: n }, (_, i) => new Date(Date.parse(today) - (n - 1 - i) * DAY).toISOString().slice(0, 10));

const DATE = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
/** The day of a time in seconds, as it goes after "last used". */
export function dayName(seconds: number, now = new Date()) {
  const then = new Date(seconds * 1000), midnight = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const days = (midnight(now) - midnight(then)) / DAY;
  return days === 0 ? "today" : days === 1 ? "yesterday" : `on ${DATE.format(then)}`;
}

/** "6 weeks ago", for what is weeks, months or years ago. */
export function ago(seconds: number, now = Date.now() / 1000) {
  const days = (now - seconds) / 86_400, [n, unit] = days < 60 ? [days / 7, "week"] : days < 365 ? [days / 30.4, "month"] : [days / 365.25, "year"];
  const whole = Math.max(1, Math.floor(n));
  return `${whole} ${unit}${whole === 1 ? "" : "s"} ago`;
}

export function duration(seconds: number) {
  const minutes = Math.round(seconds / 60);
  if (!minutes) return seconds > 0 ? "<1 min" : "0 min";
  const hours = Math.floor(minutes / 60);
  if (hours >= 24) return `${Math.round(minutes / 60)} h`;
  return !hours ? `${minutes} min` : minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`;
}

/** The least that a full bar stands for, so that a few seconds do not look like a day of reading. */
export const FULL_DAY = 600, FULL_MONTH = 3600;

/** How dark a day is in the year: none, up to 10, 30 and 60 minutes, more. */
export const level = (seconds: number) => (seconds <= 0 ? 0 : seconds < 600 ? 1 : seconds < 1800 ? 2 : seconds < 3600 ? 3 : 4);

export function size(bytes: number) {
  const units = ["bytes", "KB", "MB", "GB", "TB"];
  let n = 0;
  while (bytes >= 1000 && n < units.length - 1) { bytes /= 1000; n++; }
  return `${bytes >= 100 || !n ? Math.round(bytes) : bytes.toFixed(1)} ${units[n]}`;
}
