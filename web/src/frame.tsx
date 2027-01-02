import { t } from "./i18n";
import type { ComponentChildren } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api, coverUrl, signIn, useLoad } from "./api";
import { condition, Picture } from "./cards";
import icon from "./icon.svg";
import { called, kindsOf, search } from "./library";
import { useMe, within } from "./me";
import { to } from "./route";
import { settings } from "./settings";
import type { Comic } from "./types";

const PLACES = [
  ["", t("Home"), "M4 11l8-7 8 7v9h-5v-6H9v6H4z"],
  ["library", t("Library"), "M4 5h6l2 2 2-2h6v14h-6l-2 1-2-1H4z"],
  ["series", t("Series", { count: 2 }), "M4 5h4v14H4zM10 5h4v14h-4zM16 5h4v14h-4z"],
  ["collections", t("Collections"), "M4 8h16v11H4zM6 5h12M8 2h8"],
  ["authors", t("Authors"), "M12 4a4 4 0 100 8 4 4 0 000-8zM4 20c0-4 3-6 8-6s8 2 8 6"],
  ["bookmarks", t("Bookmarks"), "M6 3h12v18l-6-5-6 5z"],
  ["stats", t("Stats"), "M4 20h16M6 20v-7h3v7M11 20V5h3v15M16 20v-10h3v10"],
  ["more", t("More"), "M5 11h2v2H5zM11 11h2v2h-2zM17 11h2v2h-2z"],
] as const;
/** On a phone these are on the More screen. */
const UNDER_MORE = ["authors", "bookmarks", "stats", "settings"];
const STATS = PLACES[6][2], UPLOAD = "M12 16V4M7 9l5-5 5 5M4 15v5h16v-5", PERSON = PLACES[4][2];
const GEAR = "M12 9a3 3 0 100 6 3 3 0 000-6zM10 3h4l.6 2.7 1.7 1 2.6-.9 2 3.4-2 1.9v1.8l2 1.9-2 3.4-2.6-.9-1.7 1L14 21h-4l-.6-2.7-1.7-1-2.6.9-2-3.4 2-1.9v-1.8l-2-1.9 2-3.4 2.6.9 1.7-1z";

const Icon = ({ path }: { path: string }) => <svg viewBox="0 0 24 24" aria-hidden="true"><path d={path} /></svg>;

