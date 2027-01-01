import { t } from "../i18n";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Asking, Choose, focusTitle } from "../cards";
import { PasswordForm, Version } from "../frame";
import { heard } from "../heard";
import { useMe } from "../me";
import { replace, to, useScroll } from "../route";
import { Say } from "../say";
import { MAGAZINES, OPENINGS, openStrips, remember, settings, type Settings } from "../settings";
import { setApart, share } from "../travel";
import { LookUpAuthors } from "./author";
import { Looks } from "./look";
import type { Comic, Device, Key, Layout, Provider, Status } from "../types";
import { forgetAll, sendWaiting } from "../kept";
import { KeptList } from "./offline";
import { dayName } from "../time";
import { LibrariesPage, OneUser, sentence, Tags, Users } from "./admin";
import { ActivityPage } from "./activity";
import { CheckUpPage } from "./checkup";
import { LookupPage } from "./lookup";
import { NamesPage } from "./names";
import { Language, LanguagesPage } from "./tongue";
import { TrashPage } from "./trash";

type Section = { id: string; name: string; admin?: boolean; /** Also for those who may edit details. */ edit?: boolean; /** For those who may see how scans go. The admin has the panel finder. */ watch?: boolean; page: (value: string) => JSX.Element };
const SECTIONS: Section[] = [
  { id: "reading", name: t("Reading"), page: () => <Reading /> },
  { id: "account", name: t("Account"), page: () => <Account /> },
  { id: "progress", name: t("Scan progress"), watch: true, page: () => <PanelFinder /> },
  { id: "libraries", name: t("Libraries"), admin: true, page: (value) => <LibrariesPage asked={value} /> },
  { id: "panels", name: t("Panel finder"), admin: true, page: () => <PanelFinder /> },
  { id: "match", name: t("Match"), admin: true, page: () => <MatchProviders /> },
  { id: "lookup", name: t("Look-up"), edit: true, page: () => <LookupPage /> },
  { id: "users", name: t("Users"), admin: true, page: (value) => (value ? <OneUser key={value} id={value} /> : <Users />) },
  { id: "tags", name: t("Tags"), admin: true, page: () => <Tags /> },
  { id: "languages", name: t("Languages"), admin: true, page: () => <LanguagesPage /> },
  { id: "names", name: t("Names"), admin: true, page: () => <NamesPage /> },
  { id: "checkup", name: t("Check-up"), admin: true, page: () => <CheckUpPage /> },
  { id: "trash", name: t("Trash"), admin: true, page: () => <TrashPage /> },
  { id: "activity", name: t("Activity"), admin: true, page: () => <ActivityPage /> },
];

const PHONE = matchMedia("(max-width: 720px)");       // as in style.css
function usePhone() {
  const [phone, setPhone] = useState(PHONE.matches);
  useEffect(() => {
    const changed = () => setPhone(PHONE.matches);
    PHONE.addEventListener("change", changed);
    return () => PHONE.removeEventListener("change", changed);
  }, []);
  return phone;
}

/** The menu, and beside it one section. On a phone the menu is a screen of its own. */
export function SettingsPage({ section, value }: { section: string; value: string }) {
  const { me } = useMe();
  const seen = SECTIONS.filter((s) => me.admin ? !s.watch : !s.admin && (!s.edit || me.edit) && (!s.watch || me.watch)), asked = seen.find((s) => s.id === section);
  const shown = asked ?? seen.find((s) => s.id === (me.admin ? "panels" : "reading"))!;
  const phone = usePhone(), box = useRef<HTMLDivElement>(null), page = useRef<HTMLDivElement>(null);
  const here = to("settings", section, value), visit = useRef({ here, section, fromMenu: false });
  if (visit.current.here !== here) visit.current = { ...visit.current, here, fromMenu: visit.current.here === to("settings", "", "") };
  // What was tapped is gone, so the focus goes to what took its place
  useEffect(() => {
    const before = visit.current.section;
    visit.current.section = section;
    if (!phone || before === section || section === "libraries" && value) return;      // the library that was asked for has it
    (section ? page.current : box.current?.querySelector<HTMLElement>(`nav a[href="${to("settings", before)}"]`))?.focus({ preventScroll: true });
  }, [section]);
  /** Back to the menu if that is the step before, so that Back does not return here. */
  const up = (e: Event) => {
    e.preventDefault();
    if (visit.current.fromMenu) history.back();
    else replace("#/settings");
  };
  const links = (some: Section[]) => (
    <ul>{some.map((s) => <li key={s.id}><a href={to("settings", s.id)} aria-current={s === shown ? "page" : undefined}>{s.name}</a></li>)}</ul>
  );
  return (
    <div ref={box} class={section ? "sections" : "sections listed"}>
      <nav aria-label={t("Settings")}>
        <h2>{t("Settings")}</h2>
        {links(seen.filter((s) => !s.admin && !(me.admin && s.edit)))}
        {me.admin && links(seen.filter((s) => s.admin || s.edit))}
        <Version />
      </nav>
      {/* Not the section before, with what was typed into it */}
      {(section || !phone) && (
        <div key={shown.id} ref={page} role="region" aria-label={shown.name} tabIndex={-1}>
          {!(asked?.id === "users" && value) && <a class="back up" href="#/settings" onClick={up}>{t("Settings")}</a>}
          {shown.page(asked ? value : "")}
        </div>
      )}
    </div>
  );
}

