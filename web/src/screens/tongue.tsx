/** The language of the app: choosing one, and for the admin adding one. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "../api";
import { Asking } from "../cards";
import { draft, sorted, t, tongue, type Texts } from "../i18n";
import { languages } from "../languages";
import { useMe } from "../me";
import { useScroll } from "../route";
import { Say } from "../say";
import { settings } from "../settings";
import { built, builtTexts, use } from "../speaking";
import { share } from "../travel";

/** A language in its own words, as someone who looks for it knows it. */
function ownName(code: string) {
  try {
    const name = new Intl.DisplayNames([code], { type: "language" }).of(code) ?? code;
    return name[0]!.toLocaleUpperCase(code) + name.slice(1);
  } catch {
    return code;
  }
}
/** Translated by a machine, and not yet read by someone who speaks it. */
const UNCHECKED = ["de", "es", "fr", "hi"];
const HOW = "https://github.com/rgathub/panelglide/blob/main/CONTRIBUTING.md#languages";
const added = (code: string) => api<Texts>(`tongues/${code}`);

export function Language() {
  const { me } = useMe(), has = [...new Set([...built, ...Object.keys(me.languages ?? {})])].sort((a, b) => ownName(a).localeCompare(ownName(b)));
  const change = async (language: string) => {
    share({ language });
    if (await use(language, me.languages ?? {}, added)) location.reload();
  };
  return (
    <section>
      <h2>{t("Language")}</h2>
      <label class="named">{t("Language of the app")}
        <select value={has.includes(settings.language) ? settings.language : ""} onChange={(e) => change(e.currentTarget.value)}>
          <option value="">{t("As the browser says")}</option>
          {has.map((code) => <option key={code} value={code} lang={code}>{ownName(code)}</option>)}
        </select>
      </label>
      {UNCHECKED.includes(tongue()) && <p><small><Say text="A machine made this translation, and nobody has checked it yet. <a>Help to make it better</a>." a={(inside) => <a href={HOW} target="_blank" rel="noreferrer">{inside}</a>} /></small></p>}
      {me.admin && <p><small><Say text="Is yours not here? <a>Add a language</a>." a={(inside) => <a href="#/settings/languages">{inside}</a>} /></small></p>}
    </section>
  );
}

