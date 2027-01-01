/** Correcting the details of one comic. Several at once are in grid.tsx. */
import { t, locale } from "../i18n";
import type { ComponentChildren } from "preact";
import { useEffect, useId, useMemo, useRef, useState } from "preact/hooks";
import { api, Refused, refusedWith, useLoad } from "../api";
import { changes, type Draft, draftOf, type ListField, valuesOf } from "../edit";
import { Chips } from "../chips";
import { FilesTab } from "./files";
import { MakeCover, type Words } from "./making";
import { MatchTab } from "./match";
import { compare, countNames } from "../library";
import { languages, named } from "../languages";
import { useMe } from "../me";
import { goTo, leaveGuarded, useGuard } from "../route";
import type { Comic, Details, Field, Values } from "../types";

const unique = (values: string[]) => [...new Set(values.filter(Boolean))].sort(compare);

/** Names used so far, in everything this user can see. */
function useSuggestions() {
  const { data = [] } = useLoad<Comic[]>("comics");
  return useMemo(() => ({
    authors: unique(data.flatMap((c) => c.authors)), genres: countNames(data, "genres").map(([name]) => name), labels: countNames(data, "labels").map(([name]) => name),
    series: unique(data.map((c) => c.series)), publisher: unique(data.map((c) => c.publisher)),
    characters: unique(data.flatMap((c) => c.characters ?? [])), teams: unique(data.flatMap((c) => c.teams ?? [])), arcs: unique(data.flatMap((c) => c.arcs ?? [])),
    language: unique(data.map((c) => c.language ?? "")),
  }), [data]);
}

const Options = ({ id, values }: { id: string; values: string[] }) => <datalist id={id}>{values.map((v) => <option key={v} value={v} />)}</datalist>;

type TextProps = { label: string; value: string; onValue: (value: string) => void; options?: string[]; number?: { min?: number; max?: number; step?: number }; needed?: boolean; disabled?: boolean };
function Text({ label, value, onValue, options, number, needed, disabled }: TextProps) {
  const id = useId();
  return (
    <>
      <input class="field" aria-label={label} value={value} required={needed} disabled={disabled} autocomplete="off" list={options && id}
        {...(number ? { type: "number", step: "any", inputMode: "decimal", ...number } : { maxLength: 500 })}
        onInput={(e) => onValue(e.currentTarget.value)} />
      {options && <Options id={id} values={options} />}
    </>
  );
}

/** Asks before changes are lost, wherever the way out was. */
export function Leaving({ changed, label = t("Leave without saving?"), text = t("Your changes are not saved."), stay = t("Keep editing"), go = t("Leave without saving") }:
  { changed: boolean; label?: string; text?: string; stay?: string; go?: string }) {
  const [asking, setAsking] = useState(false), keep = useRef<HTMLButtonElement>(null), before = useRef<Element | null>(null);
  useGuard(changed, () => { before.current = document.activeElement; setAsking(true); });
  useEffect(() => { if (asking) keep.current?.focus(); }, [asking]);
  useEffect(() => { if (!changed) setAsking(false); }, [changed]);      // nothing to lose any more
  if (!asking) return null;
  return (
    <div class="asking leaving" role="alertdialog" aria-label={label}>
      <span>{text}</span>
      <button type="button" class="button" ref={keep} onClick={() => { setAsking(false); (before.current as HTMLElement | null)?.focus(); }}>{stay}</button>
      <button type="button" class="button" onClick={leaveGuarded}>{go}</button>
    </div>
  );
}

/** Goes on after saving, unless the person has left the form meanwhile. */
export function useGoOn() {
  const here = useRef(true);
  useEffect(() => () => { here.current = false; }, []);
  return (address: string) => { if (here.current) goTo(address); };
}

type Problem = { text: string; field?: string } | null;
const problemOf = (e: unknown): Problem => ({ text: (e as Error).message, field: e instanceof Refused ? e.field : undefined });
const Said = ({ problem }: { problem: Problem }) => (problem ? <p class="problem" role="alert">{problem.text}</p> : null);

