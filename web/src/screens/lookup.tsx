/** Looking up the details of many titles: the button that asks for it, and the page with what was found. Nothing is saved until someone accepts it. */
import { t, locale } from "../i18n";
import { useEffect, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Asking, enter, focusTitle, Unready, useReturn } from "../cards";
import { named } from "../languages";
import { heard } from "../heard";
import { MATCHED } from "../match";
import { useComics, useMe } from "../me";
import { Say } from "../say";
import { to } from "../route";
import type { Field, LookedUp, Suggestion } from "../types";
import { usePicture } from "./match";

type Wanted = Field | "cover";
const NAMES: Partial<Record<Wanted, string>> = { title: t("Title"), authors: t("Authors"), series: t("Series", { count: 1 }), series_index: t("Number"), publisher: t("Publisher"), year: t("Year"), genres: t("Genres"),
  description: t("Description"), characters: t("Characters"), teams: t("Teams"), arcs: t("Story arcs"), language: t("Language"), isbn: t("ISBN"), cover: t("Cover") };
const ASKED: Wanted[] = ["authors", "publisher", "year", "genres", "description", "language", "isbn", "cover"], FIRST: Wanted[] = ["authors", "publisher", "year", "genres", "description"];
const empty = (v: unknown) => v === null || v === undefined || v === "" || v === false || (Array.isArray(v) && !v.length);
const said = (f: Wanted, v: unknown) => (f === "language" && v ? named(String(v)) : Array.isArray(v) ? v.join(", ") : empty(v) ? "" : String(v));

