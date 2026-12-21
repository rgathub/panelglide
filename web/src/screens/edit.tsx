/** Correcting the details of one comic, or of several at once. */
import type { ComponentChildren } from "preact";
import { useEffect, useId, useMemo, useRef, useState } from "preact/hooks";
import { api, Refused, useLoad } from "../api";
import { Choose, Notice } from "../cards";
import { changes, chosenComics, type Draft, draftOf, type How, NOTHING, plan, type Several, valuesOf } from "../edit";
import { Chips } from "../chips";
import { compare } from "../library";
import { useMe } from "../me";
import { goTo, leaveGuarded, to, useGuard, useScroll } from "../route";
import type { Comic, Details, Field } from "../types";

const unique = (values: string[]) => [...new Set(values.filter(Boolean))].sort(compare);

/** Names used so far, in everything this user can see. */
function useSuggestions() {
  const { data = [] } = useLoad<Comic[]>("comics");
  return useMemo(() => ({
    authors: unique(data.flatMap((c) => c.authors)), genres: unique(data.flatMap((c) => c.genres)),
    series: unique(data.map((c) => c.series)), publisher: unique(data.map((c) => c.publisher)),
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
export function Leaving({ changed, label = "Leave without saving?", text = "Your changes are not saved.", stay = "Keep editing", go = "Leave without saving" }:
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
function useGoOn() {
  const here = useRef(true);
  useEffect(() => () => { here.current = false; }, []);
  return (address: string) => { if (here.current) goTo(address); };
}

type Problem = { text: string; field?: string } | null;
const problemOf = (e: unknown): Problem => ({ text: (e as Error).message, field: e instanceof Refused ? e.field : undefined });
const Said = ({ problem }: { problem: Problem }) => (problem ? <p class="problem" role="alert">{problem.text}</p> : null);

const NAMES: Record<Field, string> = {
  title: "Title", authors: "Authors", series: "Series", series_index: "Number in the series", publisher: "Publisher", year: "Year", genres: "Genres", description: "Description", roles: "Roles",
};
const YEAR = { min: 1000, max: 9999, step: 1 }, NUMBER = { min: 0, max: 100_000 };
const MANGA = "Adding Manga does not turn the reading direction. That has its own button on the comic’s page.";

export type Tab = "details" | "cover" | "match";
/** `changed` is set as the form is drawn, so a key pressed right after typing already knows. */
export type Shown = { tab: Tab; from: string; changed: { current: boolean }; onTitle: (title: string) => void };

/** The details of one comic, in the edit window. */
export function EditComic({ id, ...shown }: { id: string } & Shown) {
  const [details, setDetails] = useState<Details | null>(null), [error, setError] = useState(""), [loaded, setLoaded] = useState(0);
  const { me } = useMe();
  useEffect(() => {
    // Not from the last visit: the form must start from what is saved now
    if (me.edit) api<Details>(`comics/${encodeURIComponent(id)}/details`).then((d) => { setDetails(d); shown.onTitle(d.values.title); }, (e: Error) => setError(e.message));
  }, [id, loaded]);
  if (!me.edit) return <p class="problem">Only the admin can give you the right to edit details.</p>;
  if (error) return <p class="problem" role="alert">{/^No such|not available|missing/i.test(error) ? "This comic is not available any more." : error}</p>;
  return details && <OneForm key={loaded} id={id} details={details} onSaved={() => { setDetails(null); setLoaded((n) => n + 1); }} {...shown} />;
}

function OneForm({ id, details, tab, from, changed: report, onSaved }: { id: string; details: Details; onSaved: () => void } & Shown) {
  const before = details.values, options = useSuggestions();
  const [draft, setDraft] = useState(() => draftOf(before)), [back, setBack] = useState<Field[]>([]);
  const [cover, setCover] = useState<Cover>(details.own_cover ? "own" : details.cover_page), goOn = useGoOn();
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
  const any = !!Object.keys(changed).length || !!back.length || cover !== first;
  report.current = any;
  const closing = useRef(false);

  const submit = async (e: Event) => {
    e.preventDefault();
    closing.current = (e as SubmitEvent).submitter?.dataset.close === "yes";
    setSaving(true);
    try {
      if (cover instanceof File) await api(`comics/${id}/cover`, { method: "PUT", file: cover });      // first, as it is the likeliest to be refused
      const page = cover !== first && !(cover instanceof File) && cover !== "own" && { cover_page: cover, version: details.version };
      if (Object.keys(changed).length || back.length || page) await api(`comics/${id}/details`, { method: "PUT", body: { ...changed, back, ...page } });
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
            <small>Corrected. Found: {(Array.isArray(found) ? found.join(", ") : String(found ?? "")) || "nothing"}</small>
            <button type="button" class="button" aria-label={`Use the found ${NAMES[field].toLowerCase()}`} onClick={() => useFound(both)}>Use what was found</button>
          </p>
        )}
        {problem?.field === field && <Said problem={problem} />}
      </div>
    );
  };
  const text = (field: "title" | "series" | "publisher" | "year" | "series_index", more: Partial<TextProps> = {}) =>
    row(field, <Text label={NAMES[field]} value={draft[field]} onValue={(v) => set(field, v)} {...more} />);
  // A found number that was not touched must not stop the rest from being saved
  const limits = (field: "year" | "series_index", range: { min: number; max: number; step?: number }) => (draft[field] === String(before[field] ?? "") ? {} : range);
  const names = (field: "authors" | "genres", one: string) => (field === "authors"
    ? <Chips field={field} one={one} names={draft.authors} options={options.authors} onNames={(n) => set("authors", n)} roles={draft.roles} onRoles={(r) => set("roles", r)} />
    : <Chips field={field} one={one} names={draft.genres} options={options.genres} onNames={(n) => set("genres", n)} />);
  return (
    <form class="profile editing" onSubmit={submit}>
      <div hidden={tab !== "details"}>
        <p>Corrections are kept apart from your files, and a scan does not undo them.</p>
        {text("title", { needed: true })}
        {row("authors", names("authors", "an author"))}
        {text("series", { options: options.series })}
        {text("series_index", { number: limits("series_index", NUMBER), disabled: !draft.series.trim() })}
        {text("publisher", { options: options.publisher })}
        {text("year", { number: limits("year", YEAR) })}
        {row("genres", <>{names("genres", "a genre")}<p><small>{MANGA}</small></p></>)}
        {row("description", <textarea class="field" aria-label="Description" rows={8} maxLength={20_000} value={draft.description} onInput={(e) => set("description", e.currentTarget.value)} />)}
      </div>
      <div hidden={tab !== "cover"}>
        <CoverPicker id={id} details={details} cover={cover} onCover={(next) => { setCover(next); setProblem(null); }} />
      </div>
      {problem && !(problem.field && problem.field in NAMES) && <Said problem={problem} />}
      <Leaving changed={any} />
      <div class="actions saving">
        <button class="button main" disabled={saving}>{problem ? "Try again" : "Save"}</button>
        <button class="button" data-close="yes" disabled={saving}>Save and close</button>
        {(!!corrected.length || cover !== null) && <button type="button" class="button" onClick={() => { useFound(corrected); setCover(null); }}>Use all found details</button>}
      </div>
    </form>
  );
}

/** The found one, a page, the picture uploaded before, or a new picture. */
type Cover = null | number | "own" | File;

function CoverPicker({ id, details, cover, onCover }: { id: string; details: Details; cover: Cover; onCover: (cover: Cover) => void }) {
  const [open, setOpen] = useState(false), input = useRef<HTMLInputElement>(null), [preview, setPreview] = useState(""), [opened] = useState(Date.now);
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
  return (
    <div class="detail" role="group" aria-label="Cover">
      <h2>Cover</h2>
      <p>{cover === null ? "The one that was found." : cover === "own" ? "Your own picture." : cover instanceof File ? cover.name === "picture.jpg" ? "A picture from a link." : `Your picture ${cover.name}.` : `Page ${cover + 1}.`}</p>
      {preview && <img class="preview" src={preview} alt="The new cover" />}
      <div class="actions">
        {details.pages > 0 && <button type="button" class="button" aria-expanded={open} onClick={() => setOpen(!open)}>Choose a page</button>}
        <input ref={input} type="file" hidden accept="image/jpeg,image/png,image/webp" aria-label="Cover picture" onChange={(e) => {
          const file = e.currentTarget.files?.[0];
          if (file) onCover(file);
          e.currentTarget.value = "";
        }} />
        <button type="button" class="button" onClick={() => input.current!.click()}>Upload a picture</button>
        {cover !== null && !open && <button type="button" class="button" onClick={() => onCover(null)}>Use the found cover</button>}
      </div>
      <div class="adding">
        <input class="field" type="url" aria-label="Picture from a link" placeholder="Picture from a link" value={link} maxLength={2000}
          onInput={(e) => { setLink(e.currentTarget.value); setRefused(""); }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (link.trim()) void fromLink(); } }} />
        <button type="button" class="button" disabled={!link.trim() || fetching} onClick={fromLink}>{fetching ? "Fetching…" : "Use the link"}</button>
      </div>
      {refused && <p class="problem" role="alert">{refused}</p>}
      {open && (
        <div class="pages">
          {details.own_cover && choice("own", "Your picture", `/api/comics/${id}/cover?width=200&v=own-${opened}`)}
          {choice(null, "Found", `/api/comics/${id}/cover?width=200&found=true&v=${details.version}-${opened}`)}
          {Array.from({ length: details.pages }, (_, i) => choice(i, `Page ${i + 1}`, `/api/comics/${id}/pages/${i}?width=400&v=${details.version}`))}
        </div>
      )}
    </div>
  );
}

const HOWS: Record<How, string> = { "": "Leave as they are", add: "Add", remove: "Remove", replace: "Replace all" };

export function EditSeveral() {
  const { me } = useMe(), { data, error } = useLoad<Comic[]>("comics");
  const [chosen] = useState(chosenComics);
  if (!me.edit || !chosen?.ids.length) return <Notice title="No comics are chosen"><p>Choose them with Select in the library, or open a series.</p><a class="button" href="#/library">Library</a></Notice>;
  if (!data) return error ? <Notice title="The comics did not load"><p>{error}</p></Notice> : null;
  const known = new Map(data.map((c) => [c.id, c]));
  return <SeveralForm comics={chosen.ids.flatMap((id) => known.get(id) ?? [])} from={chosen.from} />;
}

function SeveralForm({ comics, from }: { comics: Comic[]; from: string }) {
  const [draft, setDraft] = useState(NOTHING), options = useSuggestions(), goOn = useGoOn();
  const [problem, setProblem] = useState<Problem>(null), [saving, setSaving] = useState(false);
  useScroll(true);
  const set = (next: Partial<Several>) => { setDraft((d) => ({ ...d, ...next })); setProblem(null); };
  const { body, says } = plan(comics, draft);
  const count = `${comics.length} ${comics.length === 1 ? "comic" : "comics"}`;
  if (!comics.length) return <Notice title="These comics are not available any more"><a class="button" href="#/library">Library</a></Notice>;

  const submit = async (e: Event) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api("details", { method: "PUT", body: { comics: comics.map((c) => c.id), ...body } });
      let next = from;
      if (from.startsWith("#/series/")) {     // which can have another name now
        const key = (await api<Comic[]>("comics").catch(() => [])).find((c) => c.id === comics[0]!.id)?.series_key;
        next = key ? to("series", key) : "#/library";
      }
      goOn(next);
    } catch (x) {
      setProblem(problemOf(x));
      setSaving(false);
    }
  };
  const single = (field: "series" | "publisher" | "year" | "number", name: string, change: string, more: Partial<TextProps>, hint = "") => (
    <div class="detail" role="group" aria-label={name}>
      <h2>{name}</h2>
      <label class="switch"><input type="checkbox" checked={draft[field] !== null} onChange={(e) => set({ [field]: e.currentTarget.checked ? (field === "number" ? "1" : "") : null })} />{change}</label>
      {draft[field] !== null && <Text label={name} value={draft[field]!} onValue={(v) => set({ [field]: v })} {...more} />}
      {draft[field] !== null && hint && <p><small>{hint}</small></p>}
      {problem?.field === (field === "number" ? "number_from" : field) && <Said problem={problem} />}
    </div>
  );
  const list = (field: "authors" | "genres", one: string) => {
    const names = draft[field], here = unique(comics.flatMap((c) => c[field]));
    return (
      <div class="detail" role="group" aria-label={NAMES[field]}>
        <h2>{NAMES[field]}</h2>
        <p><small>Now: {here.slice(0, 12).join(", ") || "none"}{here.length > 12 && `, and ${here.length - 12} more`}</small></p>
        <Choose label={`Change ${field}`} value={names.how} choices={HOWS} onChange={(how) => set({ [field]: { ...names, how } })} />
        {names.how && <Chips field={field} one={one} names={names} options={names.how === "remove" ? here : options[field]} onNames={(n) => set({ [field]: { ...n, how: names.how } })} />}
        {names.how && names.how !== "remove" && field === "genres" && <p><small>{MANGA}</small></p>}
      </div>
    );
  };
  const problems = ["series", "publisher", "year", "number_from"];
  return (
    <div class="settings editing">
      <a class="back" href={from}>Back</a>
      <h1>Edit details of {count}</h1>
      <p>Only what you switch on is changed. The rest stays as it is on each comic.</p>
      <form class="profile" onSubmit={submit}>
        {single("series", "Series", "Set the series", { options: options.series }, "Leave the box empty to take them out of their series.")}
        {single("number", "Number in the series", "Number them in this order", { number: NUMBER, needed: true }, "The number of the first one. The order is the one of the list below. Only comics in a series get a number.")}
        {list("authors", "an author")}
        {list("genres", "a genre")}
        {single("publisher", "Publisher", "Set the publisher", { options: options.publisher }, "Leave the box empty to remove it.")}
        {single("year", "Year", "Set the year", { number: YEAR }, "Leave the box empty to remove it.")}
        <details class="detail" open={comics.length <= 12}>
          <summary>The {count}, in order</summary>
          <ol>{comics.map((c) => <li key={c.id}>{c.title}</li>)}</ol>
        </details>
        <div class="detail" role="status">
          {says.length ? <ul class="says">{says.map((s) => <li key={s}>{s}</li>)}</ul> : <p>Nothing changes yet.</p>}
        </div>
        {problem && !problems.includes(problem.field ?? "") && <Said problem={problem} />}
        <Leaving changed={!!says.length} />
        <div class="actions saving">
          <button class="button main" disabled={saving || !says.length}>{problem ? "Try again" : `Save ${count}`}</button>
          <a class="button" href={from} onClick={(e) => { if (!says.length) { e.preventDefault(); goTo(from); } }}>Cancel</a>
        </div>
      </form>
    </div>
  );
}