const NAMES: Record<Field, string> = {
  title: t("Title"), authors: t("Authors"), series: t("Series", { count: 1 }), series_index: t("Number in the series"), publisher: t("Publisher"), year: t("Year"), genres: t("Genres"), labels: t("Tags"), description: t("Description"), roles: t("Roles"),
  characters: t("Characters"), teams: t("Teams"), arcs: t("Story arcs"), language: t("Language"), isbn: t("ISBN"),
};
const USE_FOUND: Record<Field, string> = {
  title: t("Use the found title"), authors: t("Use the found authors"), series: t("Use the found series"), series_index: t("Use the found number in the series"), publisher: t("Use the found publisher"),
  year: t("Use the found year"), genres: t("Use the found genres"), labels: t("Use the found tags"), description: t("Use the found description"), roles: t("Use the found roles"), characters: t("Use the found characters"),
  teams: t("Use the found teams"), arcs: t("Use the found story arcs"), language: t("Use the found language"), isbn: t("Use the found isbn"),
};
const DAY = new Intl.DateTimeFormat(locale(), { dateStyle: "medium" });
const YEAR = { min: 1000, max: 9999, step: 1 }, NUMBER = { min: 0, max: 100_000 };
const MANGA = t("Adding Manga does not turn the reading direction. That has its own button on the comic’s page.");

export type Tab = "details" | "cover" | "match" | "files";
/** `changed` is set as the form is drawn, so a key pressed right after typing already knows. */
export type Shown = { tab: Tab; onTab: (tab: Tab) => void; from: string; changed: { current: boolean }; onTitle: (title: string) => void };

/** The details of one comic, in the edit window. */
export function EditComic({ id, ...shown }: { id: string } & Shown) {
  const [details, setDetails] = useState<Details | null>(null), [error, setError] = useState(""), [loaded, setLoaded] = useState(0);
  const { me } = useMe();
  useEffect(() => {
    // Not from the last visit: the form must start from what is saved now
    if (me.edit) api<Details>(`comics/${encodeURIComponent(id)}/details`).then((d) => { setDetails(d); shown.onTitle(d.values.title); },
      (e: Error) => setError(refusedWith(e, 404) ? t("This comic is not available any more.") : e.message));
  }, [id, loaded]);
  if (!me.edit) return <p class="problem">{t("Only the admin can give you the right to edit details.")}</p>;
  if (error) return <p class="problem" role="alert">{error}</p>;
  // What is in use stays as it was, and so does what was typed
  const again = () => api<Details>(`comics/${encodeURIComponent(id)}/details`).then((d) => setDetails((old) => old && { ...old, found: d.found }), () => {});
  return details && <OneForm key={loaded} id={id} details={details} saved={loaded > 0} onDeleted={again} onSaved={() => { setDetails(null); setLoaded((n) => n + 1); }} {...shown} />;
}