/** Asks which details to look for. For these titles, or for a whole library. */
export function LookUpThem({ comics, library, name = t("Look up") }: { comics?: string[]; library?: string; name?: string }) {
  const [open, setOpen] = useState(false), [fields, setFields] = useState<Wanted[]>(FIRST), [again, setAgain] = useState(false), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  const opener = useReturn(open), some = !!library || !!comics?.length, shown = open && some;
  const go = async () => {
    setBusy(true);
    try {
      const { added } = await api<{ added: number }>("lookup", { method: "POST", body: { ...(library ? { library } : { comics }), fields, again } });
      if (added) location.hash = to("settings", "lookup");
      else setProblem(t("There is nothing to look up: these have all of that, or were looked up before."));
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  return (
    <div class="collect">
      <button type="button" class="button" ref={opener} aria-expanded={shown} disabled={!some} onClick={() => { setProblem(""); setOpen(!shown); }}>{name}</button>
      {shown && (
        <fieldset ref={enter} aria-label={t("Look up")}>
          <p class="whole">{t("Only what a title lacks is looked for, with its title, author, series, number and ISBN. You see what was found before anything is saved.")}</p>
          {ASKED.map((f) => <label key={f}><input type="checkbox" checked={fields.includes(f)} onChange={(e) => { const on = e.currentTarget.checked; setFields((now) => (on ? [...now, f] : now.filter((x) => x !== f))); }} />{NAMES[f]}</label>)}
          <label class="whole"><input type="checkbox" checked={again} onChange={(e) => setAgain(e.currentTarget.checked)} />{t("Also those that were looked up before")}</label>
          {problem && <p class="problem" role="alert">{problem}</p>}
          <p class="actions whole">
            <button type="button" class="button main" disabled={busy || !fields.length} onClick={go}>{library ? t("Look up all titles") : t("Look up {{count}} titles", { count: comics!.length })}</button>
            <button type="button" class="button" onClick={() => setOpen(false)}>{t("Cancel")}</button>
          </p>
        </fieldset>
      )}
    </div>
  );
}

function FoundCover({ url }: { url: string }) {
  const { src } = usePicture(url);
  return src ? <img class="found-cover" src={src} alt={t("The found cover")} /> : <>{t("Fetching…")}</>;
}

function One({ one: s, busy, act }: { one: Suggestion; busy: boolean; act: (does: () => Promise<string | void>) => Promise<void> }) {
  const [at, setAt] = useState(0), result = s.results[at]!, now = s.now;
  const fields = ([...MATCHED, "cover"] as Wanted[]).filter((f) => !empty(result[f]) && (f === "cover" || JSON.stringify(now[f]) !== JSON.stringify(result[f])));
  const first = (r: Suggestion["results"][number]) => s.wanted.filter((f) => empty(now[f]) && !empty(r[f]));
  const [ticks, setTicks] = useState<Wanted[]>(first(result));
  return (
    <li>
      <span><b><a href={to("comic", s.id)}>{s.title}</a></b><small>{[now.authors.join(", "), s.sure ? t("Sure") : t("Unsure")].filter(Boolean).join(", ")}</small></span>
      <div>
        <button type="button" class="button" aria-label={t("Accept for {{title}}", { title: s.title })} disabled={busy || !ticks.length} onClick={() => act(async () => {
          const { no_cover } = await api<{ no_cover: string[] }>("lookup/accept", { method: "POST", body: { titles: [{ id: s.id, result: at, fields: ticks }] } });
          if (no_cover.length) return t("The cover of {{title}} did not come. The rest is saved.", { title: s.title });
        })}>{t("Accept")}</button>
        <button type="button" class="button" aria-label={t("Refuse for {{title}}", { title: s.title })} disabled={busy} onClick={() => act(() => api("lookup/refuse", { method: "POST", body: { comics: [s.id] } }))}>{t("Refuse")}</button>
      </div>
      <div class="found">
        {s.results.length > 1 ? (
          <label>{t("Found")}<select class="field" value={at} onChange={(e) => { const i = Number(e.currentTarget.value); setAt(i); setTicks(first(s.results[i]!)); }}>
              {s.results.map((r, i) => <option key={i} value={i}>{[r.title || r.series, r.authors[0], r.publisher, r.year].filter(Boolean).join(", ")}</option>)}
            </select>
          </label>
        ) : <p>{t("Found: {{found}}", { found: [result.title || result.series, result.authors.join(", ")].filter(Boolean).join(", ") })}</p>}
        <table class="compare">
          <thead><tr><th scope="col">{t("Take")}</th><th scope="col">{t("Now")}</th><th scope="col">{t("Found")}</th></tr></thead>
          <tbody>
            {fields.map((f) => (
              <tr key={f}>
                <td><label><input type="checkbox" checked={ticks.includes(f)} onChange={(e) => { const on = e.currentTarget.checked; setTicks((tag) => (on ? [...tag, f] : tag.filter((x) => x !== f))); }} />{NAMES[f]}</label></td>
                <td>{f === "cover" ? <small>{now.cover ? t("has one") : t("none")}</small> : said(f, now[f]) || <small>{t("nothing")}</small>}</td>
                <td>{f === "cover" ? <FoundCover url={result.cover!} /> : said(f, result[f])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </li>
  );
}

export function LookupPage() {
  const { data: d, error, reload } = useLoad<LookedUp>("lookup"), { data: found, reload: again } = useLoad<{ titles: Suggestion[] }>("lookup/suggestions");
  const { reload: comics } = useComics(), { me } = useMe(), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  const known = d ? d.sure + d.unsure : 0;
  useEffect(() => {
    if (!d?.running) return;
    const timer = setInterval(() => { if (!document.hidden) void reload(); }, 2000);
    return () => clearInterval(timer);
  }, [d?.running]);
  useEffect(() => { if (d) void again(); }, [known]);        // more was found
  if (!d) return <Unready title={t("The look-up did not load")} error={error} />;
  const act = async (does: () => Promise<string | void>) => {
    setBusy(true);
    setProblem("");
    try {
      setProblem((await does()) || "");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await Promise.all([reload(), again(), comics()]);
    setBusy(false);
    if (document.activeElement === document.body) focusTitle();
  };
  const titles = found?.titles ?? [];
  return (
    <div class="settings lookup">
      <h1>{t("Look-up")}</h1>
      <p>{me.admin ? <Say text="Details found for titles that lack some. Accept or refuse each; nothing is saved before. To look up more, use Select in the library, or <a>Check-up</a>." a={(inside: string) => <a href="#/settings/checkup">{inside}</a>} />
        : t("Details found for titles that lack some. Accept or refuse each; nothing is saved before. To look up more, use Select in the library.")}</p>
      {(problem || error) && <p class="problem" role="alert">{problem || error}</p>}
      {!!d.waiting && (
        <div class="waiting-ones">
          <p role="status">{t("{{count}} titles still to look up.", { count: d.waiting })}{d.problem && ` ${heard(d.problem)}.`.replace(/\.\.$/, ".")}{d.until && ` ${t("It goes on by itself at {{time}}.", { time: new Date(d.until * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }) })}`}</p>
          <button type="button" class="button" onClick={() => act(() => api("lookup", { method: "DELETE" }))}>{t("Stop")}</button>
        </div>
      )}
      {!!d.none && <p>{t("Nothing was found for {{count}} titles.", { count: d.none })}</p>}
      {!!d.failed && <p>{t("{{count}} titles could not be looked up. Look them up again to try once more.", { count: d.failed })}</p>}
      {!known && !d.waiting && <p>{t("There is nothing to accept.")}</p>}
      {!!d.sure && (
        <Asking button={t("Accept all sure ones")} sure={t("Accept {{count}} titles", { count: d.sure })} onYes={() => act(async () => {
          const { no_cover } = await api<{ no_cover: string[] }>("lookup/accept", { method: "POST", body: { sure: true } });
          if (no_cover.length) return t("{{count}} covers did not come. The rest is saved.", { count: no_cover.length });
        })}>{t("The details that are missing are taken from the first result. Each can be undone in Edit details.")}</Asking>
      )}
      <ul class="rows suggestions" aria-label={t("Suggestions")}>{titles.map((s) => <One key={s.id} one={s} busy={busy} act={act} />)}</ul>
      {known > titles.length && <p>{t("{{count}} more come once these are done.", { count: known - titles.length })}</p>}
    </div>
  );
}
