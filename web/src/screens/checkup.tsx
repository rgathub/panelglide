/** Settings, Check-up: what in the libraries needs a look. Nothing changes until the admin says so. */
import { t } from "../i18n";
import type { ComponentChildren } from "preact";
import { useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Asking, Cover, focusTitle } from "../cards";
import { named } from "../languages";
import { progress } from "../library";
import { heard } from "../heard";
import { useMe } from "../me";
import { useMore } from "../more";
import { to } from "../route";
import { size } from "../time";
import type { CheckUp, Copy } from "../types";
import { LookUpThem } from "./lookup";
import { SpelledRow } from "./names";
import { toTrash } from "./trash";

/** Does something, and says why it did not work. */
type Act = (does: () => Promise<unknown>) => Promise<void>;
const WITHOUT: Record<string, (count: number) => string> = {
  author: (count) => t("{{count}} without an author", { count }), publisher: (count) => t("{{count}} without a publisher", { count }),
  year: (count) => t("{{count}} without a year", { count }), genre: (count) => t("{{count}} without a genre or tag", { count }),
  description: (count) => t("{{count}} without a description", { count }), cover: (count) => t("{{count}} without a cover file", { count }) };

function Part({ name, count, note, children }: { name: string; count: number; note: string; children: ComponentChildren }) {
  return (
    <details class="review" role="group" aria-label={name} open={count <= 20}>
      <summary><h2>{name}</h2> <span>{count.toLocaleString()}</span></summary>
      <p>{note}</p>
      {children}
    </details>
  );
}

const trash = async (ids: string[], files: { library: string; path: string }[] = []) => {
  const refused = await toTrash(ids, files);
  if (refused.length) throw new Error(refused.map((r) => `${r.title}: ${heard(r.problem)}.`).join(" "));
};

function OneCopy({ copy: c, ticked, last, onTick }: { copy: Copy; ticked: boolean; /** The only one that would stay. */ last: boolean; onTick: (on: boolean) => void }) {
  const { me } = useMe();
  const facts: [string, string | undefined][] = [[t("Library"), me.libraries.length > 1 ? me.libraries.find((l) => l.id === c.library)?.name : ""], [t("Volume"), c.series_index === null ? "" : `#${c.series_index}`], [t("Size"), size(c.size)], [c.kind === "book" ? t("Chapters") : t("Pages"), c.page_count ? String(c.page_count) : ""],
    [t("Publisher"), c.publisher], [t("Published"), c.published || String(c.year ?? "")], [t("ISBN"), c.isbn], [t("Language"), c.language && named(c.language)],
    [t("Read"), c.finished ? t("Finished") : c.place ? `${Math.round(progress(c) * 100)}%` : t("Not started")], [t("File"), c.path]];
  return (
    <li class={ticked ? "ticked" : undefined}>
      <a href={to("comic", c.id)} aria-label={t("Open {{title}}", { title: c.title })}><Cover comic={c} width={200} /></a>
      <div>
        <b>{c.title}</b>
        <dl>{facts.filter(([, value]) => value).map(([name, value]) => <><dt>{name}</dt><dd>{value}</dd></>)}</dl>
        <label><input type="checkbox" checked={ticked} disabled={last} onChange={(e) => onTick(e.currentTarget.checked)} />{last ? t("One copy has to stay") : t("Delete this copy")}</label>
      </div>
    </li>
  );
}

const MOST_PAGES = 10;
/** Which pages of a title could not be read. */
function BadPages({ pages }: { pages: [number, string][] }) {
  const [all, setAll] = useState(false), more = pages.length - MOST_PAGES;
  return (
    <>
      {(all ? pages : pages.slice(0, MOST_PAGES)).map(([number, name]) => <small key={number}>{t("Page {{number}}: {{name}}", { number: String(number), name: name.split(/[\\/]/).pop()! })}</small>)}
      {!all && more > 0 && <button type="button" class="button" onClick={() => setAll(true)}>{t("Show {{count}} more pages", { count: more })}</button>}
    </>
  );
}

/** The volume, when all of the copies are the same one. */
const numbered = (group: Copy[]) => (group[0]!.series_index !== null && group.every((c) => c.series_index === group[0]!.series_index) ? ` #${group[0]!.series_index}` : "");