function OneForm({ id, details, saved, tab, onTab, from, changed: report, onSaved, onDeleted }: { id: string; details: Details; /** Just now, so it is said. */ saved: boolean; onSaved: () => void; onDeleted: () => void } & Shown) {
  const before = details.values, options = useSuggestions();
  const [draft, setDraft] = useState(() => draftOf(before)), [back, setBack] = useState<Field[]>([]);
  const [cover, setCover] = useState<Cover>(details.own_cover ? "own" : details.cover_page), goOn = useGoOn();
  const [making, setMaking] = useState<Making>("");        // a cover that was not used yet
  const [sources, setSources] = useState<{ provider: string; id: string; values: Partial<Values>; cover: File | null }[]>([]);       // of what was applied
  const [matching, setMatching] = useState(false);     // details that were ticked and not applied yet
  const [now] = useState(() => `/api/comics/${id}/cover?width=200&v=now-${Date.now()}`);
  const [problem, setProblem] = useState<Problem>(null), [saving, setSaving] = useState(false);
  const set = <K extends Field>(field: K, value: Draft[K]) => {
    setDraft((d) => ({ ...d, [field]: value }));
    setBack((b) => b.filter((f) => f !== field));
    setProblem(null);
  };
  const useFound = (fields: Field[]) => {
    const found = draftOf({ ...before, ...details.found });
    setDraft((d) => ({ ...d, ...Object.fromEntries(fields.map((f) => [f, found[f]])) }));
    setBack((b) => [...new Set([...b, ...fields])]);
    setProblem(null);
  };
  const first = details.own_cover ? "own" : details.cover_page;
  const corrected = (Object.keys(details.found) as Field[]).filter((f) => !back.includes(f));
  const changed = Object.fromEntries(Object.entries(changes(before, valuesOf(draft))).filter(([f]) => !back.includes(f as Field)));
  const any = !!Object.keys(changed).length || !!back.length || cover !== first || making === "touched" || matching;
  report.current = any;
  const closing = useRef(false);

  const submit = async (e: Event) => {
    e.preventDefault();
    if (making) {
      onTab("cover");
      return setProblem({ text: t("Your new cover is not used yet. Choose “Use this cover” or “Not now” first") });
    }
    if (matching) {
      onTab("match");
      return setProblem({ text: t("What you ticked is not in the details yet. Choose “Apply” or “Back to the results” first") });
    }
    closing.current = (e as SubmitEvent).submitter?.dataset.close === "yes";
    setSaving(true);
    try {
      if (cover instanceof File) await api(`comics/${id}/cover`, { method: "PUT", file: cover });      // first, as it is the likeliest to be refused
      const page = cover !== first && !(cover instanceof File) && cover !== "own" && { cover_page: cover, version: details.version };
      // The last one of which something is still in the form
      const now = valuesOf(draft), source = sources.findLast((s) => (!!s.cover && s.cover === cover) || (Object.keys(s.values) as Field[]).some((f) => f in changed && JSON.stringify(now[f]) === JSON.stringify(s.values[f])));
      const matched = source && { matched: { provider: source.provider, id: source.id } };
      if (Object.keys(changed).length || back.length || page || matched) await api(`comics/${id}/details`, { method: "PUT", body: { ...changed, back, ...page, ...matched } });
      if (closing.current) goOn(from);
      else onSaved();
    } catch (x) {
      setProblem(problemOf(x));
      setSaving(false);
    }
  };
  const row = (field: Field, children: ComponentChildren) => {
    // Authors and their roles are found, and used again, together
    const both: Field[] = field === "authors" ? ["authors", "roles"] : [field];
    const found = details.found[field] ?? (field === "authors" && details.found.roles ? before.authors : undefined);
    return (
      <div class="detail" role="group" aria-label={NAMES[field]}>
        <h2>{NAMES[field]}</h2>
        {children}
        {both.some((f) => corrected.includes(f)) && (
          <p class="was">
            <small title={t("Scans keep your correction")}>{t("Corrected. Found: {{found}}", { found: (Array.isArray(found) ? found.join(", ") : field === "language" && found ? named(String(found)) : String(found ?? "")) || t("nothing") })}</small>
            <button type="button" class="button" aria-label={USE_FOUND[field]} onClick={() => useFound(both)}>{t("Use what was found")}</button>
          </p>
        )}
        {problem?.field === field && <Said problem={problem} />}
      </div>
    );
  };
  const text = (field: "title" | "series" | "publisher" | "year" | "series_index" | "isbn", more: Partial<TextProps> = {}) =>
    row(field, <Text label={NAMES[field]} value={draft[field]} onValue={(v) => set(field, v)} {...more} />);
  // A found number that was not touched must not stop the rest from being saved
  const limits = (field: "year" | "series_index", range: { min: number; max: number; step?: number }) => (draft[field] === String(before[field] ?? "") ? {} : range);
  const names = (field: ListField) => (field === "authors"
    ? <Chips field={field} names={draft.authors} options={options.authors} onNames={(n) => set("authors", n)} {...(details.kind === "book" ? {} : { roles: draft.roles, onRoles: (r) => set("roles", r) })} />
    : <Chips field={field} names={draft[field]} options={options[field]} onNames={(n) => set(field, n)} />);
  const [people] = useState(() => details.kind !== "book" || !!(before.characters.length || before.teams.length || before.arcs.length));        // few books have them
  return (
    <form class="profile editing" onSubmit={submit}>
      <div hidden={tab !== "details"}>
        {text("title", { needed: true })}
        {row("authors", names("authors"))}
        <div class="beside">
          {text("series", { options: options.series })}
          {text("series_index", { number: limits("series_index", NUMBER), disabled: !draft.series.trim() })}
        </div>
        <div class="beside">
          {text("publisher", { options: options.publisher })}
          {text("year", { number: limits("year", YEAR) })}
        </div>
        {row("genres", names("genres"))}
        {row("labels", <>{names("labels")}<p><small>{t("As in the file or Calibre. They never decide what a user sees.")} {MANGA}</small></p></>)}
        {people && row("characters", names("characters"))}
        {people && row("teams", names("teams"))}
        {people && row("arcs", names("arcs"))}
        <div class="beside">
          {row("language", (
            <select class="field" aria-label={t("Language")} value={draft.language} onChange={(e) => set("language", e.currentTarget.value)}>
              <option value="">{t("Not known")}</option>
              {languages([...options.language, draft.language]).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
          ))}
          {text("isbn")}
        </div>
        {details.epub ? <KindPicker id={id} kind={details.kind} changed={any} onChange={onSaved} /> : <MagazineSwitch id={id} magazine={details.magazine} changed={any} onChange={onSaved} />}
        {row("description", <textarea class="field" aria-label={t("Description")} rows={8} maxLength={20_000} value={draft.description} onInput={(e) => set("description", e.currentTarget.value)} />)}
      </div>
      <div hidden={tab !== "cover"}>
        <CoverPicker id={id} details={details} cover={cover} onCover={(next) => { setCover(next); setProblem(null); }}
          words={() => ({ title: draft.title, number: draft.series.trim() ? draft.series_index : "", author: valuesOf(draft).authors.join(", ") })}
          onMaking={(next) => { setMaking(next); if (!next) setProblem(null); }} />
      </div>
      <div hidden={tab !== "match"}>
        {details.matched && <p class="matched"><small>{t("Matched with {{name}} on {{date}}.", { name: details.matched.name, date: DAY.format(details.matched.at * 1000) })}</small></p>}
        <MatchTab id={id} book={details.kind === "book"} draft={draft} cover={now} onTicked={(on) => { setMatching(on); if (!on) setProblem(null); }} onApply={(next, ticked, picture, found) => {
          const taken = new Set<Field>([...ticked, ...(ticked.includes("authors") ? ["roles" as const] : []), ...(ticked.includes("series_index") && found.series ? ["series" as const] : [])]);
          setDraft(next);
          const values = valuesOf(next);
          setSources((all) => [...all, { provider: found.provider, id: found.id, values: Object.fromEntries([...taken].map((f) => [f, values[f]])), cover: picture }]);
          setBack((b) => b.filter((f) => !taken.has(f)));
          if (picture) setCover(picture);
          setProblem(null);
          onTab("details");
        }} />
      </div>
      {tab === "files" && <FilesTab id={id} panels={details.kind === "comic" && !details.magazine} onDeleted={onDeleted} />}
      {problem && !(problem.field && problem.field in NAMES) && <Said problem={problem} />}
      <Leaving changed={any} />
      <div class="actions saving">
        <button class="button main" disabled={saving}>{problem ? t("Try again") : t("Save")}</button>
        <button class="button" data-close="yes" disabled={saving}>{t("Save and close")}</button>
        {(!!corrected.length || cover !== null) && <button type="button" class="button" onClick={() => { useFound(corrected); setCover(null); }}>{t("Use all found details")}</button>}
        <span class="saved" role="status">{saved && !any && !saving && !problem ? t("Saved") : ""}</span>
        {tab !== "files" && <small class="untouched">{t("Your files aren't changed.")}</small>}
      </div>
    </form>
  );
}

/** An EPUB can be taken for the wrong kind. */
function KindPicker({ id, kind, changed, onChange }: { id: string; kind: Comic["kind"]; changed: boolean; onChange: () => void }) {
  const [asking, setAsking] = useState(false), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false), { me } = useMe();
  if (!me.admin) return null;
  const other = kind === "book" ? "comic" : "book";
  const change = async () => {
    setBusy(true);
    try {
      await api(`comics/${id}/kind`, { method: "PUT", body: { kind: other } });
      onChange();
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <div class="detail" role="group" aria-label={t("Kind")}>
      <h2>{t("Kind")}</h2>
      <p>{kind === "book" ? t("A book, which opens as text.") : t("A comic, whose panels are found.")}</p>
      {!asking ? <button type="button" class="button" disabled={changed} title={changed ? t("Save your changes first") : undefined} onClick={() => setAsking(true)}>{other === "book" ? t("This is a book") : t("This is a comic")}</button> : (
        <p class="asking">
          <span>{other === "book" ? t("It then opens as text.") : t("Its pictures are then its pages, and its panels are found.")}{" "}{t("Everyone’s place and bookmarks in it start anew.")}</span>
          <button type="button" class="button" disabled={busy} onClick={change}>{other === "book" ? t("Make it a book") : t("Make it a comic")}</button>
          <button type="button" class="button" onClick={() => setAsking(false)}>{t("Keep it")}</button>
        </p>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
    </div>
  );
}

/** Nothing is lost by changing it: the pages stay the same, and panels that were found are kept. */
function MagazineSwitch({ id, magazine, changed, onChange }: { id: string; magazine: boolean; changed: boolean; onChange: () => void }) {
  const [problem, setProblem] = useState(""), [busy, setBusy] = useState(false), { me } = useMe();
  if (!me.admin) return null;
  const change = async () => {
    setBusy(true);
    try {
      await api(`comics/${id}/kind`, { method: "PUT", body: { kind: magazine ? "comic" : "magazine" } });
      onChange();
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  return (
    <div class="detail" role="group" aria-label={t("Kind")}>
      <h2>{t("Kind")}</h2>
      <p>{magazine ? t("A magazine, which opens in page width.") : t("A comic, whose panels are found.")}</p>
      <button type="button" class="button" disabled={changed || busy} title={changed ? t("Save your changes first") : undefined} onClick={change}>{magazine ? t("This is a comic") : t("This is a magazine")}</button>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </div>
  );
}

/** The found one, a page, the picture uploaded before, or a new picture. */
type Cover = null | number | "own" | File;

/** Whether the maker is open, and something was changed in it. */
type Making = "" | "open" | "touched";
type Picking = { id: string; details: Details; cover: Cover; onCover: (cover: Cover) => void; /** For a new cover, as they stand in the form. */ words: () => Words; onMaking: (making: Making) => void };
function CoverPicker({ id, details, cover, onCover, words, onMaking }: Picking) {
  const [made, setMade] = useState(false), [making, setMaking] = useState(false), touched = useRef(false);
  const maker = useRef<HTMLButtonElement>(null);
  const make = (open: boolean) => {
    setMaking(open);
    onMaking(!open ? "" : touched.current ? "touched" : "open");
    if (!open) maker.current!.focus();        // what had it goes away
  };
  const [open, setOpen] = useState(false), input = useRef<HTMLInputElement>(null), [preview, setPreview] = useState("");
  const opened = useMemo(Date.now, [details]);      // the found cover can be another one now
  const [link, setLink] = useState(""), [fetching, setFetching] = useState(false), [refused, setRefused] = useState("");
  /** PanelGlide fetches it, so the browser only ever sees a picture it checked. */
  const fromLink = async () => {
    setFetching(true);
    setRefused("");
    try {
      const picture = await api<Blob>("pictures", { method: "POST", body: { url: link.trim() }, bytes: true });
      onCover(new File([picture], "picture.jpg", { type: "image/jpeg" }));
      setLink("");
    } catch (x) {
      setRefused((x as Error).message);
    } finally {
      setFetching(false);
    }
  };
  useEffect(() => {
    if (!(cover instanceof File)) return setPreview("");
    const address = URL.createObjectURL(cover);
    setPreview(address);
    return () => URL.revokeObjectURL(address);
  }, [cover]);
  const choice = (page: Cover, name: string, src: string) => (
    <label key={name} class={page === cover ? "page on" : "page"}>
      <input type="radio" name="cover" checked={page === cover} onChange={() => onCover(page)} />
      <img src={src} alt="" loading="lazy" />
      <span>{name}</span>
    </label>
  );
  const own = `/api/comics/${id}/cover?width=200&v=own-${opened}`, found = `/api/comics/${id}/cover?width=200&found=true&v=${details.version}-${opened}`;
  const page = (i: number) => `/api/comics/${id}/pages/${i}?width=400&v=${details.version}`;
  const shown = cover instanceof File ? preview : cover === "own" ? own : cover === null ? found : page(cover);
  const first = details.own_cover ? "own" : details.cover_page;
  return (
    <div class="detail covered" role="group" aria-label={t("Cover")}>
      <div class="now">{shown && <img key={shown} src={shown} alt={cover === first ? t("The cover now") : t("The new cover")} onError={(e) => { e.currentTarget.hidden = true; }} />}</div>
      <div>
      <h2>{t("Cover")}</h2>
      <p>{cover === null ? t("The one that was found.") : cover === "own" ? t("Your own picture.") : cover instanceof File ? cover.name === "picture.jpg" ? t("A picture from a link.") : cover.name === "made.jpg" ? t("A cover you made.") : t("Your picture {{name}}.", { name: cover.name }) : t("Page {{page}}.", { page: String(cover + 1) })}</p>
      <div class="actions">
        {details.pages > 0 && <button type="button" class="button" aria-expanded={open} onClick={() => setOpen(!open)}>{t("Choose a page")}</button>}
        <input ref={input} type="file" hidden accept="image/jpeg,image/png,image/webp" aria-label={t("Cover picture")} onChange={(e) => {
          const file = e.currentTarget.files?.[0];
          if (file) onCover(file);
          e.currentTarget.value = "";
        }} />
        <button type="button" class="button" onClick={() => input.current!.click()}>{t("Upload a picture")}</button>
        <button ref={maker} type="button" class="button" aria-expanded={making} onClick={() => { setMade(true); make(!making); }}>{t("Make a cover")}</button>
        {cover !== null && !open && <button type="button" class="button" onClick={() => onCover(null)}>{t("Use the found cover")}</button>}
      </div>
      <div class="adding">
        <input class="field" type="url" aria-label={t("Picture from a link")} placeholder={t("Picture from a link")} value={link} maxLength={2000}
          onInput={(e) => { setLink(e.currentTarget.value); setRefused(""); }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (link.trim()) void fromLink(); } }} />
        <button type="button" class="button" disabled={!link.trim() || fetching} onClick={fromLink}>{fetching ? t("Fetching…") : t("Use the link")}</button>
      </div>
      {refused && <p class="problem" role="alert">{refused}</p>}
      </div>
      {made && <MakeCover id={id} start={typeof cover === "number" ? cover : 0} words={words()} open={making} onTouched={() => { touched.current = true; onMaking("touched"); }}
        onUse={(file) => { touched.current = false; make(false); onCover(file); }} onClose={() => make(false)} />}
      {open && (
        <div class="pages">
          {details.own_cover && choice("own", t("Your picture"), own)}
          {choice(null, t("Found"), found)}
          {Array.from({ length: details.pages }, (_, i) => choice(i, t("Page {{page}}", { page: String(i + 1) }), page(i)))}
        </div>
      )}
    </div>
  );
}

