/** What an author's page says about them, and the window to change that or look it up. */
import { t } from "../i18n";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { keepFocus } from "../focus";
import { heard } from "../heard";
import { useMe } from "../me";
import { dropGuard, useGuard } from "../route";
import { Say } from "../say";
import type { AuthorFound, AuthorInfo } from "../types";
import { usePicture } from "./match";

const of = (name: string) => `name=${encodeURIComponent(name)}`;
export const photoOf = (name: string, version: string) => `/api/author/photo?${of(name)}&v=${version}`;

export function About({ name, count }: { name: string; count: string }) {
  const { me } = useMe(), { data, reload } = useLoad<AuthorInfo>(`author?${of(name)}`);
  const [editing, setEditing] = useState(false), button = useRef<HTMLButtonElement>(null);
  const close = () => {
    setEditing(false);
    button.current?.focus();
  };
  const { credit } = data ?? {};
  return (
    <header class={data?.photo || data?.text ? "who whole" : "who"}>
      {!!data?.photo && <img src={photoOf(name, data.photo)} alt={name} />}
      <div>
        <div class="bar">
          <h1>{name}, {count}</h1>
          {me.edit && data && <button type="button" class="button" ref={button} aria-label={t("Edit author")} onClick={() => setEditing(true)}>{t("Edit")}</button>}
        </div>
        {!!data?.years && <p class="years">{data.years}</p>}
        {!!data?.text && <p class="words">{data.text}</p>}
        {(!!data?.source && !!data.text || credit) && (
          <p class="credits">
            {!!data?.source && !!data.text && <Source data={data} />}
            {credit && <Credit credit={credit} />}
          </p>
        )}
      </div>
      {editing && data && <AuthorWindow name={name} now={data} onClose={close} onSaved={async () => { await reload(); close(); }} />}
    </header>
  );
}

const out = (href: string) => (inside: string) => <a href={href} target="_blank" rel="noreferrer">{inside}</a>;

/** Where the text is from. */
function Source({ data }: { data: AuthorInfo }) {
  const a = out(data.link), l = out("https://creativecommons.org/licenses/by-sa/4.0/"), values = { source: data.source };
  return (
    <span>
      {data.source === "Wikipedia"
        ? (data.edited ? <Say text="From <a>{{source}}</a>, <l>CC BY-SA</l>, changed" values={values} a={a} l={l} /> : <Say text="From <a>{{source}}</a>, <l>CC BY-SA</l>" values={values} a={a} l={l} />)
        : (data.edited ? <Say text="From <a>{{source}}</a>, changed" values={values} a={a} /> : <Say text="From <a>{{source}}</a>" values={values} a={a} />)}
    </span>
  );
}

/** Who the photo is by, and under which license. */
function Credit({ credit }: { credit: NonNullable<AuthorInfo["credit"]> }) {
  const a = out(credit.link), l = credit.license_link ? out(credit.license_link) : undefined, values = { name: credit.by ?? "", license: credit.license };
  return (
    <span>
      {credit.by
        ? (l ? <Say text="<a>Photo by {{name}}</a>, <l>{{license}}</l>" values={values} a={a} l={l} /> : <Say text="<a>Photo by {{name}}</a>, {{license}}" values={values} a={a} />)
        : (l ? <Say text="<a>Photo</a>, <l>{{license}}</l>" values={values} a={a} l={l} /> : <Say text="<a>Photo</a>, {{license}}" values={values} a={a} />)}
    </span>
  );
}

type Photo = "keep" | "none" | "found" | File;