const LATER = 2500;
function Search() {
  const [text, setText] = useState(""), [open, setOpen] = useState(false), [chosen, setChosen] = useState(-1);
  // The list can be long, so the screen that opens gets what it needs first
  const { library } = useMe(), [wanted, want] = useState(false), { data: list, error } = useLoad<Comic[]>(wanted ? within("comics", library) : ""), data = list ?? [];
  useEffect(() => { const timer = setTimeout(() => want(true), LATER); return () => clearTimeout(timer); }, []);
  const box = useRef<HTMLDivElement>(null);
  const found = open ? search(data, text) : { comics: [], series: [], authors: [] };
  type Item = { text: string; note: string; href: string; cover?: Comic };
  const volumes = (key: string) => data.filter((c) => c.series_key === key).sort((a, b) => a.position - b.position);
  const groups: [string, Item[]][] = [
    [kindsOf(found.comics.slice(0, 5)), found.comics.slice(0, 5).map((c) => ({ text: c.title, note: condition(c) || c.authors.join(", "), href: to("comic", c.id), cover: c }))],
    [t("Series", { count: 2 }), found.series.slice(0, 5).map((s) => {
      const all = volumes(s.key);
      return { text: s.name, note: t("{{count}} volumes", { count: all.length }), href: to("series", s.key), cover: all[0] };
    })],
    [t("Authors"), found.authors.slice(0, 5).map((a) => ({ text: a, note: called(data.filter((c) => c.authors.includes(a))), href: to("authors", a) }))],
  ];
  const all = groups.flatMap(([, items]) => items);
  const go = (href: string) => {
    setOpen(false);
    setText("");
    setChosen(-1);
    location.hash = href;
  };

  useEffect(() => {
    const outside = (e: Event) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    addEventListener("pointerdown", outside);
    addEventListener("focusin", outside);
    return () => { removeEventListener("pointerdown", outside); removeEventListener("focusin", outside); };
  }, []);

  const key = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      if (all.length) setChosen((n) => (n < 0 && step < 0 ? all.length - 1 : (n + step + all.length) % all.length));
    } else if (e.key === "Enter" && text.trim()) {
      e.preventDefault();
      go(all[chosen]?.href ?? to("library", "search", text.trim()));
      (e.target as HTMLElement).blur();
    } else if (e.key === "Escape") setOpen(false);
  };
  const listing = open && !!text.trim();
  return (
    <div class="search" ref={box}>
      <input type="search" placeholder={t("Search titles, series, authors")} aria-label={t("Search")} value={text} role="combobox" list={undefined}
        aria-expanded={listing} aria-controls="found" aria-autocomplete="list" autocomplete="off"
        aria-activedescendant={listing && chosen >= 0 ? `found-${chosen}` : undefined} onKeyDown={key} onFocus={() => { want(true); setOpen(true); }}
        onInput={(e) => { setText(e.currentTarget.value); setChosen(-1); setOpen(true); }} />
      {listing && (
        <div id="found" role="listbox" aria-label={t("Results")}>
          {!all.length && <p>{list ? t("Nothing found") : error || t("Loading")}</p>}
          {groups.map(([name, items]) => !!items.length && (
            <div role="group" aria-label={name} key={name}>
              <p>{name}</p>
              {items.map((item) => {
                const n = all.indexOf(item);
                return (
                  <a key={item.href} id={`found-${n}`} role="option" aria-selected={n === chosen} href={item.href} tabIndex={-1}
                    onClick={(e) => { e.preventDefault(); go(item.href); }}>
                    {item.cover && <Picture holds src={coverUrl(item.cover, 200)} />}
                    <span>{item.text}{item.note && <small>{item.note}</small>}</span>
                  </a>
                );
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Switcher({ place, section }: { place: string; section: string }) {
  const { me, library, pick, locked } = useMe();
  if (!me.libraries.length || place === "edit") return null;     // what is edited belongs to one library
  const mark = <Icon path={PLACES[1][2]} />;
  if (me.libraries.length === 1) return <span class="shelf-pick" title={t("Library")}>{mark}<span>{me.libraries[0]!.name}</span></span>;
  return (
    <label class="shelf-pick">{mark}<select aria-label={t("Library")} value={library} disabled={locked} title={locked ? t("Comics are being uploaded to this library") : undefined} onChange={(e) => {
      pick(e.currentTarget.value);
      // Settings are the same for every library, and a form may be half filled. Uploads go to the one just chosen
      if (place === "settings" || place === "upload") return;
      // One series, author or comic may not be in the other library
      if (place === "collections" && section === "new") return;
      location.hash = ["library", "series", "collections", "authors", "bookmarks", "stats"].includes(place) ? to(place) : "#/";
    }}>
      {me.libraries.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
    </select><svg class="arrow" viewBox="0 0 12 8" aria-hidden="true"><path d="M1 1.5l5 5 5-5" /></svg></label>
  );
}

/** At the top right, as in Audiobookshelf. */
function Tools({ place, section }: { place: string; section: string }) {
  const { me } = useMe(), account = place === "settings" && section === "account";
  const link = (key: string, name: string, path: string, on: boolean, text?: string) => (
    <a class={`you-${key}`} href={key === "account" ? "#/settings/account" : to(key)} aria-label={text ? t("{{place}} of {{name}}", { place: name, name: text }) : name} title={name} aria-current={on ? "page" : undefined}>{text && <span>{text}</span>}<Icon path={path} /></a>
  );
  return (
    <nav class="you" aria-label={t("You and this server")}>
      {link("stats", t("Stats"), STATS, place === "stats")}
      {(me.upload || me.admin) && link("upload", t("Upload"), UPLOAD, place === "upload")}
      {link("settings", t("Settings"), GEAR, place === "settings" && !account)}
      {link("account", t("Account"), PERSON, account, me.name)}
    </nav>
  );
}

const RELEASES = "https://github.com/rgathub/panelglide/releases";
/** The version of the server, and for the admin the release that is newer. Each leads to its page on GitHub. */
export function Version() {
  const { me: { version, update } } = useMe();
  if (!version) return null;      // kept on this device by an older one
  return (
    <p class="version">
      <a href={`${RELEASES}/tag/v${version}`} target="_blank" rel="noreferrer" aria-label={t("Version {{version}}, on GitHub", { version })}>v{version}</a>
      {update && <a class="newer" href={update.url} target="_blank" rel="noreferrer" title={t("Version {{version}} is out", { version: update.version })} aria-label={t("Update: version {{version}} is out, on GitHub", { version: update.version })}>{t("Update")}</a>}
    </p>
  );
}

export function Frame({ place, section, children }: { place: string; section: string; children: ComponentChildren }) {
  const here = place === "comic" || place === "edit" ? "library" : place;
  return (
    <>
      <header class="top">
        <a class="brand" href="#/" aria-label={t("PanelGlide, home")}><img src={icon} alt="" /><b>PanelGlide</b></a>
        <Switcher place={place} section={section} />
        <Search />
        <Tools place={place} section={section} />
      </header>
      <nav class="rail" aria-label={t("Main")}>
        {PLACES.map(([key, name, path]) => (
          <a key={key} class={key} href={to(key)} title={name} aria-current={here === key || (key === "more" && UNDER_MORE.includes(here)) ? "page" : undefined}><Icon path={path} />{name}</a>
        ))}
        <Version />
      </nav>
      <main>{children}</main>
    </>
  );
}

export function SignIn() {
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const name = useRef<HTMLInputElement>(null), field = useRef<HTMLInputElement>(null), form = useRef<HTMLFormElement>(null);
  // As it is drawn, before anyone can type: later it could move what they type into the other box
  useLayoutEffect(() => {
    if (!form.current?.contains(document.activeElement)) (settings.name ? field : name).current?.focus();
  }, []);
  const submit = async (e: Event) => {
    e.preventDefault();
    setBusy(true);
    try {
      await signIn(name.current!.value, field.current!.value);
    } catch (x) {
      setError((x as Error).message);
      setBusy(false);
      field.current?.select();      // so that typing replaces it
    }
  };
  return (
    <div class="sign-in" role="dialog" aria-modal="true" aria-label={t("Sign in")}>
      <form ref={form} onSubmit={submit}>
        <h1><img src={icon} alt="" />{" "}PanelGlide</h1>
        <label>{t("Name")}<input ref={name} name="username" autocomplete="username" autocapitalize="none" defaultValue={settings.name} required /></label>
        <label>{t("Password")}<input ref={field} type="password" name="password" autocomplete="current-password" required /></label>
        <button class="button main" disabled={busy}>{t("Sign in")}</button>
        <p role="alert">{error}</p>
      </form>
    </div>
  );
}

/** A new password, typed twice: nobody can look it up later. */
export function PasswordForm({ name, forced, onDone }: { name: string; forced?: boolean; onDone: () => unknown }) {
  const [problem, setProblem] = useState(""), form = useRef<HTMLFormElement>(null);
  const submit = async (e: Event) => {
    e.preventDefault();
    const given = new FormData(form.current!), password = given.get("password");
    if (password !== given.get("again")) return setProblem(t("The two new passwords are not the same"));
    try {
      await api("me/password", { method: "PUT", body: { old: given.get("old") ?? "", password } });
      form.current?.reset();
      setProblem("");
      onDone();
    } catch (x) {
      setProblem((x as Error).message);
    }
  };
  return (
    <form ref={form} class="password" onSubmit={submit}>
      <input name="username" autocomplete="username" value={name} readOnly hidden />
      {!forced && <label>{t("Current password")}<input class="field" type="password" name="old" autocomplete="current-password" required /></label>}
      <label>{t("New password")}<input ref={(el) => { if (el && forced && !el.dataset.met) { el.dataset.met = "1"; el.focus(); } }} class="field" type="password" name="password" autocomplete="new-password" minLength={8} required /></label>
      <label>{t("New password again")}<input class="field" type="password" name="again" autocomplete="new-password" required /></label>
      <button class={forced ? "button main" : "button"}>{forced ? t("Save and start") : t("Change password")}</button>
      <p class="problem" role="alert">{problem}</p>
    </form>
  );
}

export const FirstPassword = ({ name, onDone }: { name: string; onDone: () => unknown }) => (
  <div class="sign-in">
    <div>
      <h1><img src={icon} alt="" />{" "}PanelGlide</h1>
      <h2>{t("Choose a new password")}</h2>
      <p>{t("This password was only for signing in once. PanelGlide opens when you have chosen your own.")}</p>
      <PasswordForm name={name} forced onDone={onDone} />
    </div>
  </div>
);