type Finder = Status["libraries"][number];

const FINDERS = { own: t("PanelGlide’s own model"), pair: t("Inkwell and Koharu") } as const;
const MODELS = "https://github.com/rgathub/panelglide#panel-models";

/** Which model finds the panels. One whose files are not there cannot be chosen. */
function Choice({ finders, act }: { finders: NonNullable<Status["finders"]>; act: Act }) {
  const [mine, setMine] = useState<string | null>(null);      // until the server has it
  const now = mine ?? finders.find((f) => f.chosen)?.id;
  const choose = async (finder: string) => {
    setMine(finder);
    await act("finder", "PUT", { finder });
    setMine(null);
  };
  return (
    <fieldset class="finders">
      <legend>{t("Find panels with")}</legend>
      {finders.map((f) => (
        <div key={f.id}>
          <label><input type="radio" name="finder" checked={now === f.id} disabled={!!f.missing.length || mine !== null} onChange={() => choose(f.id)} />{FINDERS[f.id]}</label>
          <small>{f.missing.length ? <Say text="Missing from the models folder: {{files}}. <a>How to get the models</a>" values={{ files: f.missing.join(", ") }} a={(inside: string) => <a href={MODELS} target="_blank" rel="noreferrer">{inside}</a>} />
            : f.with_app ? t("Ready, it comes with the app.") : t("Ready, from the models folder.")}</small>
        </div>
      ))}
      <small>{t("A change counts for new comics. Those that are done keep their panels until you press Rescan.")}</small>
    </fieldset>
  );
}

type Act = (path: string, method?: "POST" | "PUT" | "DELETE", body?: unknown) => Promise<unknown>;

/** How sure the finder must be of a page in a library to split it. Takes effect at once. `magazines`: that of PanelGlide’s own model, for their comic pages. */
function Sureness({ library: l, least, most, magazines, act }: { library: Finder; least: number; most: number; magazines?: boolean; act: Act }) {
  const [mine, setMine] = useState<number | null>(null);      // until the server has it
  const there = magazines ? l.guided.sure : l.sure, now = mine ?? there;
  const save = async (sure: number) => {
    setMine(sure);
    await act(`libraries/${l.id}/splitting`, "PUT", magazines ? { sure, finder: "own" } : { sure });
    setMine((last) => (last === sure ? null : last));
  };
  return (
    <div class="splitting">
      <label class="sureness">{magazines ? t("How sure the finder must be of comic pages") : t("How sure the finder must be")}<span><input type="range" min={least} max={most} step={5} value={now} aria-valuetext={`${now}%`} aria-label={magazines ? t("How sure the finder must be of comic pages in {{name}}", { name: l.name }) : t("How sure the finder must be in {{name}}", { name: l.name })}
          onInput={(e) => { const sure = Number(e.currentTarget.value); setMine(sure === there ? null : sure); }} onChange={(e) => save(Number(e.currentTarget.value))} /><b aria-hidden="true">{now}%</b></span>
      </label>
      <small>{t("Lower goes panel to panel on more pages, higher shows more pages whole. This is the finder’s own estimate, not the share of pages that come out right.")}</small>
      {!magazines && !!l.older && <small>{t("{{count}} comics have the panels of another finder and do not follow this.", { count: l.older })} {l.running ? t("Rescan finds their panels again.", { count: l.older })
        : t("Switch on Find panels in new comics, then press Rescan to find their panels again.", { count: l.older })}</small>}
    </div>
  );
}