function AuthorWindow({ name, now, onClose, onSaved }: { name: string; now: AuthorInfo; onClose: () => void; onSaved: () => Promise<void> }) {
  const { me } = useMe();
  const [text, setText] = useState(now.text), [years, setYears] = useState(now.years), [photo, setPhoto] = useState<Photo>("keep");
  const [found, setFound] = useState<AuthorFound | null>(null);
  /** The text is a person's, so choosing someone leaves it. */
  const [mine, setMine] = useState(!!now.text && (!now.source || now.edited));
  /** Who the text was taken from in this window, also when it was changed since. */
  const [from, setFrom] = useState<AuthorFound | null>(null);
  const take = (who: AuthorFound) => { setText(who.text); setMine(false); setFrom(who.text ? who : null); };
  const [asked, setAsked] = useState(name), [results, setResults] = useState<AuthorFound[] | null>(null), [looking, setLooking] = useState(false);
  const [link, setLink] = useState(""), [fetching, setFetching] = useState(false);
  const [busy, setBusy] = useState(false), [problem, setProblem] = useState(""), [leaving, setLeaving] = useState(false);
  const box = useRef<HTMLElement>(null), file = useRef<HTMLInputElement>(null), keep = useRef<HTMLButtonElement>(null), before = useRef<Element | null>(null);
  const changed = text !== now.text || years !== now.years || photo !== "keep" || !!found;
  const picture = usePicture(photo === "found" ? found!.photo!.url : null), [own, setOwn] = useState("");
  const ask = () => { before.current = document.activeElement; setLeaving(true); };
  useGuard(changed && !busy, ask);
  useEffect(() => {
    if (!(photo instanceof File)) return setOwn("");
    const address = URL.createObjectURL(photo);
    setOwn(address);
    return () => URL.revokeObjectURL(address);
  }, [photo]);
  useLayoutEffect(() => {
    document.body.classList.add("windowed");
    box.current?.querySelector<HTMLElement>("textarea")?.focus({ preventScroll: true });
    return () => document.body.classList.remove("windowed");
  }, []);
  useEffect(() => { if (leaving) keep.current?.focus(); }, [leaving]);
  const close = () => (changed ? ask() : onClose());
  const stay = () => { setLeaving(false); (before.current as HTMLElement | null)?.focus?.(); };

  const attempt = async (set: (on: boolean) => void, act: () => Promise<void>) => {
    set(true);
    setProblem("");
    try {
      await act();
    } catch (e) {
      setProblem((e as Error).message);
    }
    set(false);
  };
  const lookUp = () => attempt(setLooking, async () => { setResults(null); setResults(await api<AuthorFound[]>(`author/search?${of(name)}&q=${encodeURIComponent(asked.trim())}`)); });
  const use = (who: AuthorFound) => {
    setFound(who);
    if (!mine || !text.trim()) take(who);
    if (who.years) setYears(who.years);
    if (who.photo) setPhoto("found");
    else if (photo === "found") setPhoto("keep");
    box.current?.querySelector<HTMLElement>("textarea")?.focus();
  };
  const fromLink = () => attempt(setFetching, async () => {
    const got = await api<Blob>("pictures", { method: "POST", body: { url: link.trim() }, bytes: true });
    setPhoto(new File([got], "photo.jpg", { type: "image/jpeg" }));
    setLink("");
  });
  const save = () => attempt(setBusy, async () => {
    // The words first: if the person chosen cannot be had any more, nothing is saved
    const [words, who] = [from, found].map((f) => f && { provider: f.provider, id: f.id });
    await api(`author?${of(name)}`, { method: "PUT", body: { text, years, words, found: who, photo: photo instanceof File ? "keep" : photo } });
    if (photo instanceof File) await api(`author/photo?${of(name)}`, { method: "PUT", file: photo });
    dropGuard();
    await onSaved();
  });

  const shown = photo === "keep" ? now.photo && photoOf(name, now.photo) : photo === "found" ? picture.src : photo === "none" ? "" : own;
  return (
    <div class="shade">
      <section ref={box} class="edit-window author-window" role="dialog" aria-modal="true" aria-labelledby="author-heading"
        onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); if (leaving) stay(); else close(); } else keepFocus(e, box.current!); }}>
        <header>
          <div><h1 id="author-heading">{t("Edit author")}</h1><p class="which">{name}</p></div>
          <button type="button" class="button step" aria-label={t("Close the window")} onClick={close}>×</button>
        </header>
        <div class="pane">
          {now.lookup ? (
            <div class="matching">
              <div class="adding" role="search">
                <input class="field" aria-label={t("Name to look up")} value={asked} maxLength={200} onInput={(e) => setAsked(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === "Enter") void lookUp(); }} />
                <button type="button" class="button" disabled={looking || !asked.trim()} onClick={lookUp}>{looking ? t("Looking…") : t("Look up")}</button>
              </div>
              {results && !results.length && <p role="status">{t("Nobody with this name was found in Wikipedia or Open Library.")}</p>}
              {!!results?.length && <ul class="results people">{results.map((r) => <Person key={r.provider + r.id} who={r} chosen={r === found} onUse={() => use(r)} />)}</ul>}
            </div>
          ) : <p>{t("Looking up authors is off.")} {me.admin ? <a href="#/settings/match">{t("Turn it on in Settings")}</a> : t("The admin can turn it on in Settings.")}</p>}
          <div class="writing">
            <div class="photo">
              {shown ? <img src={shown} alt={t("The photo")} /> : <span class="no-cover">{t("No photo")}</span>}
              <input ref={file} type="file" hidden accept="image/jpeg,image/png,image/webp" aria-label={t("Photo of the author")} onChange={(e) => {
                const one = e.currentTarget.files?.[0];
                if (one) setPhoto(one);
                e.currentTarget.value = "";
              }} />
              <button type="button" class="button" onClick={() => file.current!.click()}>{t("Upload a photo")}</button>
              {photo !== "none" && (photo !== "keep" || !!now.photo) && <button type="button" class="button" onClick={() => setPhoto(now.photo ? "none" : "keep")}>{t("Remove the photo")}</button>}
            </div>
            <div class="words">
              <label>{t("About the author")}<textarea class="field" rows={9} maxLength={5000} value={text} onInput={(e) => { setText(e.currentTarget.value); setMine(true); if (!e.currentTarget.value.trim()) setFrom(null); }} />
              </label>
              {found && mine && !!text.trim() && text !== found.text && !!found.text && (
                <p class="asking" role="status"><span>{t("Your words stay.")}</span><button type="button" class="button" onClick={() => take(found)}>{t("Take the found text")}</button></p>
              )}
              <label>{t("Years")}<input class="field" value={years} maxLength={40} placeholder="1948–2015" onInput={(e) => setYears(e.currentTarget.value)} /></label>
              <div class="adding">
                <input class="field" type="url" aria-label={t("Photo from a link")} placeholder={t("Photo from a link")} value={link} maxLength={2000} onInput={(e) => setLink(e.currentTarget.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && link.trim()) void fromLink(); }} />
                <button type="button" class="button" disabled={!link.trim() || fetching} onClick={fromLink}>{fetching ? t("Fetching…") : t("Use the link")}</button>
              </div>
            </div>
          </div>
        </div>
        <footer>
          {problem && <p class="problem" role="alert">{problem}</p>}
          <button type="button" class="button" onClick={close}>{t("Cancel")}</button>
          <button type="button" class="button main" disabled={busy || !changed} onClick={save}>{busy ? t("Saving…") : t("Save")}</button>
        </footer>
        {leaving && (
          <div class="asking leaving" role="alertdialog" aria-label={t("Leave without saving?")}>
            <span>{t("Your changes are not saved.")}</span>
            <button type="button" class="button" ref={keep} onClick={stay}>{t("Keep editing")}</button>
            <button type="button" class="button" onClick={() => { dropGuard(); onClose(); }}>{t("Leave without saving")}</button>
          </div>
        )}
      </section>
    </div>
  );
}

