/** Users, tags and libraries: for admins only. */
import { t } from "../i18n";
import { AGES, ageName } from "../ages";
import { useEffect, useRef, useState } from "preact/hooks";
import { api, Refused, useLoad } from "../api";
import { Asking, Choose, focused, NameForm, Notice, useReturn, Unready } from "../cards";
import { heard } from "../heard";
import { countNames } from "../library";
import { useComics, useMe } from "../me";
import { replace, to, useScroll } from "../route";
import { Say } from "../say";
import { size } from "../time";
import type { Genres, LeftOut, Libraries, Me, Seen, Tag, User } from "../types";
import { ImportPanels } from "./panels";
import { createTag } from "./tags";
import { Doom, MOST, type Refusal } from "./trash";

/** What went wrong, with an end. */
export const sentence = (s: string) => (/[.?!。？！]$/.test(s) ? s : `${s}.`);
const some = (count: number, one: "comic" | "title" = "comic") => (one === "title" ? t("{{count}} titles", { count }) : t("{{count}} comics", { count }));

/** "Sees only Kids, up to 10+: 3 comics" */
const sees = (u: User, tags: Tag[]) => {
  const names = tags.filter((item) => u.tags.includes(item.id)).map((item) => item.name).join(", ") || t("chosen tags, none chosen yet");
  const age = u.age_limit === null ? null : ageName(u.age_limit), comics = some(u.comics);
  if (u.tag_access === "all") return age === null ? t("Sees all comics: {{comics}}", { comics }) : t("Sees all comics, up to {{age}}: {{comics}}", { age, comics });
  if (u.tag_access === "only") return age === null ? t("Sees only {{names}}: {{comics}}", { names, comics }) : t("Sees only {{names}}, up to {{age}}: {{comics}}", { names, age, comics });
  return age === null ? t("Sees all except {{names}}: {{comics}}", { names, comics }) : t("Sees all except {{names}}, up to {{age}}: {{comics}}", { names, age, comics });
};

/** Only the main admin changes the other ones. */
const mayChange = (me: Me, u: User) => me.id === "admin" || !u.admin;

export function Users() {
  const { data, error } = useLoad<User[]>("users"), { data: tags = [] } = useLoad<Tag[]>("tags"), { me } = useMe();
  useScroll(!!data);
  if (!data) return <Unready title={t("The users did not load")} error={error} />;
  const others = data.filter((u) => u.id !== "admin");
  return (
    <div class="settings">
      <h1>{t("Users")}</h1>
      <section>
        <p>{t("Everyone signs in with their own name, and has their own places, collections and reading time.")}</p>
        <ul class="rows">
          <li><span>{data.find((u) => u.id === "admin")?.name}<small>{t("Main admin, sees everything")}</small></span></li>
          {others.map((u) => (
            <li key={u.id}>
              <span>{mayChange(me, u) ? <a href={to("settings", "users", u.id)}>{u.name}</a> : u.name}
                <small>{u.disabled ? t("Cannot sign in") : u.admin ? t("Admin, sees everything") : sees(u, tags)}</small></span>
              {mayChange(me, u) && <a class="button" href={to("settings", "users", u.id)} aria-label={t("Change {{name}}", { name: u.name })}>{t("Change")}</a>}
            </li>
          ))}
        </ul>
        <div class="actions"><a class="button main" href={to("settings", "users", "new")}>{t("Add a user")}</a></div>
      </section>
    </div>
  );
}

const NEW: User = { id: "", name: "", admin: false, disabled: false, fix: false, edit: false, upload: false, download: false, share: false, watch: false, all_libraries: true, libraries: [], tag_access: "only", tags: [], comics: 0, age_limit: null, unrated: false, without_rating: 0 };
const HINTS = {
  all: t("Everything in their libraries, and every comic added later."),
  only: t("Comics with at least one of the tags below. Anything without one stays hidden, also new comics. Best for a child."),
  except: t("Everything but comics with one of the tags below. A new comic is shown until you tag it."),
};

export function OneUser({ id }: { id: string }) {
  const isNew = id === "new";
  const { data: users, error, fresh, reload } = useLoad<User[]>("users");
  const { data: tags } = useLoad<Tag[]>("tags"), { data: folders } = useLoad<Libraries>("libraries"), { me } = useMe();
  useScroll(fresh && !!tags && !!folders);
  const saved = isNew ? NEW : users?.find((u) => u.id === id);
  if (!users || !fresh || !tags || !folders) return <Unready title={t("The user did not load")} error={error} />;
  if (!saved || id === "admin") return <Notice title={t("There is no such user")}><a class="button" href="#/settings/users">{t("All users")}</a></Notice>;
  if (!mayChange(me, saved)) return <Notice title={saved.name}><p>{t("Only the main admin can change another admin.")}</p><a class="button" href="#/settings/users">{t("All users")}</a></Notice>;
  return <UserForm key={id} main={me.id === "admin"} saved={saved} isNew={isNew} tags={tags} libraries={folders.libraries} reload={reload} />;
}

/** The user just added, whose page says so once. */
let added = "";