/** The model that finds the columns in magazines: it is in no image, as few need it and it is large. */
function Model({ model: m, act }: { model: Layout; act: Act }) {
  const size = Math.round(m.size / 1e6);
  return (
    <div class="model">
      <p role="status">{m.state === "ready" ? t("The model is ready.") : m.state === "downloading" ? t("Downloading, {{percent}}%", { percent: String(Math.floor((m.done / m.size) * 100)) }) : m.state === "missing" && !m.problem && t("The model is not downloaded.")}</p>
      {m.problem && <p class="problem" role="alert">{sentence(heard(m.problem))}</p>}
      {m.state === "ready" ? m.writable && <Asking button={t("Remove")} what={t("Remove the model for magazines")} sure={t("Remove the model")} onYes={() => act("columns/model", "DELETE")}>{t("No more columns are found then. Those that were found stay.")}</Asking>
        : m.state === "downloading" ? <button type="button" class="button" onClick={() => act("columns/model", "DELETE")}>{t("Cancel")}</button>
        : m.writable ? <button type="button" class="button" onClick={() => act("columns/model")}>{t("Download, {{size}} MB", { size: String(size) })}</button>
        : <p>{t("The app cannot write to the models folder, so it cannot download the model.")}</p>}
      {m.state !== "ready" && <small><Say text="By PaddlePaddle, licence Apache 2.0. It comes from huggingface.co. <a>How to put it there yourself</a>" a={(inside: string) => <a href={MODELS} target="_blank" rel="noreferrer">{inside}</a>} /></small>}
    </div>
  );
}

