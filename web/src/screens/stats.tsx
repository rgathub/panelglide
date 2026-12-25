import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import { useLoad } from "../api";
import { useMe, within } from "../me";
import { Unready } from "../cards";
import { Version } from "../frame";
import { to, useScroll } from "../route";
import { daysBack, duration, FULL_DAY, level, size } from "../time";
import type { Stats } from "../types";
import { YourYear } from "./year";

const DATE = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const MONTH = new Intl.DateTimeFormat(undefined, { month: "short", timeZone: "UTC" });
const WEEKDAY = new Intl.DateTimeFormat(undefined, { weekday: "short", timeZone: "UTC" });
const NUMBER = new Intl.NumberFormat();

export function StatsPage() {
  const { data: s, error } = useLoad<Stats>(within("stats", useMe().library));
  const [shown, setShown] = useState("");
  const year = useRef<HTMLDivElement>(null);
  useScroll(!!s);
  useEffect(() => { if (year.current) year.current.scrollLeft = year.current.scrollWidth; }, [!!s]);
  if (!s) return <Unready title={t("The stats did not load")} error={error} />;

  const read = new Map(s.days.map((d) => [d.day, d]));
  const seconds = (day: string) => read.get(day)?.seconds ?? 0;
  const week = daysBack(s.today, 7), days = daysBack(s.today, 365);
  const most = Math.max(...week.map(seconds), FULL_DAY);
  // A column is a week, from Sunday. Each month is named above its first whole week
  const first = new Date(days[0]!).getUTCDay(), column = (i: number) => Math.floor((i + first) / 7) + 1;
  const months = days.flatMap((day, i) => (Number(day.slice(8)) <= 7 && (i + first) % 7 === 0 ? [{ day, at: column(i) }] : []));
  const total = (list: string[]) => list.reduce((sum, day) => sum + seconds(day), 0);
  const tell = (day: string) => `${DATE.format(new Date(day))}: ${seconds(day) ? duration(seconds(day)) : "no reading"}`;
  const figures: [string, string][] = [
    [!s.books ? "Comics" : s.books === s.comics ? "Books" : "Comics and books", NUMBER.format(s.comics)], ...(s.counted ? [["Pages", NUMBER.format(s.pages)] as [string, string]] : []), ["Series", NUMBER.format(s.series)],
    ["Authors", NUMBER.format(s.authors)], ["Size", size(s.bytes)],
  ];
  const reading: [string, string][] = [
    ["Last 7 days", duration(total(week))], ["Last 365 days", duration(total(days))], ["Days in a row", NUMBER.format(s.run.now)],
    ["Most days in a row", NUMBER.format(s.run.longest)], ["Finished this year", NUMBER.format(s.finished.year)],
    ["Finished in all", NUMBER.format(s.finished.all)],
  ];
  const Figures = ({ list }: { list: [string, string][] }) =>
    <dl class="figures">{list.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;
  const Top = ({ name, list, href }: { name: string; list: [string, number][]; href: (value: string) => string }) => !list.length ? null : (
    <section><h2>{name}</h2><ol>{list.map(([value, n]) => <li key={value}><a href={href(value)}>{value}<span>{NUMBER.format(n)}</span></a></li>)}</ol></section>
  );
  return (
    <div class="stats">
      <h1>{t("Stats")}</h1>
      <section><h2>{t("Reading")}</h2><Figures list={reading} /><p><a class="button" href="#/stats/history">{t("Reading history")}</a></p></section>
      <section>
        <h2>{t("Last 7 days")}</h2>
        <div class="week" role="img" aria-label={week.map(tell).join("; ")}>
          {week.map((day) => (
            <div key={day} title={tell(day)}>
              <span>{seconds(day) ? duration(seconds(day)) : ""}</span>
              <span class="plot" style={{ height: "100%" }}><i style={{ height: `${(seconds(day) / most) * 100}%` }} /></span>
              <span>{WEEKDAY.format(new Date(day))}</span>
            </div>
          ))}
        </div>
      </section>
      <section>
        <h2>{t("The past year")}</h2>
        <div class="past">
        <div class="weekdays" aria-hidden="true">{week.map((day) => new Date(day)).filter((d) => d.getUTCDay() % 2).map((d) => <span key={d.getUTCDay()} style={{ gridRowStart: d.getUTCDay() + 2 }}>{WEEKDAY.format(d)}</span>)}</div>
        <div class="year" ref={year} role="img" aria-label={`${duration(total(days))} of reading in the last 365 days`}
          onPointerOver={(e) => setShown((e.target as HTMLElement).dataset.day ?? "")} onPointerLeave={(e) => { if (e.pointerType !== "touch") setShown(""); }}>
          {months.map(({ day, at }) => <span key={day} style={{ gridColumnStart: at }}>{MONTH.format(new Date(day))}</span>)}
          {days.map((day, i) => (
            <i key={day} class={`l${level(seconds(day))}`} data-day={day}
              style={{ gridRowStart: ((i + first) % 7) + 2, gridColumnStart: column(i) }} />
          ))}
        </div>
        </div>
        <p class="readout">{shown ? tell(shown) : t("Point at a day, or tap it, to see its reading time")}</p>
        <p class="key">None <span class="year">{[0, 1, 2, 3, 4].map((l) => <i key={l} class={`l${l}`} />)}</span> an hour or more</p>
        {!!s.days.length && (
          <details>
            <summary>{t("Show as a table")}</summary>
            <table>
              <thead><tr><th>{t("Day")}</th><th>{t("Time")}</th><th>{t("Pages")}</th></tr></thead>
              <tbody>{[...s.days].reverse().map((d) => <tr key={d.day}><td>{DATE.format(new Date(d.day))}</td><td>{duration(d.seconds)}</td><td>{d.pages}</td></tr>)}</tbody>
            </table>
          </details>
        )}
      </section>
      <YourYear />
      <section><h2>{t("Library")}</h2><Figures list={figures} />
        {s.counted < s.comics - s.books && <p class="key">{s.counted ? `Pages of ${NUMBER.format(s.counted)} of the ${NUMBER.format(s.comics - s.books)} comics. The others are counted when their panels are found.` : t("Pages are counted when panels are found.")}</p>}
      </section>
      <div class="tops">
        <Top name="Top genres" list={s.top_genres} href={(g) => to("library", "genre", g)} />
        <Top name="Top authors" list={s.top_authors} href={(a) => to("authors", a)} />
      </div>
    </div>
  );
}

export const More = () =>
  <><nav class="more" aria-label={t("More")}><a href="#/authors">{t("Authors")}</a><a href="#/bookmarks">{t("Bookmarks")}</a><a href="#/stats">{t("Stats")}</a><a href="#/settings">{t("Settings")}</a></nav><Version /></>;