type Listed = { id: string; name: string };
const Boxes = ({ label, list, chosen, onChoose }: { label: string; list: Listed[]; chosen: string[]; onChoose: (ids: string[]) => void }) => (
  <fieldset class="boxes" aria-label={label}>
    {list.map((one) => (
      <label key={one.id}>
        <input type="checkbox" checked={chosen.includes(one.id)}
          onChange={(e) => onChoose(e.currentTarget.checked ? [...chosen, one.id] : chosen.filter((c) => c !== one.id))} />
        {one.name}
      </label>
    ))}
  </fieldset>
);

function UserForm({ main, saved, isNew, tags, libraries, reload }:
  { /** Whether the main admin asks. */ main: boolean; saved: User; isNew: boolean; tags: Tag[]; libraries: Libraries["libraries"]; reload: () => Promise<void> }) {
  const [fresh] = useState(() => { const it = !!added && added === saved.id; added = ""; return it; });
  const [u, setUser] = useState(saved), [password, setPassword] = useState("");
  const [problem, setProblem] = useState(""), [note, setNote] = useState(""), [taken, setTaken] = useState(false);     // the name is another one's
  const change = (next: Partial<User>) => { setUser({ ...u, ...next }); setNote(""); };
  const submit = async (e: Event) => {
    e.preventDefault();
    const { name, disabled, fix, edit, upload, download, share, watch, all_libraries, tag_access, unrated } = u;
    const body = { ...(main && { admin: u.admin }), name, disabled, fix, edit, upload, download, share, watch, all_libraries, tag_access, unrated, age_limit: u.age_limit ?? "none", tags: u.tags, libraries: u.libraries, ...(password && { password }) };
    try {
      if (isNew) {
        const made = await api<{ id: string }>("users", { method: "POST", body });
        await reload();
        added = made.id;
        return replace(to("settings", "users", made.id));
      }
      await api(`users/${saved.id}`, { method: "PUT", body });
      await reload();
      setPassword("");
      setProblem("");
      setTaken(false);
      setNote(t("Saved"));
    } catch (x) {
      setProblem((x as Error).message);
      setTaken(x instanceof Refused && x.status === 409);
    }
  };
  return (
    <div class="settings">
      <a class="back" href="#/settings/users">{t("Users")}</a>
      <h1>{isNew ? t("Add a user") : saved.name}</h1>
      {fresh && <p role="status">{t("Added. {{name}} can sign in now, with the password you typed.", { name: saved.name })}</p>}
      <form class="profile" onSubmit={submit}>
        <section>
          <label>{t("Name")}<input class="field" value={u.name} maxLength={100} required autocomplete="off" onInput={(e) => change({ name: e.currentTarget.value })} /></label>
          {taken && <p class="problem" role="alert">{problem}</p>}
          <label>{isNew ? t("Password") : t("New password")}
            <input class="field" type="password" value={password} minLength={8} required={isNew} autocomplete="new-password"
              onInput={(e) => { setPassword(e.currentTarget.value); setNote(""); }} /></label>
          <p><small>{isNew ? t("At least 8 characters. They can change it in their settings.") : t("Leave this empty to keep the password they have. A new one signs them out everywhere.")}</small></p>
        </section>
        {main && (
          <section class="boxes">
            <h2>{t("Admin")}</h2>
            <label><input type="checkbox" checked={u.admin} onChange={(e) => change({ admin: e.currentTarget.checked })} />{t("Is an admin too")}</label>
            <p><small>{t("An admin sees all titles, and can do all that you can: change settings, delete titles and manage users. Only you can make or change another admin.")}</small></p>
          </section>
        )}
        {!u.admin && <><section>
          <h2>{t("Comics")}</h2>
          <Choose label={t("Comics they see")} value={u.tag_access} onChange={(tag_access) => change({ tag_access })}
            choices={{ only: t("Only these tags"), except: t("All except these tags"), all: t("All comics") }} />
          <p>{HINTS[u.tag_access]}</p>
          {u.tag_access !== "all" && (tags.length ? <Boxes label={t("Tags")} list={tags} chosen={u.tags} onChoose={(next) => change({ tags: next })} />
            : <p><Say text="There are no tags yet. Make them under <a>Tags</a>, or with Select in the library." a={(inside: string) => <a href="#/settings/tags">{inside}</a>} /></p>)}
          {u.tag_access === "only" && !u.tags.length && <p class="problem">{t("No tag is chosen, so they see nothing yet.")}</p>}
        </section>
        <section>
          <h2>{t("Age")}</h2>
          <label>{t("Age limit")}<select class="field" value={u.age_limit ?? ""} onChange={(e) => change({ age_limit: e.currentTarget.value === "" ? null : Number(e.currentTarget.value) })}>
              <option value="">{t("No limit")}</option>
              {AGES.filter(([age]) => age < 18).map(([age, name]) => <option key={age} value={age}>{name}</option>)}
            </select></label>
          {u.age_limit !== null && (
            <>
              <p>{u.age_limit ? t("Of the comics above, they see only those rated {{age}} or younger. Rate comics where you tag them.", { age: ageName(u.age_limit) })
                : t("Of the comics above, they see only those rated Everyone. Rate comics where you tag them.")}</p>
              <div class="boxes"><label><input type="checkbox" checked={u.unrated} onChange={(e) => change({ unrated: e.currentTarget.checked })} />{t("Also show comics without a rating")}</label></div>
              {u.unrated && <p class="problem">{t("They also see new comics, whatever is in them, until you rate those.")}</p>}
            </>
          )}
        </section>
        {(libraries.length > 1 || !u.all_libraries) && (
          <section>
            <h2>{t("Libraries")}</h2>
            <Choose label={t("Libraries they see")} value={u.all_libraries ? "all" : "some"} choices={{ all: t("All libraries"), some: t("Only these") }}
              onChange={(which) => change({ all_libraries: which === "all" })} />
            {!u.all_libraries && <Boxes label={t("Libraries")} list={libraries} chosen={u.libraries} onChoose={(next) => change({ libraries: next })} />}
          </section>
        )}
        </>}
        {(!u.admin || !isNew) && <section class="boxes">
          <h2>{t("Rights")}</h2>
          {!u.admin && <><label><input type="checkbox" checked={u.fix} onChange={(e) => change({ fix: e.currentTarget.checked })} />{t("May find a comic’s panels again, fix them, and set the reading direction, for everyone")}</label>
          <label><input type="checkbox" checked={u.edit} onChange={(e) => change({ edit: e.currentTarget.checked })} />{t("May edit details, for everyone")}</label>
          <label><input type="checkbox" checked={u.upload} onChange={(e) => change({ upload: e.currentTarget.checked })} />{t("May upload comics, to the libraries they see")}</label>
          <label><input type="checkbox" checked={u.download} onChange={(e) => change({ download: e.currentTarget.checked })} />{t("May download comics they see, as files")}</label>
          <label><input type="checkbox" checked={u.share} onChange={(e) => change({ share: e.currentTarget.checked })} />{t("May share collections with everyone. Others see only the titles in them that they may see")}</label>
          <label><input type="checkbox" checked={u.watch} onChange={(e) => change({ watch: e.currentTarget.checked })} />{t("May see scan progress, of the libraries they see")}</label></>}
          {!isNew && <label><input type="checkbox" checked={!u.disabled} onChange={(e) => change({ disabled: !e.currentTarget.checked })} />{t("May sign in")}</label>}
        </section>}
        <div class="actions">
          <button class="button main">{isNew ? t("Add user") : t("Save")}</button>
          <p role="status">{note}</p>
        </div>
        {problem && !taken && <p class="problem" role="alert">{problem}</p>}
      </form>
      {!isNew && <Seen key={JSON.stringify(saved)} user={saved} />}
      {!isNew && (
        <section>
          <Asking button={t("Delete user")} sure={t("Delete {{name}}", { name: saved.name })} onYes={async () => {
            await api(`users/${saved.id}`, { method: "DELETE" });
            replace("#/settings/users");
          }}>{t("This also deletes their places, reading time and collections. It cannot be undone.")}</Asking>
        </section>
      )}
    </div>
  );
}

