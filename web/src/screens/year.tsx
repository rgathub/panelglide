import { t, locale } from "../i18n";
import { useState } from "preact/hooks";
import { coverUrl, useLoad } from "../api";
import { comes, Picture } from "../cards";
import { pause } from "../kept";
import { to } from "../route";
import { duration, FULL_MONTH } from "../time";
import type { Comic, Year } from "../types";

const NUMBER = new Intl.NumberFormat(locale()), MONTH = new Intl.DateTimeFormat(locale(), { month: "short" }), LONG = new Intl.DateTimeFormat(locale(), { month: "long" });
const month = (n: number, format = MONTH) => format.format(new Date(2024, n, 1));

function figuresOf(y: Year): [string, string][] {
  const most = Math.max(...y.months);
  return [[t("Finished"), NUMBER.format(y.finished)], [t("Reading time"), duration(y.seconds)], [t("Pages"), NUMBER.format(y.pages)], [t("Days read"), NUMBER.format(y.days)],
    [t("Most days in a row"), NUMBER.format(y.run)], [t("Busiest month"), most ? month(y.months.indexOf(most), LONG) : t("None")]];
}

const load = (src: string) => new Promise<HTMLImageElement | null>((done) => {
  const image = new Image();
  image.onload = () => done(image);
  image.onerror = () => done(null);
  image.src = src;
});

const PATIENCE = 30_000;      // for all covers together, as someone waits for the picture
/** The covers that come. Those that a busy server does not make in time are left out. */
async function loadAll(sources: string[]) {
  const stop = new AbortController(), { signal } = stop, late = pause(PATIENCE, signal).then(() => { stop.abort(); return null; });
  const one = async (src: string) => await load(src) ?? (await comes(src, signal).catch(() => false) ? load(src) : null);
  const covers = await Promise.all(sources.map((src) => Promise.race([one(src), late])));
  stop.abort();
  return covers.filter((i) => i !== null);
}

/** Draws the year as one picture to share. */
async function draw(y: Year) {
  const W = 1080, H = 1350, SIDE = 72, canvas = document.createElement("canvas"), c = canvas.getContext("2d")!;
  canvas.width = W; canvas.height = H;
  await Promise.all([document.fonts.load("600 40px Barlow"), document.fonts.load("400 40px Barlow")]).catch(() => {});
  const write = (text: string, x: number, at: number, size: number, colour: string, bold = false, width = W - SIDE - x) => {
    c.font = `${bold ? 600 : 400} ${size}px Barlow, system-ui, sans-serif`;
    c.fillStyle = colour;
    let short = text;
    while (short.length > 1 && c.measureText(short).width > width) short = `${short.slice(0, short.endsWith("…") ? -2 : -1)}…`;
    c.fillText(short, x, at);
  };
  const TEXT = "#eeebe3", SOFT = "#a9b1bf", ACCENT = "#8fd0ea";
  c.fillStyle = "#262b34"; c.fillRect(0, 0, W, H);
  write(t("My {{year}} in PanelGlide", { year: String(y.year) }), SIDE, 140, 76, TEXT, true);
  figuresOf(y).forEach(([name, value], i) => {
    const x = SIDE + (i % 3) * 320, top = 240 + Math.floor(i / 3) * 140;
    write(value, x, top, 54, TEXT, true, 300);
    write(name, x, top + 40, 28, SOFT, false, 300);
  });
  const most = Math.max(...y.months, FULL_MONTH), step = (W - 2 * SIDE) / 12;
  y.months.forEach((seconds, i) => {
    const h = (seconds / most) * 180;
    c.fillStyle = ACCENT; c.beginPath(); c.roundRect(SIDE + i * step + 14, 690 - h, step - 28, h, [6, 6, 0, 0]); c.fill();
    write(month(i), SIDE + i * step + 14, 726, 24, SOFT, false, step);
  });
  c.fillStyle = "#3d4654"; c.fillRect(SIDE, 690, W - 2 * SIDE, 2);
  ([[t("Top series"), y.top_series], [t("Top authors"), y.top_authors]] as const).forEach(([name, list], i) => {
    const x = SIDE + i * 480;
    if (list.length) write(name, x, 810, 30, SOFT);
    list.slice(0, 3).forEach(([value], n) => write(value, x, 856 + n * 44, 34, TEXT, n === 0, 440));
  });
  const covers = await loadAll(y.covers.slice(-6).map((k) => coverUrl(k as Comic, 400)));
  covers.forEach((image, i) => {
    const w = 146, h = 219, x = SIDE + i * (w + 12), scale = Math.max(w / image.naturalWidth, h / image.naturalHeight), cut = [w / scale, h / scale] as const;
    c.drawImage(image, (image.naturalWidth - cut[0]) / 2, (image.naturalHeight - cut[1]) / 2, cut[0], cut[1], x, 1010, w, h);
  });
  write("PanelGlide", SIDE, 1296, 28, SOFT);
  return new Promise<Blob>((done, no) => canvas.toBlob((b) => (b ? done(b) : no(new Error(t("The picture could not be made")))), "image/png"));
}

