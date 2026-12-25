/** What this user read and when: of one title on its page, and of all day by day. */
import { t, locale } from "../i18n";
import { useEffect, useState } from "preact/hooks";
import { coverUrl, useLoad } from "../api";
import { Notice, Unready } from "../cards";
import { to, useScroll } from "../route";
import { duration } from "../time";
import type { Comic, OpenComic, Past, TitlePast } from "../types";

const DAY = new Intl.DateTimeFormat(locale(), { dateStyle: "medium" }), LONG = new Intl.DateTimeFormat(locale(), { weekday: "long", year: "numeric", month: "long", day: "numeric" });
/** Noon, so that it is that day whatever the clocks did. */
const at = (day: string) => new Date(`${day}T12:00:00`);
const told = (seconds: number, pages: number) => `${duration(seconds)}${pages ? `, ${t("{{count}} pages", { count: pages })}` : ""}`;

function heading(day: string, now = new Date()) {
  const back = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12).getTime() - at(day).getTime()) / 86_400_000);
  return back === 0 ? t("Today") : back === 1 ? t("Yesterday") : LONG.format(at(day));
}

export function TitleHistory({ comic: c }: { comic: OpenComic }) {
  const { data, reload } = useLoad<TitlePast>(`comics/${c.id}/history`);
  useEffect(() => { void reload(); }, [c.updated, c.finished]);       // the page loads the title again after each change
  if (!data || !(data.started || data.finishes.length || data.marked || data.days.length)) return null;
  const { started, finishes, marked, days } = data, sum = (what: "seconds" | "pages") => days.reduce((n, d) => n + d[what], 0);
  return (
    <section class="marks past-reading" aria-label={t("Reading history")}>
      <h2>{t("Reading history")}</h2>
      <dl>
        {started && <><dt>{t("Started")}</dt><dd>{DAY.format(at(started))}</dd></>}
        {(marked || !!finishes.length) && <><dt>{t("Finished")}</dt><dd>{[...finishes.map((at) => DAY.format(at * 1000)), ...(marked ? [t("on an unknown day, says Calibre")] : [])].join("; ")}</dd></>}
        {!!days.length && <><dt>{t("Time")}</dt><dd>{t("{{time}} on {{count}} days", { time: duration(sum("seconds")), count: days.length })}{!!sum("pages") && `, ${t("{{count}} pages", { count: sum("pages") })}`}</dd></>}
      </dl>
      {days.length > 1 && (
        <details>
          <summary>{t("Show each day")}</summary>
          <table>
            <thead><tr><th scope="col">{t("Day")}</th><th scope="col">{t("Time")}</th><th scope="col">{t("Pages")}</th></tr></thead>
            <tbody>{days.map((d) => <tr key={d.day}><td>{DAY.format(at(d.day))}</td><td>{duration(d.seconds)}</td><td>{d.pages}</td></tr>)}</tbody>
          </table>
        </details>
      )}
    </section>
  );
}

/** The parts after which more was asked for, so that Back finds them again. */
const unfolded = new Set<string>();

/** Some days, and those before them once they are asked for. */
function Days({ before }: { before?: string }) {
  const { data, error, reload } = useLoad<Past>(before ? `history?before=${before}` : "history"), [, redraw] = useState(0);
  useScroll(!before && !!data);
  if (!data) return error ? before ? <p class="problem" role="alert">{error} <button type="button" class="button" onClick={reload}>{t("Try again")}</button></p> : <Unready title={t("The history did not load")} error={error} /> : null;
  if (!before && !data.days.length) return <Notice title={t("Nothing read yet")}><p>{t("What you read shows here, day by day.")}</p><a class="button" href="#/library">{t("Library")}</a></Notice>;
  return (
    <>
      {data.days.map(({ day, titles }) => (
        <section key={day}>
          <h2>{heading(day)}</h2>
          <ul>
            {titles.map((tag) => {
              const inside = (
                <>
                  <span class="thumb">{!tag.deleted && <img src={coverUrl(tag as unknown as Comic, 200)} alt="" loading="lazy" onError={(e) => { e.currentTarget.hidden = true; }} />}</span>
                  <span><b>{tag.title}</b>{tag.deleted && <small>{t("deleted from the library")}</small>}</span>
                </>
              );
              return (
                <li key={tag.id}>
                  {tag.deleted ? <span class="title">{inside}</span> : <a class="title" href={to("comic", tag.id)}>{inside}</a>}
                  <span class="spent">{tag.seconds > 0 && told(tag.seconds, tag.pages)}{tag.finished && <strong>{t("Finished")}</strong>}</span>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {data.next && (unfolded.has(data.next) ? <Days before={data.next} />
        : <button type="button" class="button" onClick={() => { unfolded.add(data.next!); redraw((n) => n + 1); }}>{t("Show older days")}</button>)}
    </>
  );
}

export const HistoryPage = () => (
  <div class="history">
    <a class="back" href="#/stats">{t("Stats")}</a>
    <h1>{t("Reading history")}</h1>
    <Days />
  </div>
);
