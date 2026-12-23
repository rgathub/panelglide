import { useEffect, useRef, useState } from "preact/hooks";
import { useLoad } from "../api";
import { useMe, within } from "../me";
import { Notice } from "../cards";
import { Version } from "../frame";
import { to, useScroll } from "../route";
import { daysBack, duration, FULL_DAY, level, size } from "../time";
import type { Stats } from "../types";
import { YourYear } from "./year";

const DATE = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const WEEKDAY = new Intl.DateTimeFormat(undefined, { weekday: "short", timeZone: "UTC" });
const NUMBER = new Intl.NumberFormat();

export function StatsPage() {
  const { data: s, error } = useLoad<Stats>(within("stats", useMe().library));
  const [shown, setShown] = useState("");
  const year = useRef<HTMLDivElement>(null);
  useScroll(!!s);
  useEffect(() => { if (year.current) year.current.scrollLeft = year.current.scrollWidth; }, [!!s]);
  if (!s) return error ? <Notice title="The stats did not load"><p>{error}</p></Notice> : null;

  const read = new Map(s.days.map((d) => [d.day, d]));
  const seconds = (day: string) => read.get(day)?.seconds ?? 0;
  const week = daysBack(s.today, 7), days = daysBack(s.today, 365);
  const most = Math.max(...week.map(seconds), FULL_DAY);
  const total = (list: string[]) => list.reduce((sum, day) => sum + seconds(day), 0);
  const tell = (day: string) => `${DATE.format(new Date(day))}: ${seconds(day) ? duration(seconds(day)) : "no reading"}`;
  const figures: [string, string][] = [
    ["Comics", NUMBER.format(s.comics)], ...(s.counted ? [["Pages", NUMBER.format(s.pages)] as [string, string]] : []), ["Series", NUMBER.format(s.series)],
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
    <section><h2>{name}</h2><ol>{list.map(([value, n]) => <li key={value}><a href={href(value)}>{value}<span>{n}</span></a></li>)}</ol></section>
  );
  return (
    <div class="stats">
      <h1>Stats</h1>
      <section><h2>Reading</h2><Figures list={reading} /></section>
      <section>
        <h2>Last 7 days</h2>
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
        <h2>The past year</h2>
        <div class="year" ref={year} role="img" aria-label={`${duration(total(days))} of reading in the last 365 days`}
          onPointerOver={(e) => setShown((e.target as HTMLElement).dataset.day ?? "")} onPointerLeave={(e) => { if (e.pointerType !== "touch") setShown(""); }}>
          {days.map((day, i) => (
            <i key={day} class={`l${level(seconds(day))}`} data-day={day}
              style={i ? undefined : { gridRowStart: new Date(day).getUTCDay() + 1 }} />
          ))}
        </div>
        <p class="readout">{shown ? tell(shown) : "Point at a day, or tap it, to see its reading time"}</p>
        <p class="key">None <span class="year">{[0, 1, 2, 3, 4].map((l) => <i key={l} class={`l${l}`} />)}</span> an hour or more</p>
        {!!s.days.length && (
          <details>
            <summary>Show as a table</summary>
            <table>
              <thead><tr><th>Day</th><th>Time</th><th>Pages</th></tr></thead>
              <tbody>{[...s.days].reverse().map((d) => <tr key={d.day}><td>{DATE.format(new Date(d.day))}</td><td>{duration(d.seconds)}</td><td>{d.pages}</td></tr>)}</tbody>
            </table>
          </details>
        )}
      </section>
      <YourYear />
      <section><h2>Library</h2><Figures list={figures} />
        {s.counted < s.comics && <p class="key">{s.counted ? `Pages of ${NUMBER.format(s.counted)} of the ${NUMBER.format(s.comics)} comics. The others are counted when their panels are found.` : "Pages are counted when panels are found."}</p>}
      </section>
      <div class="tops">
        <Top name="Top genres" list={s.top_genres} href={(g) => to("library", "genre", g)} />
        <Top name="Top authors" list={s.top_authors} href={(a) => to("authors", a)} />
      </div>
    </div>
  );
}

export const More = () =>
  <><nav class="more" aria-label="More"><a href="#/authors">Authors</a><a href="#/bookmarks">Bookmarks</a><a href="#/stats">Stats</a><a href="#/settings">Settings</a></nav><Version /></>;