function save(name: string, texts: Texts) {
  const link = document.createElement("a"), url = URL.createObjectURL(new Blob([JSON.stringify(texts, null, 2) + "\n"], { type: "application/json" }));
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** What came of adding a file. Kept for this tab, as the app loads again when it is of the language that is shown. */
type Report = { code: string; count: number; missing: number; wrong: string[] };
const REPORT = "panelglide-language-added";
function reported(): Report | null {
  try {
    return JSON.parse(sessionStorage.getItem(REPORT) ?? "null");
  } catch {
    return null;
  }
}
function report(what: Report | null) {
  try {
    if (what) sessionStorage.setItem(REPORT, JSON.stringify(what));
    else sessionStorage.removeItem(REPORT);
  } catch { /* it is then only shown until the app loads again */ }
}

export function LanguagesPage() {
  const { me, refresh } = useMe(), mine = Object.keys(me.languages ?? {}), file = useRef<HTMLInputElement>(null);
  const [done, setDone] = useState(reported), [code, setCode] = useState(done?.code ?? ""), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  const [left, setLeft] = useState<Record<string, number>>({});
  useScroll(true);
  useEffect(() => () => report(null), []);      // not when the app loads again
  const have = async (which: string) => ({ ...await builtTexts(which), ...(mine.includes(which) ? await added(which) : {}) });
  useEffect(() => {
    let here = true;
    void Promise.all(mine.map(async (which) => [which, sorted(which, await have(which)).missing.length] as const)).then((all) => { if (here) setLeft(Object.fromEntries(all)); }, () => {});
    return () => { here = false; };
  }, [JSON.stringify(me.languages)]);
  const act = async (what: () => Promise<void>) => {
    setBusy(true);
    setProblem("");
    setDone(null);
    report(null);
    try {
      await what();
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  const get = (which: string) => act(async () => save(`panelglide-${which}.json`, draft(which, await have(which))));
  const add = (picked: File) => act(async () => {
    let texts: unknown;
    try {
      texts = JSON.parse(await picked.text());
    } catch { /* said below */ }
    if (!texts || typeof texts !== "object" || Array.isArray(texts)) throw new Error(t("This is not a language file. Download the texts first, and write the translations into that file"));
    const found = sorted(code, texts as Texts), count = Object.keys(found.good).length;
    if (!count) throw new Error(t("There are no translations in this file yet"));
    // Only what is different from the app's own, or better translations of a later version would never be seen
    const own = await builtTexts(code), other = Object.fromEntries(Object.entries(found.good).filter(([key, text]) => text !== own[key]));
    if (Object.keys(other).length) await api(`tongues/${code}`, { method: "PUT", body: other });
    else if (mine.includes(code)) await api(`tongues/${code}`, { method: "DELETE" });
    const what = { code, count, missing: found.missing.length, wrong: found.wrong };
    report(what);
    setDone(what);
    await refresh();
  });
  const names = languages([...built, ...mine]).filter(([one]) => one !== "en");
  return (
    <div class="settings">
      <h1>{t("Languages")}</h1>
      <section>
        <p>{t("Add a language, or change a translation. It works at once, for everyone here. What is not translated stays English.")}</p>
        <label class="named">{t("Language")}
          <select value={code} onChange={(e) => { setCode(e.currentTarget.value); setDone(null); report(null); setProblem(""); }}>
            <option value="">{t("Choose a language")}</option>
            {names.map(([one, name]) => <option key={one} value={one} lang={tongue()}>{name}</option>)}
          </select>
        </label>
        <ol class="steps">
          <li>{t("Download the texts, and write the translation after each English text.")} <button type="button" class="button" disabled={!code || busy} onClick={() => get(code)}>{t("Download the texts")}</button></li>
          <li>{t("Add the file here. You can do so again whenever you have more.")} <button type="button" class="button main" disabled={!code || busy} onClick={() => file.current!.click()}>{t("Add the file")}</button></li>
        </ol>
        <input ref={file} type="file" accept=".json,application/json" hidden aria-label={t("File with the translation")} onChange={(e) => { const picked = e.currentTarget.files?.[0]; e.currentTarget.value = ""; if (picked) void add(picked); }} />
        <p role="status">{done && `${t("{{count}} texts are translated.", { count: done.count })} ${done.missing ? t("{{count}} texts stay English.", { count: done.missing }) : ""}`}</p>
        {!!done?.wrong.length && <div class="problem"><p>{t("These stay English, as a value in double brackets or a link is missing or was changed:")}</p><ul>{done.wrong.slice(0, 20).map((key) => <li key={key}>{key}</li>)}</ul></div>}
        {problem && <p class="problem" role="alert">{problem}</p>}
        <p><small><Say text="Want everyone to have it? <a>Send it to PanelGlide</a>, and it comes with the next version." a={(inside) => <a href={HOW} target="_blank" rel="noreferrer">{inside}</a>} /></small></p>
      </section>
      {!!mine.length && (
        <section>
          <h2>{t("Added here")}</h2>
          <ul class="rows">{mine.map((one) => (
            <li key={one}>
              <span><span lang={one}>{ownName(one)}</span><small>{left[one] === undefined ? "" : left[one] ? t("{{count}} texts stay English.", { count: left[one]! }) : t("All is translated.")}</small></span>
              <div>
                <button type="button" class="button" aria-label={t("Download {{name}}", { name: ownName(one) })} disabled={busy} onClick={() => get(one)}>{t("Download")}</button>
                <Asking button={t("Remove")} what={t("Remove {{name}}", { name: ownName(one) })} sure={t("Remove this language")} onYes={async () => { await api(`tongues/${one}`, { method: "DELETE" }); await refresh(); }}>
                  {built.includes(one) ? t("The translation that comes with the app is used again.") : t("Those who use it see English again.")}</Asking>
              </div>
            </li>
          ))}</ul>
        </section>
      )}
    </div>
  );
}