export function YourYear() {
  const [chosen, choose] = useState(0), [busy, setBusy] = useState(false), [problem, setProblem] = useState("");
  const { data, error } = useLoad<Year>(chosen ? `stats/year?year=${chosen}` : "stats/year");
  const [shown, setShown] = useState<Year | null>(null);
  // The year before stays until the other one is here
  if (data && data !== shown) setShown(data);
  const y = data ?? shown;
  if (!y) return error ? <section><h2>{t("Your year")}</h2><p class="problem">{error}</p></section> : null;
  const most = Math.max(...y.months), busiest = y.months.indexOf(most), some = !!(y.seconds || y.finished || y.rated.length);
  const tell = (seconds: number, i: number) => t("{{when}}: {{what}}", { when: month(i, LONG), what: seconds ? duration(seconds) : t("no reading") });
  const share = async () => {
    setBusy(true);
    try {
      const url = URL.createObjectURL(await draw(y)), link = document.createElement("a");
      link.href = url;
      link.download = `panelglide-${y.year}.png`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  const Top = ({ name, list, href }: { name: string; list: [string, number][]; href?: (value: string) => string }) => !list.length ? null : (
    <section><h3>{name}</h3><ol>{list.map(([value, seconds]) => (
      <li key={value}>{href ? <a href={href(value)}>{value}<span>{duration(seconds)}</span></a> : <p>{value}<span>{duration(seconds)}</span></p>}</li>
    ))}</ol></section>
  );
  return (
    <section class="your-year" aria-label={t("Your year")}>
      <div class="year-head">
        <h2>{t("Your year")}</h2>
        <select aria-label={t("Year")} value={y.year} onChange={(e) => choose(Number(e.currentTarget.value))}>{y.years.map((n) => <option key={n} value={n}>{n}</option>)}</select>
        {some && <button class="button" disabled={busy} onClick={share}>{t("Save as picture")}</button>}
      </div>
      {(problem || error) && <p class="problem" role="alert">{problem || error}</p>}
      {!some ? <p>{t("No reading in {{year}} yet.", { year: String(y.year) })}</p> : (
        <>
          <dl class="figures">{figuresOf(y).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
          {!!most && (
            <div class="week months" role="img" aria-label={y.months.map(tell).join("; ")}>
              {y.months.map((seconds, i) => (
                <div key={i} title={tell(seconds, i)}>
                  <span>{i === busiest ? duration(seconds) : ""}</span>
                  <span class="plot" style={{ height: "100%" }}><i style={{ height: `${(seconds / Math.max(most, FULL_MONTH)) * 100}%` }} /></span>
                  <span>{month(i)}</span>
                </div>
              ))}
            </div>
          )}
          <div class="tops">
            <Top name={t("Top series")} list={y.top_series} />
            <Top name={t("Top authors")} list={y.top_authors} href={(a) => to("authors", a)} />
            <Top name={t("Top genres")} list={y.top_genres} href={(g) => to("library", "genre", g)} />
            <Top name={t("Top tags")} list={y.top_tags} href={(g) => to("library", "label", g)} />
            {!!y.rated.length && <section><h3>{t("Rated highest")}</h3><ol>{y.rated.map((c) => <li key={c.id}><a href={to("comic", c.id)}>{c.title}<span aria-label={t("{{stars}} of 5 stars", { stars: c.stars })}>★ {c.stars}</span></a></li>)}</ol></section>}
          </div>
          {!!y.covers.length && (
            <><h3>{t("Finished in {{year}}", { year: String(y.year) })}</h3><div class="done">{y.covers.map((c) => (
              <a key={c.id} href={to("comic", c.id)} title={c.title}><Picture alt={c.title} loading="lazy" src={coverUrl(c as Comic, 200)} /></a>
            ))}</div></>
          )}
        </>
      )}
    </section>
  );
}
