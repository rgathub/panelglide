/** The Match tab: search a provider, pick a result, tick what to take. Nothing is saved until Save. */
import { t, locale } from "../i18n";
import { useEffect, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { type Draft, isList } from "../edit";
import { named } from "../languages";
import { limited } from "../limited";
import { apply, differing, emptyTitle, providersFor, searchFor } from "../match";
import { useMe } from "../me";
import type { Field, Provider, Result } from "../types";

const NAMES: Partial<Record<Field, string>> = {
  title: t("Title"), authors: t("Authors"), series: t("Series", { count: 1 }), series_index: t("Number"), publisher: t("Publisher"), year: t("Year"), genres: t("Genres"), description: t("Description"),
  characters: t("Characters"), teams: t("Teams"), arcs: t("Story arcs"), language: t("Language"), isbn: t("ISBN"),
};
const shown = (v: unknown) => (Array.isArray(v) ? v.join(", ") : v === null || v === undefined ? "" : String(v));

const saying = (f: Field, v: unknown) => (f === "language" && v ? named(String(v)) : shown(v));

const fewAtOnce = limited(3);

/** A picture from the internet, through PanelGlide, so the browser only shows what it checked. */
export function usePicture(url: string | null) {
  const [file, setFile] = useState<File | null>(null), [src, setSrc] = useState("");
  useEffect(() => {
    setFile(null);
    if (!url) return;
    const gone = new AbortController();
    fewAtOnce(() => api<Blob>("pictures", { method: "POST", body: { url }, bytes: true, signal: gone.signal }), gone.signal)
      .then((b) => { if (!gone.signal.aborted) setFile(new File([b], "picture.jpg", { type: "image/jpeg" })); }, () => {});
    return () => gone.abort();
  }, [url]);
  useEffect(() => {
    if (!file) return setSrc("");
    const address = URL.createObjectURL(file);
    setSrc(address);
    return () => URL.revokeObjectURL(address);
  }, [file]);
  return { file, src };
}

function Cover({ url, alt }: { url: string | null; alt: string }) {
  const { src } = usePicture(url);
  return src ? <img src={src} alt={alt} /> : <span class="no-cover" aria-hidden="true" />;
}

type Props = { id: string; book: boolean; draft: Draft; /** The address of the one it has. */ cover: string; /** Something is ticked that is not applied. */ onTicked: (ticked: boolean) => void; onApply: (draft: Draft, ticked: Field[], cover: File | null, from: Result) => void };

export function MatchTab({ id, book, draft, cover, onTicked, onApply }: Props) {
  const { me } = useMe(), { data } = useLoad<Provider[]>("match/providers"), providers = data && providersFor(book, data);
  const usable = (providers ?? []).filter((p) => p.ready && p.on);
  const [provider, setProvider] = useState(""), [typed, setTyped] = useState<string | null>(null);
  const start = searchFor(draft.title, draft.series), query = typed ?? start;
  const [results, setResults] = useState<Result[] | null>(null), [picked, setPicked] = useState<Result | null>(null);
  const [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  const chosen = provider || usable[0]?.id || "";
  if (!providers) return null;
  if (!usable.length) {
    const waiting = providers.filter((p) => p.on && !p.ready);
    if (waiting.length) {
      return (
        <div class="detail matching">
          {waiting.map((p) => <p key={p.id}>{t("{{name}} needs {{settings}} in the container’s settings.", { name: p.name, settings: new Intl.ListFormat(locale()).format(p.needs) })}</p>)}
        </div>
      );
    }
    return (
      <div class="detail matching">
        <p>{book ? t("Books are looked up in Google Books, which is not turned on.") : t("No provider is turned on, so there is nothing to search.")}</p>
        {me.admin ? <p><a class="button" href="#/settings/match">{book ? t("Turn it on in Settings") : t("Turn one on in Settings")}</a></p>
          : <p>{book ? t("The admin can turn it on in Settings.") : t("The admin can turn one on in Settings.")}</p>}
      </div>
    );
  }
  const search = async (e: Event) => {
    e.preventDefault();
    setBusy(true);
    setProblem("");
    setPicked(null);
    try {
      const own = query.trim() === start;     // something else that was typed is not about the form's series and number
      const q = new URLSearchParams({ provider: chosen, q: query.trim(), series: own ? draft.series.trim() : "", number: own ? draft.series_index.trim() : "", ...(own && draft.isbn.trim() && { isbn: draft.isbn.trim() }) });
      setResults(await api<Result[]>(`comics/${encodeURIComponent(id)}/match?${q}`));
    } catch (x) {
      setProblem((x as Error).message);
      setResults(null);
    } finally {
      setBusy(false);
    }
  };
  const pick = async (r: Result) => {
    setProblem("");
    if (r.full) return setPicked(r);
    setBusy(true);
    try {
      setPicked(await api<Result>(`comics/${encodeURIComponent(id)}/match/${r.provider}/${encodeURIComponent(r.id)}`));
    } catch (x) {
      setProblem((x as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div class="detail matching">
      {/* Not a form of its own: it is inside the details form */}
      <div class="adding" role="search">
        {usable.length > 1 && (
          <select aria-label={t("Provider")} value={chosen} onChange={(e) => { setProvider(e.currentTarget.value); setResults(null); setPicked(null); }}>
            {usable.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        )}
        <input class="field" aria-label={t("Search for")} value={query} maxLength={500} onInput={(e) => setTyped(e.currentTarget.value)}
          onKeyDown={(e) => { if (e.key === "Enter") void search(e); }} />
        <button type="button" class="button" disabled={busy || !query.trim()} onClick={search}>{busy ? t("Searching…") : t("Search")}</button>
      </div>
      {usable.length === 1 && <p><small>{t("In {{name}}", { name: usable[0]!.name })}</small></p>}
      {problem && <p class="problem" role="alert">{problem}</p>}
      {picked ? <Picked result={picked} draft={draft} cover={cover} onTicked={onTicked} onBack={() => setPicked(null)} onApply={(...taken) => { setPicked(null); onApply(...taken); }} />
        : results && (results.length ? (
          <ul class="results">
            {results.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => pick(r)} aria-label={r.year ? t("Pick {{title}}, {{year}}", { title: r.title, year: String(r.year) }) : t("Pick {{title}}", { title: r.title })}>
                  <Cover url={r.cover} alt="" />
                  <span><strong>{r.title || r.series}</strong><small>{[r.series && r.series_index !== null ? `${r.series} #${r.series_index}` : r.series, r.year, r.publisher].filter(Boolean).join(", ")}</small></span>
                </button>
              </li>
            ))}
          </ul>
        ) : <p>{t("Nothing was found. Try fewer words.")}</p>)}
    </div>
  );
}

function Picked({ result, draft, cover, onTicked, onBack, onApply }: { result: Result; onBack: () => void } & Pick<Props, "onApply" | "draft" | "cover" | "onTicked">) {
  const fields = differing(draft, result);
  const [ticked, setTicked] = useState<Field[]>(fields.filter((f) => f !== "title" || !draft.title.trim() || !emptyTitle(result.title))), [takeCover, setTakeCover] = useState(!!result.cover);
  const picture = usePicture(result.cover);
  const any = !!ticked.length || (takeCover && !!picture.file);
  useEffect(() => { onTicked(any); }, [any]);
  useEffect(() => () => onTicked(false), []);
  const tick = (f: Field, on: boolean) => setTicked((tag) => (on ? [...tag, f] : tag.filter((x) => x !== f)));
  const now = draft;
  const current = (f: Field): unknown => (isList(f) ? now[f].list : now[f as keyof Draft]);
  return (
    <div class="picked">
      <div class="actions"><button type="button" class="button" onClick={onBack}>{t("Back to the results")}</button></div>
      {!fields.length && !result.cover ? <p>{t("This result has nothing that is not in the details already.")}</p> : (
        <table class="compare">
          <thead><tr><th scope="col">{t("Take")}</th><th scope="col">{t("Now")}</th><th scope="col">{t("Found")}</th></tr></thead>
          <tbody>
            {result.cover && (
              <tr>
                <td><label><input type="checkbox" checked={takeCover && !!picture.file} disabled={!picture.file} onChange={(e) => setTakeCover(e.currentTarget.checked)} />{" "}{t("Cover")}</label></td>
                <td><img class="found-cover" src={cover} alt={t("The cover now")} onError={(e) => { e.currentTarget.hidden = true; }} /></td>
                <td>{picture.src ? <img class="found-cover" src={picture.src} alt={t("The found cover")} /> : t("Fetching…")}</td>
              </tr>
            )}
            {fields.map((f) => (
              <tr key={f}>
                <td><label><input type="checkbox" checked={ticked.includes(f)} onChange={(e) => tick(f, e.currentTarget.checked)} /> {NAMES[f]}</label></td>
                <td>{saying(f, current(f)) || <small>{t("nothing")}</small>}</td>
                <td>{saying(f, result[f])}{f === "authors" && !!result.roles.length && <small> {result.roles.map(([n, r]) => `${n}: ${r}`).join(", ")}</small>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div class="actions">
        <button type="button" class="button main" disabled={!any}
          onClick={() => onApply(apply(draft, result, ticked), ticked, takeCover ? picture.file : null, result)}>{t("Apply")}</button>
      </div>
      <p><small>{t("Apply puts these in the form. Nothing is saved until you save.")}</small></p>
    </div>
  );
}