function Seen({ user }: { user: User }) {
  const { data } = useLoad<{ id: string; title: string }[]>(`users/${user.id}/comics`);
  if (!data) return null;
  return (
    <section>
      <details class="seen">
        <summary>{t("{{name}} can see {{comics}}", { name: user.name, comics: some(data.length) })}</summary>
        <ul>{data.map((c) => <li key={c.id}><a href={to("comic", c.id)}>{c.title}</a></li>)}</ul>
      </details>
      {!!user.without_rating && <p>{t("{{count}} more are hidden because they have no rating.", { count: user.without_rating })}</p>}
    </section>
  );
}

/** A name with its own form to change it. */
function Renamed({ name, onName }: { name: string; onName: (name: string) => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  if (!open) return <button class="button" aria-label={t("Rename {{name}}", { name })} onClick={() => setOpen(true)}>{t("Rename")}</button>;
  return (
    <>
      <NameForm label={t("Name")} name={name} button={t("Save")} onName={async (next) => { await onName(next); setOpen(false); }} />
      <button class="button" onClick={() => setOpen(false)}>{t("Cancel")}</button>
    </>
  );
}

/** A genre or a tag of the files, to give it another name or leave it out. Says first when it becomes one with another. */
function GenreRow({ kind, name, n, one, all, both, onChange }: { kind: "genre" | "label"; name: string; /** What it is on. */ one: "comic" | "title"; n: number; all: string[]; /** There is a genre and a tag with this name, and they change together. */ both: boolean; onChange: () => Promise<unknown> }) {
  const [open, setOpen] = useState(false), [into, setInto] = useState(""), [problem, setProblem] = useState("");
  const field = useRef<HTMLInputElement>(null), opener = useReturn(open);
  const close = () => { setOpen(false); setInto(""); setProblem(""); };
  const put = async (next: string) => {
    await api("genres", { method: "PUT", body: { genre: name, name: next } });
    await onChange();
  };
  const save = async (next: string) => {
    try {
      await put(next);
      close();
    } catch (e) {
      setInto("");
      setProblem((e as Error).message);
    }
  };
  return (
    <li>
      <span><a href={to("library", kind, name)}>{name}</a><small>{some(n, one)}</small></span>
      <div>
        {!open ? <button type="button" class="button" ref={opener} aria-label={t("Rename {{name}}", { name })} onClick={() => setOpen(true)}>{t("Rename")}</button> : into ? (
          <div class="asking">
            <span>{t("There is already {{name}}. The two become one.", { name: into })}</span>
            <button type="button" class="button" onClick={() => save(into)}>{t("Merge into {{name}}", { name: into })}</button>
            <button type="button" class="button" ref={focused} onClick={() => setInto("")}>{t("Cancel")}</button>
          </div>
        ) : (
          <form onSubmit={(e) => {
            e.preventDefault();
            const next = field.current!.value.trim().replace(/\s+/g, " "), same = all.find((g) => g !== name && g.toLowerCase() === next.toLowerCase());
            if (!next || next === name) return close();
            if (same && next.toLowerCase() !== name.toLowerCase()) return setInto(same);
            void save(next);
          }}>
            <input ref={(el) => { if (el && !field.current) el.focus(); field.current = el; }} class="field" aria-label={t("New name for {{name}}", { name })} list="all-genres" defaultValue={name} maxLength={100} required />
            <button class="button">{t("Save")}</button>
            <button type="button" class="button" onClick={close}>{t("Cancel")}</button>
            {both && <p>{t("There is a genre and a tag with this name. Both change.")}</p>}
            {problem && <p class="problem" role="alert">{problem}</p>}
          </form>
        )}
        {!open && <Asking button={t("Remove")} what={t("Remove {{name}}", { name })} sure={t("Remove {{name}}", { name })} onYes={() => put("")}>
          {both && `${t("There is a genre and a tag with this name. Both change.")} `}
          {one === "title" ? t("It is taken off all titles, also ones added later. You can undo it here.") : t("It is taken off all comics, also ones added later. You can undo it here.")}
        </Asking>}
      </div>
    </li>
  );
}

export function Tags() {
  const { data, error, reload } = useLoad<Tag[]>("tags"), { data: comics, error: unread, reload: again } = useComics(), { me, library } = useMe();
  const { data: known, reload: recount } = useLoad<Genres>("genres"), [undoing, setUndoing] = useState("");
  const changed = () => Promise.all([again(), recount()]), one = comics?.some((c) => c.kind === "book") ? "title" : "comic";
  const parts = [["genre", t("Genres"), countNames(comics ?? [], "genres")], ["label", t("From your files"), countNames(comics ?? [], "labels")]] as const, where = me.libraries.find((l) => l.id === library)?.name;
  useScroll(!!data && !!(comics || unread));
  if (!data) return <Unready title={t("The tags did not load")} error={error} />;
  return (
    <div class="settings">
      <h1>{t("Tags")}</h1>
      <section>
        <p>{t("Your own tags decide which comics a user sees. Only admins see them. Put them on a title from its own page or that of its series, or with Select in the library.")}</p>
        <NameForm label={t("New tag")} button={t("Create")} onName={async (name) => { await createTag(name); await reload(); }} />
        <ul class="rows">
          {data.map((item) => (
            <li key={item.id}>
              <span><a href={to("library", "tag", item.id)}>{item.name}</a>
                <small>{item.users.length ? t("{{comics}}, decides what {{names}} can see", { comics: some(item.comics, one), names: item.users.join(", ") }) : some(item.comics, one)}</small></span>
              <div>
                <Renamed name={item.name} onName={async (name) => { await api(`tags/${item.id}`, { method: "PUT", body: { name } }); await reload(); }} />
                <Asking button={t("Delete")} what={t("Delete {{name}}", { name: item.name })} sure={t("Delete {{name}}", { name: item.name })} onYes={async () => { await api(`tags/${item.id}`, { method: "DELETE" }); await reload(); }}>
                  {item.users.length ? `${t("This changes what {{names}} can see.", { names: item.users.join(", ") })} ` : ""}
                  {one === "title" ? t("It is taken off {{count}} titles.", { count: item.comics }) : t("It is taken off {{count}} comics.", { count: item.comics })}
                </Asking>
              </div>
            </li>
          ))}
        </ul>
      </section>
      <datalist id="all-genres">{known?.genres.map((g) => <option key={g} value={g} />)}</datalist>
      {unread && !comics && <p class="problem" role="alert">{t("The genres and tags of the files did not load: {{error}}", { error: unread })}</p>}
      {[...parts].reverse().map(([kind, heading, names]) => !!names.length && (
        <section key={kind} aria-labelledby={`from-${kind}`}>
          <h2 id={`from-${kind}`}>{heading}</h2>
          <p>{kind === "genre" ? t("Genres come from the ComicInfo.xml in a comic, from Match, or from you.") : t("These tags come from Calibre and from the files themselves.")} {where && t("Listed are those in {{library}}.", { library: where })} {t("They never decide what a user sees. A new name counts in every library, also for what is added later. Your files stay as they are.")}</p>
          <ul class="rows">
            {names.map(([name, n]) => <GenreRow key={name} kind={kind} one={one} name={name} n={n} all={known?.genres ?? []} both={!!known?.both.includes(name)} onChange={changed} />)}
          </ul>
        </section>
      ))}
      {!!(known?.changed.length || undoing) && (
        <section aria-labelledby="changed-genres">
          <h2 id="changed-genres">{t("Changed genres and tags")}</h2>
          <p>{t("Undo brings back what the files say, once they are scanned. What was typed by hand stays as it is now.")}</p>
          <ul class="rows">
            {known?.changed.map(({ genre, name }) => (
              <li key={genre}>
                <span>{genre}<small>{name ? t("Shown as {{name}}", { name }) : t("Left out")}</small></span>
                <div><button type="button" class="button" aria-label={t("Undo {{name}}", { name: genre })} onClick={async () => {
                  try {
                    await api("genres/undo", { method: "POST", body: { genre } });
                    setUndoing(t("{{genre}} comes back as the files are scanned.", { genre }));
                  } catch (e) {
                    setUndoing((e as Error).message);
                  }
                  await changed();
                }}>{t("Undo")}</button></div>
              </li>
            ))}
          </ul>
          <p role="status">{undoing}</p>
        </section>
      )}
    </div>
  );
}

const OFTEN: [number, string][] = [[1, t("Every hour")], [6, t("Every 6 hours")], [12, t("Every 12 hours")], [24, t("Once a day")], [168, t("Once a week")], [0, t("Never")]];

/** `asked` is the library that a link led to. */
export function LibrariesPage({ asked = "" }: { asked?: string }) {
  const { data, error, reload } = useLoad<Libraries>("libraries"), { refresh, pick } = useMe();
  const update = () => Promise.all([reload(), refresh()]);
  useScroll(!!data);
  // A library just added fills up while it is scanned
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const again = () => { timer = setTimeout(async () => { if (!document.hidden) await reload(); if (timer) again(); }, 5000); };
    again();
    return () => { clearTimeout(timer); timer = undefined!; };
  }, []);
  const largest = useRef<HTMLInputElement>(null), [saved, setSaved] = useState("");
  const row = useRef<HTMLLIElement>(null), [problem, setProblem] = useState(""), [asking, setAsking] = useState<string[]>([]);        // those one had scanned here
  useEffect(() => {
    if (!data || !row.current) return;
    row.current.scrollIntoView({ block: "center" });
    row.current.focus({ preventScroll: true });
  }, [asked, !data]);
  const look = async (id: string, panels = true) => {
    try {
      await api(`libraries/${id}/scan${panels ? "" : "?panels=false"}`, { method: "POST" });
      setProblem("");
      await reload();
      return setAsking((all) => [...all.filter((a) => a !== id), id]);        // it is going by now
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  const choose = async (path: string, body: object) => {
    setSaved("");
    try {
      await api(path, { method: "PUT", body });
      setSaved(path);
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  const chapters = async (id: string, find: boolean) => {
    try {
      await api(`libraries/${id}/contents`, { method: find ? "POST" : "DELETE" });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  if (!data) return <Unready title={t("The libraries did not load")} error={error} />;
  return (
    <div class="settings">
      <h1>{t("Libraries")}</h1>
      {problem && <p class="problem" role="alert">{problem}</p>}
      <section>
        <ul class="rows">
          {data.libraries.map((l) => (
            <li key={l.id} tabIndex={-1} {...(l.id === asked ? { ref: row, class: "asked" } : {})}>
              <span>{l.name}<small>{[l.folder.toLowerCase() !== l.name.toLowerCase() && t("Folder {{folder}}", { folder: l.folder }), (l.comics || !l.books) && some(l.comics), !!l.books && t("{{count}} books", { count: l.books }),
                l.upload && t("takes uploads"), !!l.skipped && t("{{count}} folders skipped", { count: l.skipped })].filter(Boolean).join(", ")}</small>
                {!!l.missing && <small><a href="#/library/show/missing" onClick={() => pick(l.id)}>{t("{{count}} comics missing", { count: l.missing })}</a></small>}{l.error && !l.scanning && <small class="problem">{sentence(heard(l.error))}</small>}<small aria-live="polite">{l.in_line ? t("Waiting for another library.") : l.scanning ? t("Looking for new, changed and moved files.") : asking.includes(l.id) && !l.error && !error && t("Rescanned. New and changed files are in.")}</small>
                {l.chapters && <small role="status">{!l.chapters.active ? t("Chapters found in {{count}} books", { count: l.chapters.made })
                  : l.chapters.made ? t("Looking for chapters: {{done}} of {{count}} books, found in {{made}}", { done: l.chapters.done, count: l.chapters.of, made: l.chapters.made })
                  : t("Looking for chapters: {{done}} of {{count}} books", { done: l.chapters.done, count: l.chapters.of })}</small>}</span>
              <div>
                <button type="button" class={l.error && !l.scanning ? "button main" : "button"} aria-label={t("Rescan {{name}}", { name: l.name })} title={t("Looks for new, changed and moved files, and reads their details again. Where the panel finder is on, it also finds the panels again of comics that another finder did, or one from before version 1.4")} disabled={l.scanning} onClick={(e) => { e.currentTarget.closest("li")!.focus({ preventScroll: true }); void look(l.id); }}>{l.in_line ? t("Waiting") : l.scanning ? t("Scanning") : t("Rescan")}</button>
                {l.finding && <button type="button" class="button" aria-label={t("Rescan {{name}} without finding panels", { name: l.name })} title={t("Looks for files and details only. The panels of new and changed comics wait until you press Rescan, or Find panels on the page of one")} disabled={l.scanning} onClick={(e) => { e.currentTarget.closest("li")!.focus({ preventScroll: true }); void look(l.id, false); }}>{t("Rescan without panels")}</button>}
                {!!l.books && <button type="button" class="button" aria-label={l.chapters?.active ? t("Stop finding chapters in {{name}}", { name: l.name }) : t("Find chapters in {{name}}", { name: l.name })} onClick={() => chapters(l.id, !l.chapters?.active)}>{l.chapters?.active ? t("Stop") : t("Find chapters")}</button>}
                {!!l.comics && <a class="button" href={`/api/libraries/${encodeURIComponent(l.id)}/panels/file`} download aria-label={t("Export the panels of {{name}}", { name: l.name })} title={t("As a file for another PanelGlide with the same comics")}>{t("Export panels")}</a>}
                <Renamed name={l.name} onName={async (name) => { await api(`libraries/${l.id}`, { method: "PUT", body: { name } }); await update(); }} />
                <Asking button={t("Remove")} what={t("Remove {{name}}", { name: l.name })} sure={t("Remove {{name}}", { name: l.name })} onYes={async () => { await api(`libraries/${l.id}`, { method: "DELETE" }); await update(); }}>{t("This hides its comics for everyone. The files stay, and so does what was read: adding the folder again brings it back. Who may see it is then to be chosen again.")}</Asking>
              </div>
              {!!l.columns.length && <Columns library={l} onChange={reload} />}
              {!!l.left_out && <LeftOutOf library={l} onChange={reload} />}
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>{t("Scans")}</h2>
        <p>{t("A scan finds new, changed and moved files, and reads changed details. Every library is also scanned when PanelGlide starts, and when you press Rescan.")}</p>
        <label class="often">{t("Scan all libraries")}<select class="field" value={data.scan_hours} onChange={(e) => choose("scan", { hours: Number(e.currentTarget.value) })}>
            {OFTEN.map(([hours, name]) => <option key={hours} value={hours}>{name}</option>)}
          </select></label>
      </section>
      <section>
        <h2>{t("Very large pages")}</h2>
        <p>{t("Larger pages are not read. Choose more for large books that were scanned at a high resolution: 1000 megapixels are one gigapixel. Opening a page takes 7 to 12 MB of the server's memory for each megapixel, so up to 1.2 GB for 100 and 12 GB for 1000. With too little memory the server can stop. Afterwards, press Find panels again, or Find columns again for a magazine, on the page of a title that had pages it could not read.")}</p>
        <form class="often" onSubmit={(e) => { e.preventDefault(); void choose("largest-page", { megapixels: Number(largest.current!.value) }); }}>
          <label class="often">{t("Largest page, in megapixels")}<input ref={largest} class="field" type="number" min={10} max={10000} step={1} required defaultValue={String(data.largest_page)} /></label>
          <button class="button main">{t("Save")}</button>
          <span role="status">{saved === "largest-page" && t("Saved")}</span>
        </form>
      </section>
      <AddLibrary data={data} onAdded={update} />
      <section>
        <h2>{t("Panels from another PanelGlide")}</h2>
        <p>{t("If another PanelGlide has the same comics, its panels and corrections can be used here, so they need not be found again. Comics are recognized by their pages, whatever the files are called. You see what is imported before anything is saved.")}</p>
        <ImportPanels onDone={() => void update()} />
      </section>
      <section>
        <h2>{t("EPUB files")}</h2>
        <p>{t("An EPUB can be a comic or a book. PanelGlide looks inside: one that is nearly all pictures is a comic, and gets its panels found like any other. The rest are books, and open as text. If one is taken for the wrong kind, change it in Edit details. Only files that cannot be opened are left out, and an EPUB of a comic that is there as CBZ or CBR too.")}</p>
        <p>{t("Find chapters looks through the books that have no contents table, or one with at most two entries, and makes one from their headings. The files stay as they are. A table that is wrong can be removed on the page of the book, or in the reader under Contents.")}</p>
      </section>
      <section>
        <h2>{t("Skipping a folder")}</h2>
        <p>{t("Put a file named .ignore in a folder inside a library, and the next scan leaves out that folder with all that is in it. Take the file away to bring its comics back, with what was read.")}</p>
      </section>
      {!data.libraries.some((l) => l.upload) && (
        <section>
          <h2>{t("Uploads")}</h2>
          <p>{t("To add or delete comics from the browser, let the app write to the folder of a library: mount it without :ro, or as Read/Write on Unraid, and start the container again. The app never writes into files that are there, but the admin can then delete titles, which stay in the trash for 30 days.")}</p>
        </section>
      )}
    </div>
  );
}

const SEEN: [Seen, string][] = [["admins", t("Only admins")], ["everyone", t("Everyone")], ["nobody", t("Nobody")]];

/** One's own columns of Calibre, which are filters in the library. */
function Columns({ library: l, onChange }: { library: Libraries["libraries"][number]; onChange: () => Promise<unknown> }) {
  const [problem, setProblem] = useState(""), [done, setDone] = useState("");
  const show = async (name: string, seen: Seen) => {
    try {
      await api(`libraries/${l.id}/columns`, { method: "PUT", body: { name, seen } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await onChange();
  };
  return (
    <details class="columns">
      <summary>{t("Calibre columns ({{columns}})", { columns: l.columns.length })}</summary>
      <p><small>{t("Each is a filter in the library, for those who see it. Choose Nobody to take it out of the filters. It stays in this list.")}</small></p>
      <ul>
        {l.columns.map((c) => (
          <li key={c.name} class={c.seen === "nobody" ? "ignored" : undefined}>
            <span>{c.name} <small>{c.yes === null ? t("on {{count}} titles", { count: c.comics }) : t("yes on {{yes}} of {{count}} titles", { yes: c.yes, count: c.comics })}</small></span>
            <label>{t("Who sees it")}<select class="field" aria-label={t("Who sees {{name}}", { name: c.name })} value={c.seen} onChange={(e) => show(c.name, e.currentTarget.value as Seen)}>
              {SEEN.map(([seen, name]) => <option key={seen} value={seen}>{name}</option>)}
            </select></label>
            {!!c.yes && c.seen !== "nobody" && (
              <Asking button={t("Mark {{count}} as finished", { count: c.yes })} what={t("Mark {{count}} as finished", { count: c.yes })} sure={t("Mark them")} onYes={async () => {
                const { marked } = await api<{ marked: number }>(`libraries/${l.id}/read`, { method: "POST", body: { name: c.name } });
                setDone(t("{{count}} titles marked as finished", { count: marked }));
              }}>{t("For you alone, where {{name}} is yes. What you started, finished or marked as unread here stays as it is.", { name: c.name })}</Asking>
            )}
          </li>
        ))}
      </ul>
      <p role="status">{done}</p>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </details>
  );
}

const REASONS = { locked: t("Copy-protected"), broken: t("Cannot be read"), twin: t("There as CBZ or CBR too") };

/** Delete, for files that are in no list. Says first which files go. */
function DeleteFiles({ library, paths, button, what, onDone }: { library: string; paths: string[]; button: string; what: string; onDone: (refused: Refusal[]) => unknown }) {
  const [open, setOpen] = useState(false), opener = useReturn(open);
  return open ? <Doom files={paths.map((path) => ({ library, path }))} onClose={() => setOpen(false)} onDone={async (refused) => { setOpen(false); await onDone(refused); }} />
    : <button type="button" class="button" ref={opener} aria-label={what} onClick={() => setOpen(true)}>{button}</button>;
}

/** The EPUBs that are not in a library, and why. */
function LeftOutOf({ library: l, onChange }: { library: Libraries["libraries"][number]; onChange: () => Promise<unknown> }) {
  const [open, setOpen] = useState(false), [problem, setProblem] = useState(""), [words, setWords] = useState(""), [found, setFound] = useState<LeftOut | null>(null), [stayed, setStayed] = useState("");
  useEffect(() => {
    if (!open) return;
    let current = true;
    const timer = setTimeout(() => api<LeftOut>(`libraries/${l.id}/left-out?q=${encodeURIComponent(words)}`)
      .then((f) => { if (current) { setFound(f); setProblem(""); } }, (e: Error) => { if (current) setProblem(e.message); }), words ? 250 : 0);
    return () => { current = false; clearTimeout(timer); };
  }, [open, words, l.left_out]);
  const forget = async (path: string | null) => {
    setStayed("");
    try {
      await api(`libraries/${l.id}/left-out`, { method: "PUT", body: { path } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await onChange();
  };
  const deleted = async (refused: Refusal[]) => {
    setStayed(refused.map((r) => `${r.title}: ${heard(r.problem)}.`).join(" "));
    await onChange();
  };
  const broken = found?.files.filter((f) => f.reason === "broken").slice(0, MOST).map((f) => f.path) ?? [];
  return (
    <div class="its-epubs">
      <button type="button" class="button" aria-expanded={open} aria-label={t("EPUBs left out of {{name}}", { name: l.name })} onClick={() => setOpen(!open)}>{t("{{count}} EPUBs left out", { count: l.left_out })}</button>
      {(problem || stayed) && <p class="problem" role="alert">{problem || stayed}</p>}
      {open && found && (
        <div class="left-out" role="group" aria-label={t("Left out of {{name}}", { name: l.name })}>
          <p>{t("These files are still in the folder. Forget takes a file off this list for good, unless it changes. The file itself stays. Delete moves the file to the trash.")}</p>
          <p><small>{(Object.keys(REASONS) as (keyof typeof REASONS)[]).filter((r) => found.counts[r]).map((r) => t("{{reason}}: {{number}}", { reason: REASONS[r], number: found.counts[r]! })).join(", ")}.</small></p>
          {!words && found.found > 1 && <button type="button" class="button" onClick={() => forget(null)}>{t("Forget all {{count}}", { count: found.found })}</button>}
          {!words && broken.length > 1 && <DeleteFiles key={broken.join("\n")} library={l.id} paths={broken} onDone={deleted} button={t("Delete {{count}} that cannot be read", { count: broken.length })} what={t("Delete {{count}} that cannot be read", { count: broken.length })} />}
          <input class="field" type="search" aria-label={t("Find a file")} placeholder={t("Find a file")} value={words} onInput={(e) => setWords(e.currentTarget.value)} />
          <ul>{found.files.map((f) => <li key={f.path}><span>{f.path}<small>{REASONS[f.reason]}, {size(f.size)}</small></span><button type="button" class="button" aria-label={t("Forget {{name}}", { name: f.path })} onClick={() => forget(f.path)}>{t("Forget")}</button>
            <DeleteFiles library={l.id} paths={[f.path]} button={t("Delete")} what={t("Delete {{name}}", { name: f.path })} onDone={deleted} /></li>)}</ul>
          {!found.files.length ? <p>{t("Nothing matches.")}</p> : found.found > found.files.length && <p><small>{t("These are the first {{shown}} of {{found}}. Type a name to find others.", { shown: found.files.length, found: found.found })}</small></p>}
        </div>
      )}
    </div>
  );
}

const NEW_FOLDER = "\0new";      // no folder has that name

/** Picks a folder in the comics folder, or makes a new one, for a library. */
function AddLibrary({ data, onAdded }: { data: Libraries; onAdded: () => Promise<unknown> }) {
  const [folder, setFolder] = useState<string | null>(null), [made, setMade] = useState(""), [name, setName] = useState<string | null>(null);
  const [problem, setProblem] = useState(""), [busy, setBusy] = useState(false), [done, setDone] = useState("");
  // The folders change as libraries are added, and the page asks again every few seconds
  const picked = folder === NEW_FOLDER ? (data.writable ? NEW_FOLDER : null) : data.available.includes(folder ?? "") ? folder : null;
  const chosen = picked ?? (data.available[0] ?? NEW_FOLDER);
  const shownName = name ?? (chosen === NEW_FOLDER ? made : chosen);       // the folder's, until they type one
  // A folder chosen with a name typed for it went away: neither goes to another folder
  const gone = folder !== null && picked === null;
  useEffect(() => { if (gone) { setFolder(null); setName(null); } }, [gone]);
  return (
    <section>
      <h2>{t("Add a library")}</h2>
      <p>{t("Each folder in the comics folder can be a library, with all its comics. Files beside the folders belong to no library.")}</p>
      <form class="add-library" onSubmit={async (e) => {
        e.preventDefault();
        const isNew = chosen === NEW_FOLDER, path = isNew ? made.trim() : chosen;
        setBusy(true); setDone("");
        try {
          await api("libraries", { method: "POST", body: { name: shownName.trim(), folder: path, new: isNew } });
          setProblem(""); setMade(""); setFolder(null); setName(null);
          setDone(isNew ? t("Added {{name}}, in the new folder {{folder}}. Put comics in it, or upload them.", { name: shownName.trim(), folder: path })
            : t("Added {{name}}. Its comics appear as the folder is scanned.", { name: shownName.trim() }));
          await onAdded();
        } catch (x) {
          setProblem((x as Error).message);
        } finally {
          setBusy(false);
        }
      }}>
        <label>{t("Folder")}<select class="field" aria-label={t("Folder")} value={chosen} onChange={(e) => setFolder(e.currentTarget.value)}>
            {data.available.map((f) => <option key={f} value={f}>{f}</option>)}
            <option value={NEW_FOLDER} disabled={!data.writable}>{t("New folder…")}</option>
          </select>
        </label>
        {!data.writable && <p>{t("To make a new folder from here, let the app write to the comics folder: mount it without :ro, or as Read/Write on Unraid, and start the container again.")}</p>}
        {chosen === NEW_FOLDER && data.writable && (
          <label>{t("Name of the new folder")}<input class="field" value={made} maxLength={100} required onInput={(e) => setMade(e.currentTarget.value)} />
          </label>
        )}
        <label>{t("Name")}<input class="field" value={shownName} maxLength={100} required
          onInput={(e) => setName(e.currentTarget.value)} /></label>
        {problem && <p class="problem" role="alert">{problem}</p>}
        <button class="button" disabled={busy || (chosen === NEW_FOLDER && !data.writable)}>{t("Add library")}</button>
        <p role="status">{done}{done && <>{" "}<Say text="Panels are not found in it until you switch that on under <a>Panel finder</a>." a={(inside: string) => <a href="#/settings/panels">{inside}</a>} /></>}</p>
      </form>
    </section>
  );
}