function Twice({ group, act, busy }: { group: Copy[]; act: Act; busy: boolean }) {
  const [open, setOpen] = useState(false), [ticks, setTicks] = useState<Set<string>>(new Set());
  const { title, authors } = group[0]!, gone = group.filter((c) => ticks.has(c.id)).map((c) => c.id);
  return (
    <li>
      <span><b>{title}{numbered(group)}</b><small>{[authors.join(", "), t("{{count}} copies", { count: group.length })].filter(Boolean).join(", ")}</small></span>
      <div><button type="button" class="button" aria-expanded={open} aria-label={t("Compare the copies of {{title}}", { title: `${title}${numbered(group)}` })} onClick={() => setOpen(!open)}>{t("Compare")}</button></div>
      {open && (
        <div class="compared">
          <ul class="copies" aria-label={t("Copies of {{title}}", { title })}>
            {group.map((c) => <OneCopy key={c.id} copy={c} ticked={ticks.has(c.id)} last={!ticks.has(c.id) && gone.length === group.length - 1}
              onTick={(on) => { const next = new Set(gone); if (on) next.add(c.id); else next.delete(c.id); setTicks(next); }} />)}
          </ul>
          <button type="button" class="button" disabled={busy || !gone.length} onClick={() => act(() => trash(gone))}>{gone.length ? t("Move {{count}} to the trash", { count: gone.length }) : t("Move to the trash")}</button>
          <button type="button" class="button" disabled={busy} onClick={() => act(() => api("checkup/kept", { method: "PUT", body: { comics: group.map((c) => c.id) } }))}>{t("Keep all")}</button>
          <small>{t("Keep all takes this title off the list, until there is another copy of it.")}</small>
        </div>
      )}
    </li>
  );
}

function Gone({ gone, act, busy }: { gone: CheckUp["gone"]; act: Act; busy: boolean }) {
  const { some, end } = useMore(gone, "gone");
  const clear = async (ids: string[]) => {
    const { cleared } = await api<{ cleared: number }>("comics/clear", { method: "POST", body: { comics: ids } });
    if (cleared < ids.length) throw new Error(t("{{count}} are not cleared, as their files are back. To show them, press Rescan in Settings, Libraries.", { count: ids.length - cleared }));
  };
  return (
    <>
      {gone.length > 1 && (
        <Asking button={t("Clear all {{count}}", { count: gone.length })} sure={t("Clear them")} onYes={() => act(() => clear(gone.map((c) => c.id)))}>{t("These titles leave the library. What was read stays, and comes back with the same file.")}</Asking>
      )}
      <ul class="rows">
        {some.map((c) => <li key={c.id}><span><b>{c.title}</b><small>{c.path}</small></span>
          <div><button type="button" class="button" disabled={busy} aria-label={t("Clear {{title}}", { title: c.title })} onClick={() => act(() => clear([c.id]))}>{t("Clear")}</button></div></li>)}
      </ul>
      {end}
    </>
  );
}