function Person({ who, chosen, onUse }: { who: AuthorFound; chosen: boolean; onUse: () => void }) {
  const { src } = usePicture(who.photo?.url ?? null);
  return (
    <li>
      <button type="button" aria-label={t("Use {{name}}", { name: who.name })} aria-pressed={chosen} onClick={onUse}>
        {src ? <img src={src} alt="" /> : <span class="no-cover" aria-hidden="true" />}
        <span>
          <strong>{who.name}</strong>
          <small>{[who.description, who.years].filter(Boolean).join(", ")}</small>
          {who.names && <small class="sign">{who.provider === "wikipedia" ? t("Their article names {{names}}", { names: who.names }) : t("Their list of works names {{names}}", { names: who.names })}</small>}
        </span>
      </button>
      <a href={who.link} target="_blank" rel="noreferrer" aria-label={who.provider === "wikipedia" ? t("{{name}} in Wikipedia", { name: who.name }) : t("{{name}} in Open Library", { name: who.name })}>{who.provider === "wikipedia" ? t("Wikipedia") : t("Open Library")}</a>
    </li>
  );
}

type Status = { on: boolean; running: boolean; of: number; looked: number; found: number; none: number; own: number; unsure: number; check: string[]; problem: string };

/** In Settings, Match: whether authors are looked up, and all of them at once. */
export function LookUpAuthors() {
  const { data: s, reload } = useLoad<Status>("authors/lookup"), [problem, setProblem] = useState("");
  useEffect(() => {
    if (!s?.running) return;
    const timer = setInterval(() => { if (!document.hidden) void reload(); }, 3000);
    return () => clearInterval(timer);
  }, [s?.running]);
  const act = async (method: "PUT" | "POST" | "DELETE", body?: unknown) => {
    try {
      await api("authors/lookup", { method, body });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  if (!s) return null;
  const left = s.of - s.looked;
  return (
    <section aria-labelledby="authors-heading" class="lookup">
      <h2 id="authors-heading">{t("Authors")}</h2>
      <p>{t("Photos and a short text for the pages of authors, from Wikipedia and Open Library. Only the author’s name is sent to them, never your titles.")}</p>
      <label class="switch"><input type="checkbox" role="switch" checked={s.on} onChange={(e) => act("PUT", { on: e.currentTarget.checked })} />{t("Look up authors")}</label>
      {s.on && (
        <>
          <p>{s.running ? <button type="button" class="button" onClick={() => act("DELETE")}>{t("Stop")}</button>
            : <button type="button" class="button" disabled={!s.of} onClick={() => act("POST")}>{!left && s.of ? t("Look up those not found again") : s.looked ? t("Look up the others") : t("Look up all authors")}</button>}</p>
          <p role="status">{!s.looked ? t("{{looked}} of {{of}} looked up.", { looked: s.looked, of: s.of })
            : s.own ? t("{{looked}} of {{of}} looked up: {{found}} found, {{unsure}} to check, {{none}} not found, {{own}} saved by hand.", { looked: s.looked, of: s.of, found: s.found, unsure: s.unsure, none: s.none, own: s.own })
              : t("{{looked}} of {{of}} looked up: {{found}} found, {{unsure}} to check, {{none}} not found.", { looked: s.looked, of: s.of, found: s.found, unsure: s.unsure, none: s.none })}</p>
          {!s.looked && <p><small>{t("This covers the authors of all libraries. It goes slowly, as Wikipedia allows about ten requests a minute: thousands of authors take a day or more. You can stop it and go on later.")}</small></p>}
          {s.running && s.problem && <p><small>{t("{{problem}}. Waiting before the next try.", { problem: heard(s.problem) })}</small></p>}
          {!!s.check.length && (
            <details open={!s.running}>
              <summary>{t("{{count}} to check", { count: s.unsure })}</summary>
              <p><small>{t("Several people have the name, or the article names none of your titles. Open one and choose Edit, Look up.")}</small></p>
              <ul class="names">{s.check.map((name) => <li key={name}><a href={`#/authors/${encodeURIComponent(name)}`}>{name}</a></li>)}</ul>
            </details>
          )}
        </>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
    </section>
  );
}