/** Columns in magazines: the model, and the libraries where they are looked for. Others than admins see only how it goes. */
function Columns({ status: s, act }: { status: Status; act: Act }) {
  const { me } = useMe(), { data: model, reload } = useLoad<Layout>(me.admin ? "columns/model" : "");
  const [turning, setTurning] = useState<Record<string, boolean>>({});        // until the server has it
  const coming = model?.state === "downloading", busy = useRef(false);
  useEffect(() => {
    const timer = setInterval(async () => {
      if (!me.admin || document.hidden || busy.current) return;
      busy.current = true;
      await reload();
      busy.current = false;
    }, coming ? 1000 : 5000);
    return () => clearInterval(timer);
  }, [coming]);
  const change: Act = async (...what) => { await act(...what); await reload(); };
  const turn = async (id: string, running: boolean) => {
    setTurning((now) => ({ ...now, [id]: running }));
    await change(`libraries/${id}/guided`, "PUT", { running });
    setTurning(({ [id]: now, ...rest }) => (now === running || now === undefined ? rest : { ...rest, [id]: now }));
  };
  const own = s.finders?.find((f) => f.chosen)?.id === "own";
  const shown = s.libraries.filter((l) => l.guided.count || l.guided.running);
  if (!me.admin && !shown.some((l) => l.guided.running)) return null;
  return (
    <section class="columns" aria-label={t("Columns in magazines")}>
      <h2>{t("Columns in magazines")}</h2>
      <p>{t("Guides the reader down each column of a magazine, and from panel to panel on its comic pages.")} {me.admin && t("This needs a model that does not come with the app.")}</p>
      {me.admin && model && <Model model={model} act={change} />}
      {s.guide?.warning && <p class="problem">{s.guide.warning.split("; ").map((one) => sentence(heard(one))).join(" ")}</p>}
      {!shown.length && <p>{t("No library has magazines yet. Edit details says which titles are magazines.")}</p>}
      <ul class="rows finder">
        {shown.map((l) => (
          <li key={l.id} role="group" aria-label={t("Columns in {{name}}", { name: l.name })}>
            <span>
              {l.name}
              <small aria-live="polite">{t("{{done}} of {{count}} magazines done.", { done: l.guided.done, count: l.guided.count })}</small>
              {l.guided.running && !!l.guided.count && <progress max={l.guided.count} value={l.guided.done} aria-label={t("Magazines done in {{name}}", { name: l.name })} />}
            </span>
            {me.admin && <div><label class="switch"><input type="checkbox" role="switch" aria-label={t("Find columns in magazines of {{name}}", { name: l.name })} checked={turning[l.id] ?? l.guided.running} disabled={model?.state !== "ready" && !l.guided.running} onChange={(e) => turn(l.id, e.currentTarget.checked)} />{t("Find columns in magazines")}</label></div>}
            {/* Where PanelGlide’s own model finds the panels of its comics, that one slider is for both */}
            {me.admin && l.guided.running && !(own && Object.keys(l.counts).length) && <Sureness library={l} least={50} most={s.most} magazines act={act} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The panel finder for the admin. Others may be allowed to see how it goes, and change nothing. */
function PanelFinder() {
  const { data: s, error, reload } = useLoad<Status>("status");
  const { data: comics = [], reload: reloadComics } = useLoad<Comic[]>("comics");
  const [problem, setProblem] = useState(""), { me, pick } = useMe();
  const [turning, setTurning] = useState<Record<string, boolean>>({});        // until the server has it
  useScroll(!!s);
  // One at a time: while signed out, each one waits for the sign-in
  const busy = useRef(false);
  const poll = async () => { busy.current = true; await reload(); busy.current = false; };
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden && !busy.current) poll(); }, 3000);
    return () => clearInterval(timer);
  }, []);
  const act: Act = async (path, method = "POST", body) => {
    let answer: unknown;
    try {
      answer = await api(path, { method, body });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await Promise.all([reload(), reloadComics()]);
    return answer;
  };
  const turn = async (id: string, on: boolean) => {
    setTurning((now) => ({ ...now, [id]: on }));
    await act(`libraries/${id}/finding`, "PUT", { running: on });
    setTurning(({ [id]: now, ...rest }) => (now === on || now === undefined ? rest : { ...rest, [id]: now }));
  };
  const facts = s && [s.worker?.device && t("Runs on {{device}}", { device: s.worker.device }),
    s.current && s.pages_per_minute && t("{{count}} pages a minute", { count: Math.round(s.pages_per_minute) })].filter(Boolean).join(", ");
  return (
    <div class="settings">
      <h1>{me.admin ? t("Panel finder") : t("Scan progress")}</h1>
      <section>
      {facts && <p>{facts}</p>}
      {s?.worker?.warning && <p class="problem">{s.worker.warning.split("; ").map((one) => heard(one)).join("; ")}</p>}
      {(problem || error) && <p class="problem" role="alert">{problem || error}</p>}
      {me.admin && s?.finders && <Choice finders={s.finders} act={act} />}
      {s && !s.libraries.length && !me.admin && <p>{t("There is nothing here that you can see.")}</p>}
      {s && !s.libraries.length && me.admin && <p><Say text="There is no library yet. <a>Add one</a>, then switch on finding panels in it here." a={(inside: string) => <a href="#/settings/libraries">{inside}</a>} /></p>}
      <ul class="rows finder">
        {s?.libraries.map((l) => {
          const total = Object.values(l.counts).reduce((x, y) => x + y, 0), done = l.counts.done ?? 0, waits = l.running ? l.later : 0, left = total - done - (l.counts.failed ?? 0) - waits, current = s.current?.library === l.id ? s.current : null;
          const books = !total && !l.missing && comics.some((c) => c.library === l.id && (c.kind === "book" || c.magazine));
          const doing = current ? t("{{title}}: page {{page}} of {{pages}}.", { title: current.title, page: current.pages_done, pages: current.page_count || "?" })
            : !l.running ? (!left ? t("Off, so new comics get no panels.") : t("Off, {{count}} comics without panels.", { count: left }))
            : !left ? (total && !waits && !l.scanning ? t("Nothing left to do.") : "") : s.current ? t("Waiting for another library.") : me.admin ? t("Getting ready.") : t("Waiting for its turn.");
          // What was asked for goes on, or waits for others. "" when nothing does, or a Rescan would take more comics. New files meanwhile: Rescan in Libraries
          const under = current && l.running ? t("Finding panels") : l.scanning && !l.in_line ? t("Scanning") : l.scanning || (l.running && left && !l.away) ? t("Waiting") : "";
          const asked = l.scanning || !waits && !l.older ? under : "";
          const failed = comics.filter((c) => c.library === l.id && c.state === "failed" && !c.missing);
          return (
            <li key={l.id} role="group" aria-label={l.name}>
              <span>
                {l.name}
                <small aria-live="polite">{[total ? t("{{done}} of {{count}} comics done.", { done, count: total }) : l.missing ? t("No comics here now.") : books ? (comics.some((c) => c.library === l.id && c.magazine) ? t("Only magazines and books, which need no panels.") : t("Only books, which need no panels.")) : !l.scanning && t("No comics yet."), !books && doing, !!waits && (me.admin ? t("{{count}} comics wait until you press Rescan.", { count: waits }) : t("{{count}} comics wait until the admin presses Rescan.", { count: waits }))].filter(Boolean).join(" ")}{!!l.missing && <> <Say text="<a>{{count}} files missing</a>." values={{ count: l.missing }} a={(inside: string) => <a href="#/library/show/missing" onClick={() => pick(l.id)}>{inside}</a>} /></>}</small>
                {/* Its files, not its panels: these are found meanwhile */}
                <small aria-live="polite">{l.in_line ? t("New files are looked for after those of another library.") : l.scanning && t("Looking for new, changed and moved files.")}</small>
                {!!total && <progress max={total} value={done} aria-label={t("Comics done in {{name}}", { name: l.name })} />}
                {l.error && <small><span class="problem">{sentence(heard(l.error))}</span> <a href={to("settings", "libraries", l.id)}>{t("See {{name}} in Libraries", { name: l.name })}</a></small>}
              </span>
              {me.admin && <div>
                <label class="switch"><input type="checkbox" role="switch" aria-label={t("Find panels in new comics of {{name}}", { name: l.name })} checked={turning[l.id] ?? l.running} onChange={(e) => turn(l.id, e.currentTarget.checked)} />{t("Find panels in new comics")}</label>
                <button type="button" class="button" aria-label={t("Rescan {{name}}", { name: l.name })} disabled={!!asked} onClick={() => act(`libraries/${l.id}/scan`)}>{asked || t("Rescan")}</button>
              </div>}
              {me.admin && !books && <Sureness library={l} least={s.least} most={s.most} act={act} />}
              {!!failed.length && (
                <div class="failed">
                  <h2>{t("Failed comics")}</h2>
                  <ul class="rows">{failed.map((c) => (
                    <li key={c.id}>
                      <span><a href={to("comic", c.id)}>{c.title}</a><small>{c.error && heard(c.error)}</small></span>
                      {me.admin && <button type="button" class="button" aria-label={t("Try {{title}} again", { title: c.title })} onClick={() => act(`comics/${c.id}/process`)}>{t("Try again")}</button>}
                    </li>
                  ))}</ul>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      </section>
      {s && <Columns status={s} act={act} />}
    </div>
  );
}

/** Where Match looks for details. The secrets are container settings, so this only turns providers on and off. */
function MatchProviders() {
  const { data, reload } = useLoad<Provider[]>("match/providers"), [problem, setProblem] = useState("");
  useScroll(!!data);
  const turn = async (p: Provider, on: boolean) => {
    try {
      await api(`match/providers/${p.id}`, { method: "PUT", body: { on } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  return (
    <div class="settings">
      <h1>{t("Match")}</h1>
      <section>
      <p>{t("Where Edit details can look for a comic’s details. Keys and passwords go in the container’s settings.")}</p>
      <ul class="rows">
        {(data ?? []).map((p) => (
          <li key={p.id}>
            <span>{p.name}<small>{p.ready ? t("Ready") : p.needs.length === 2 ? t("Needs {{first}} and {{second}}", { first: p.needs[0]!, second: p.needs[1]! }) : t("Needs {{name}}", { name: p.needs.join(", ") })}</small></span>
            <label class="switch"><input type="checkbox" aria-label={t("Use {{name}}", { name: p.name })} checked={p.ready && p.on} disabled={!p.ready} onChange={(e) => turn(p, e.currentTarget.checked)} />{p.ready && p.on ? t("On") : t("Off")}</label>
          </li>
        ))}
      </ul>
      {problem && <p class="problem" role="alert">{problem}</p>}
      </section>
      <LookUpAuthors />
    </div>
  );
}

/** "Chrome on Windows", as the server says it. */
function deviceName(said: string) {
  const [browser, system] = said.split(" on ");
  return system ? t("{{browser}} on {{system}}", { browser: browser!, system }) : said || t("Unknown device");
}

/** How comics look and open, for this person or on this device. */
function Reading() {
  const { me, refresh } = useMe();
  const [, redraw] = useState(settings), [mine, setMine] = useState({ whole_page: me.whole_page, near_end: me.near_end }), [unsaved, setUnsaved] = useState("");
  useScroll(true);
  const change = (next: Partial<Settings>) => { share(next); redraw(settings); };
  const prefer = async (next: Partial<typeof mine>) => {
    const before = mine;
    setMine({ ...mine, ...next });
    try {
      await api("me/preferences", { method: "PUT", body: next });
      setUnsaved("");
      await refresh();
    } catch (e) {
      setMine(before);
      setUnsaved((e as Error).message);
    }
  };
  return (
    <div class="settings">
      <h1>{t("Reading")}</h1>
      <Language />
      <section>
        <h2>{t("Pages")}</h2>
        <p>{t("How a comic opens.")}</p>
        <div class="opening">
          <b>{t("Comics")}</b>
          <Choose label={t("Open comics in")} value={settings.view} choices={OPENINGS} onChange={(view) => change({ view })} />
          <small>{t("Panels goes from panel to panel. Two pages are side by side, as in the printed comic; an upright phone or a narrow window shows one. Scroll has the pages below each other.")}</small>
        </div>
        <div class="opening">
          <b>{t("Magazines")}</b>
          <Choose label={t("Open magazines in")} value={settings.magazines} choices={MAGAZINES} onChange={(magazines) => change({ magazines })} />
          <label class="switch"><input type="checkbox" role="switch" checked={settings.columns} disabled={settings.magazines !== "width"} onChange={(e) => change({ columns: e.currentTarget.checked })} />{t("Go down the columns, where they were found")}</label>
          <small>{t("Page width makes the page as wide as the screen, and goes down it in steps. A zoom by hand stays from page to page there, which helps on a phone.")}</small>
        </div>
        <div class="opening">
          <b>{t("Strips")}</b>
          <Choose label={t("Open strips in")} value={openStrips()} choices={{ panels: t("Panels"), scroll: t("Scroll") }} onChange={(strips) => change({ strips })} />
          <small>{t("Comics with mostly wide, low pages, as in a newspaper. They are recognized by themselves and open in this view instead.")}</small>
        </div>
      </section>
      <section>
        <h2>{t("While reading")}</h2>
        <div class="boxes">
          <label><input type="checkbox" checked={mine.whole_page} onChange={(e) => prefer({ whole_page: e.currentTarget.checked })} />{t("Show the whole page after its last panel")}</label>
          <label><input type="checkbox" checked={mine.near_end} onChange={(e) => prefer({ near_end: e.currentTarget.checked })} />{t("Finish a comic when I close it near the end")}</label>
          <label><input type="checkbox" checked={settings.ask} onChange={(e) => change({ ask: e.currentTarget.checked })} />{t("Ask whether to start over when I come back after 30 days")}</label>
        </div>
        <p><small>{t("Near the end is the last tenth of a comic, with 5 pages or fewer left. The comic’s page then lets you keep your place.")}</small></p>
        {unsaved && <p class="problem" role="alert">{unsaved}</p>}
      </section>
      <section>
        <h2>{t("Look")}</h2>
        <p>{t("The colors of the app. Around the pages of a comic it stays dark.")}</p>
        <Looks />
      </section>
      <section>
        <h2>{t("On your devices")}</h2>
        <div class="boxes"><label><input type="checkbox" checked={settings.apart} onChange={async (e) => {
          setApart(e.currentTarget.checked);
          redraw(settings);
          await refresh();
          redraw(settings);
        }} />{t("Use other settings on this device")}</label></div>
        <p><small>{t("How comics open, the look, and how books look are the same wherever you sign in. A device with other settings, such as an e-reader, keeps its own. The size of covers and of a book’s text is always set on each device.")}</small></p>
      </section>
      <KeptList />
    </div>
  );
}

/** Something to put into another app, with a button to copy it. */
function ToCopy({ label, button, value, fresh }: { label: string; button: string; value: string; fresh?: boolean }) {
  const field = useRef<HTMLInputElement>(null), [said, setSaid] = useState("");
  useEffect(() => { if (fresh) field.current?.focus(); }, []);
  const copy = async () => {
    field.current!.focus();
    field.current!.select();
    // Browsers have no clipboard on plain http
    const done = navigator.clipboard ? await navigator.clipboard.writeText(value).then(() => true, () => false) : document.execCommand("copy");
    setSaid(done ? t("Copied") : t("Select it, and copy it yourself"));
  };
  return (
    <div class="to-copy">
      <label>{label}<input ref={field} class="field" readOnly value={value} spellcheck={false} onFocus={(e) => e.currentTarget.select()} /></label>
      <button type="button" class="button" aria-label={button} onClick={copy}>{t("Copy")}</button>
      <small role="status">{said}</small>
    </div>
  );
}

/** The address of this server and the key, for an app that can scan them. */
function KeyCode({ value }: { value: string }) {
  const [code, setCode] = useState<{ size: number; path: string } | null>(null);
  const show = async () => {
    const { encode } = await import("uqr");
    const { size, data } = encode(`panelglide:connect?url=${encodeURIComponent(location.origin)}&key=${encodeURIComponent(value)}`, { border: 4 });
    setCode({ size, path: data.map((row, y) => row.map((dark, x) => (dark ? `M${x} ${y}h1v1h-1z` : "")).join("")).join("") });
  };
  if (!code) return <button type="button" class="button" onClick={() => void show()}>{t("Show it as a QR code")}</button>;
  return (
    <figure class="key-code">
      <svg viewBox={`0 0 ${code.size} ${code.size}`} role="img" aria-label={t("QR code of the key")} shape-rendering="crispEdges"><rect width={code.size} height={code.size} fill="#fff" /><path d={code.path} fill="#000" /></svg>
      <figcaption>{t("For an app that can scan it. It holds the address of this server and the key, so show it to nobody else.")}</figcaption>
    </figure>
  );
}

function OtherApps() {
  const { me } = useMe(), { data: keys, error, reload } = useLoad<Key[]>("me/keys");
  const [making, setMaking] = useState(false), [manages, setManages] = useState(false), [days, setDays] = useState(""), [made, setMade] = useState(""), [problem, setProblem] = useState("");
  const form = useRef<HTMLFormElement>(null), first = useRef<HTMLInputElement>(null);
  useEffect(() => { if (making) first.current?.focus(); }, [making]);
  const make = async (e: Event) => {
    e.preventDefault();
    const given = new FormData(form.current!);
    try {
      const { key } = await api<{ key: string }>("me/keys", { method: "POST", body: { name: given.get("name"), admin: manages, days: Number(days) || null, password: given.get("password") } });
      setProblem("");
      setMaking(false);
      setMade(key);
      await reload();
    } catch (x) {
      setProblem((x as Error).message);
    }
  };
  return (
    <section class="other-apps">
      <h2>{t("Other apps")}</h2>
      <p>{t("Read your library in an e-reader or comic app that knows OPDS, such as KOReader, Panels or Chunky. Give it this address, your name, and a key from below as the password. It sees what you see, and cannot change the library.")}</p>
      <ToCopy label={t("Catalog (OPDS)")} button={t("Copy the catalog's address")} value={`${location.origin}/opds`} />
      <ToCopy label={t("KOReader progress sync")} button={t("Copy the sync address")} value={`${location.origin}/koreader`} />
      <p><small>{t("In KOReader, set this as the custom sync server, and log in with your name and a key. Then books and comics open where you stopped, here and there.")}</small></p>
      {!me.download && <p><small>{t("You may not download, so the catalog only has comics, to read page by page. Ask the admin if you want the files.")}</small></p>}
      {error && <p class="problem" role="alert">{error}</p>}
      <ul class="rows keys">{keys?.map((k) => (
        <li key={k.id}>
          <span>{k.name}<small>{k.admin && `${t("Admin key.")} `}{k.used === null ? t("Not used yet.") : t("Last used {{day}}.", { day: dayName(k.used) })}{k.expires !== null && ` ${k.expires * 1000 < Date.now() ? t("It has stopped working") : t("Stops {{day}}", { day: dayName(k.expires) })}`}</small></span>
          <div><Asking button={t("Remove")} what={t("Remove {{name}}", { name: k.name })} sure={t("Remove this key")} onYes={async () => {
            await api(`me/keys/${k.id}`, { method: "DELETE" });
            await reload();
          }}>{t("Apps that use {{name}} can no longer sign in.", { name: k.name })}</Asking></div>
        </li>
      ))}</ul>
      {made ? <div class="new-key">
        <ToCopy label={t("Your new key")} button={t("Copy the key")} value={made} fresh />
        <KeyCode value={made} />
        <p>{t("Put it into the app now. It is not shown again, but you can always make another.")}</p>
        <button type="button" class="button main" onClick={() => { setMade(""); focusTitle(); void reload(); }}>{t("Done")}</button>
      </div> : making ? <form ref={form} class="password" onSubmit={make}>
        <input name="username" autocomplete="username" value={me.name} readOnly hidden />
        <label>{t("What is it for?")}<input ref={first} class="field" name="name" placeholder={t("Kobo")} maxLength={100} autocomplete="off" required /></label>
        {me.admin && <label>{t("What may it do?")}<select class="field" value={manages ? "manage" : ""} onChange={(e) => { const all = e.currentTarget.value === "manage"; setManages(all); setDays(all ? "90" : ""); }}>
          <option value="">{t("Read, as you")}</option><option value="manage">{t("Manage the library")}</option>
        </select></label>}
        {manages && <p><small>{t("For a script or an AI agent that you trust. Through the API it can scan, upload, change details and panels, move titles to the trash and say what users may see. It cannot empty the trash, delete users, or change admins, passwords and keys. It does not work in e-readers.")}</small></p>}
        <label>{t("Stops working")}<select class="field" name="days" value={days} onChange={(e) => setDays(e.currentTarget.value)}>
          <option value="">{t("Never")}</option><option value="30">{t("After 30 days")}</option><option value="90">{t("After 90 days")}</option><option value="365">{t("After a year")}</option>
        </select></label>
        <label>{t("Your own password")}<input class="field" type="password" name="password" autocomplete="current-password" required /></label>
        <p><small>{t("Changing your password removes all keys.")}</small></p>
        <button class="button main">{t("Make the key")}</button> <button type="button" class="button" onClick={() => { setMaking(false); setProblem(""); }}>{t("Cancel")}</button>
        <p class="problem" role="alert">{problem}</p>
      </form> : <button type="button" class="button" onClick={() => { setManages(false); setDays(""); setMaking(true); }}>{t("New key")}</button>}
    </section>
  );
}

function Account() {
  const { me } = useMe();
  const [problem, setProblem] = useState(""), [changed, setChanged] = useState(false);
  const { data: devices, error, reload } = useLoad<Device[]>("me/sessions"), others = devices?.filter((d) => !d.current) ?? [];
  useScroll(true);
  const end = async (which: string) => {
    try {
      await api(`me/sessions${which}`, { method: "DELETE" });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
    focusTitle();      // the button is gone
  };
  const signOut = async () => {
    try {
      await Promise.race([sendWaiting(), new Promise((r) => setTimeout(r, 10_000))]);     // another tab can be in the way
      await api("logout", { method: "POST" });
    } catch (e) {
      return setProblem((e as Error).message);
    }
    await forgetAll().catch(() => {});      // the next one here may be someone else
    remember({ filters: [], library: "", shifted: {} });
    location.hash = "#/";
    location.reload();      // drops everything that was loaded
  };
  return (
    <div class="settings">
      <h1>{t("Account")}</h1>
      <section>
        <p>{t("You are signed in as {{name}}.", { name: me.name })}</p>
        {problem && <p class="problem" role="alert">{problem}</p>}
        <button class="button" onClick={signOut}>{t("Sign out")}</button>
        <details onToggle={() => setChanged(false)}>
          <summary>{t("Change password")}</summary>
          <PasswordForm name={me.name} onDone={() => { setChanged(true); void reload(); }} />
          <p role="status">{changed && t("Your password is changed. Other devices have to sign in again, and other apps need a new key.")}</p>
        </details>
      </section>
      <OtherApps key={String(changed)} />
      <section>
        <h2>{t("Signed-in devices")}</h2>
        {error && <p class="problem" role="alert">{error}</p>}
        <ul class="rows devices">{devices?.map((d) => (
          <li key={d.id}>
            <span>{deviceName(d.device)}<small>{d.current ? t("This device") : d.used === null ? t("Not used since the last update") : t("Last used {{day}}", { day: dayName(d.used) })}</small></span>
            {!d.current && <button class="button" aria-label={d.device ? t("Sign out {{device}}", { device: d.device }) : t("Sign out unknown device")} onClick={() => end(`/${d.id}`)}>{t("Sign out")}</button>}
          </li>
        ))}</ul>
        {!!others.length && <p><small>{t("A device you sign out also loses the comics kept on it, once it connects again.")}</small></p>}
        {others.length > 1 && <Asking button={t("Sign out all other devices")} sure={t("Sign out {{count}} devices", { count: others.length })} onYes={async () => {
          await api("me/sessions", { method: "DELETE" });
          await reload();
        }}>{t("This signs you out everywhere but here.")}</Asking>}
      </section>
    </div>
  );
}