export function CheckUpPage() {
  const { me, pick } = useMe(), [library, setLibrary] = useState(""), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  const { data: d, error, reload } = useLoad<CheckUp>(`checkup${library && `?library=${encodeURIComponent(library)}`}`);
  const act: Act = async (does) => {
    setBusy(true);
    setProblem("");
    try {
      await does();
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
    setBusy(false);
    if (document.activeElement === document.body) focusTitle();     // the button went with what it was for
  };
  const twice = useMore(d?.twice ?? [], `twice ${library}`), broken = useMore(d?.broken ?? [], `broken ${library}`), failed = useMore(d?.failed ?? [], `failed ${library}`);
  const pages = useMore(d?.pages ?? [], `pages ${library}`), columns = useMore(d?.columns ?? [], `columns ${library}`);
  const spelled = useMore(d?.spelled ?? [], `spelled ${library}`);
  const lacks = me.libraries.map((l) => ({ ...l, names: Object.keys(WITHOUT).filter((name) => d?.lacks[l.id]?.[name]) })).filter((l) => l.names.length);
  return (
    <section class="settings checkup">
      <h1>{t("Check-up")}</h1>
      <p>{t("What in your libraries needs a look, as of the last scan. Nothing changes by itself.")}</p>
      {me.libraries.length > 1 && (
        <label class="look-in">{t("Look in")}<select class="field" value={library} onChange={(e) => setLibrary(e.currentTarget.value)}>
            <option value="">{t("All libraries")}</option>
            {me.libraries.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
        </label>
      )}
      {(problem || error) && <p class="problem" role="alert">{problem || error}</p>}
      {d && !d.twice.length && !d.gone.length && !d.broken.length && !d.failed.length && !d.pages.length && !d.columns.length && !d.spelled.length && !lacks.length && <p>{t("Nothing needs a look.")}</p>}
      {!!d?.twice.length && (
        <Part name={t("More than once")} count={d.twice.length} note={t("The same title and authors, or the very same file. Compare the copies, and choose which to keep.")}>
          <ul class="rows">{twice.some.map((group) => <Twice key={JSON.stringify([group[0]!.kind, group[0]!.title, group[0]!.authors, group[0]!.series_index])} group={group} act={act} busy={busy} />)}</ul>
          {twice.end}
        </Part>
      )}
      {!!d?.gone.length && (
        <Part name={t("File is gone")} count={d.gone.length} note={t("These titles are in the library, but their files are not in the folder any more.")}>
          <Gone key={library} gone={d.gone} act={act} busy={busy} />
        </Part>
      )}
      {!!(d?.broken.length || d?.failed.length) && (
        <Part name={t("Cannot be read")} count={d.broken.length + d.failed.length} note={t("These files are damaged, or are not what their name says.")}>
          <ul class="rows">
            {failed.some.map((c) => <li key={c.id}><span><b><a href={to("comic", c.id)}>{c.title}</a></b><small>{c.error && heard(c.error)}</small></span>
              <div>
                <button type="button" class="button" disabled={busy} aria-label={t("Try {{title}} again", { title: c.title })} onClick={() => act(() => api(`comics/${c.id}/process`, { method: "POST" }))}>{t("Try again")}</button>
                <button type="button" class="button" disabled={busy} aria-label={t("Move {{title}} to the trash", { title: c.title })} onClick={() => act(() => trash([c.id]))}>{t("Move to the trash")}</button>
              </div></li>)}
            {broken.some.map((f) => <li key={f.library + f.path}><span><b>{f.path}</b><small>{size(f.size)}</small></span>
              <div><button type="button" class="button" disabled={busy} aria-label={t("Move {{title}} to the trash", { title: f.path })} onClick={() => act(() => trash([], [{ library: f.library, path: f.path }]))}>{t("Move to the trash")}</button></div></li>)}
          </ul>
          {failed.end}{broken.end}
        </Part>
      )}
      {!!d?.pages.length && (
        <Part name={t("Pages that could not be read")} count={d.pages.length} note={t("These pages are damaged, or larger than the limit in Settings, Libraries. The rest of each title is fine. To repair one, replace its file with a better copy.")}>
          <ul class="rows">{pages.some.map((c) => <li key={c.id}><span><b><a href={to("comic", c.id)}>{c.title}</a></b><BadPages pages={c.pages} /></span></li>)}</ul>
          {pages.end}
        </Part>
      )}
      {!!d?.columns.length && (
        <Part name={t("Magazines without columns")} count={d.columns.length} note={t("Their columns could not be found, so they open in page width.")}>
          <ul class="rows">{columns.some.map((c) => <li key={c.id}><span><b><a href={to("comic", c.id)}>{c.title}</a></b><small>{c.error && heard(c.error)}</small></span>
            <div><button type="button" class="button" disabled={busy} aria-label={t("Try {{title}} again", { title: c.title })} onClick={() => act(() => api(`comics/${c.id}/guided`, { method: "POST" }))}>{t("Try again")}</button></div></li>)}</ul>
          {columns.end}
        </Part>
      )}
      {!!d?.spelled.length && (
        <Part name={t("Spelled in different ways")} count={d.spelled.length} note={t("These names differ only in capitals, accents, spaces or punctuation. The one you choose counts in all titles, and can be undone in Settings, Names.")}>
          <ul class="rows">{spelled.some.map((one) => <SpelledRow key={JSON.stringify(one)} one={one} busy={busy} act={act} />)}</ul>
          {spelled.end}
        </Part>
      )}
      {!!lacks.length && (
        <div class="review" role="group" aria-label={t("Missing details")}>
          <h2>{t("Missing details")}</h2>
          <p>{t("Each opens the library with only these titles, to edit one or many. A title without a cover file shows its first page, or the picture in the book.")}</p>
          {lacks.map((l) => (
            <div key={l.id}>
              {me.libraries.length > 1 && <h3>{l.name}</h3>}
              <ul class="lacking">{l.names.map((name) => <li key={name}><a href={to("library", "lacks", name)} onClick={() => pick(l.id)}>{WITHOUT[name]!(d!.lacks[l.id]![name]!)}</a></li>)}</ul>
              <LookUpThem library={l.id} name={me.libraries.length > 1 ? t("Look up what is missing in {{name}}", { name: l.name }) : t("Look up what is missing")} />
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
