/** Users, tags and libraries: for the admin only. */
import { t } from "../i18n";
import { AGES, ageName } from "../ages";
import { useEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Asking, Choose, focused, NameForm, Notice, useReturn, Unready } from "../cards";
import { countGenres, many } from "../library";
import { useComics, useMe } from "../me";
import { replace, to, useScroll } from "../route";
import { size } from "../time";
import type { Genres, LeftOut, Libraries, Tag, User } from "../types";
import { createTag } from "./tags";

/** What went wrong, with an end. */
export const sentence = (s: string) => (/[.?!]$/.test(s) ? s : `${s}.`);
const some = (n: number, one = "comic") => many(n, one);

const access = (u: User, tags: Tag[]) => {
  const names = tags.filter((item) => u.tags.includes(item.id)).map((item) => item.name).join(", ");
  const limit = u.age_limit === null ? "" : `, up to ${ageName(u.age_limit)}`;
  if (u.tag_access === "all") return `all comics${limit}`;
  return `${u.tag_access === "only" ? "only" : "all except"} ${names || "chosen tags, none chosen yet"}${limit}`;
};

export function Users() {
  const { data, error } = useLoad<User[]>("users"), { data: tags = [] } = useLoad<Tag[]>("tags");
  useScroll(!!data);
  if (!data) return <Unready title={t("The users did not load")} error={error} />;
  const others = data.filter((u) => u.id !== "admin");
  return (
    <div class="settings">
      <h1>{t("Users")}</h1>
      <section>
        <p>{t("Everyone signs in with their own name, and has their own places, collections and reading time.")}</p>
        <ul class="rows">
          <li><span>{t("admin")}<small>{t("Sees everything")}</small></span></li>
          {others.map((u) => (
            <li key={u.id}>
              <span><a href={to("settings", "users", u.id)}>{u.name}</a>
                <small>{u.disabled ? t("Cannot sign in") : `Sees ${access(u, tags)}: ${some(u.comics)}`}</small></span>
              <a class="button" href={to("settings", "users", u.id)} aria-label={`Change ${u.name}`}>{t("Change")}</a>
            </li>
          ))}
        </ul>
        <div class="actions"><a class="button main" href={to("settings", "users", "new")}>{t("Add a user")}</a></div>
      </section>
    </div>
  );
}

const NEW: User = { id: "", name: "", disabled: false, fix: false, edit: false, upload: false, download: false, share: false, all_libraries: true, libraries: [], tag_access: "only", tags: [], comics: 0, age_limit: null, unrated: false, without_rating: 0 };
const HINTS = {
  all: "Everything in their libraries, and every comic added later.",
  only: "Comics with at least one of the tags below. Anything without one stays hidden, also new comics. Best for a child.",
  except: "Everything but comics with one of the tags below. A new comic is shown until you tag it.",
};

export function OneUser({ id }: { id: string }) {
  const isNew = id === "new";
  const { data: users, error, reload } = useLoad<User[]>("users");
  const { data: tags } = useLoad<Tag[]>("tags"), { data: folders } = useLoad<Libraries>("libraries");
  useScroll(!!users && !!tags && !!folders);
  const saved = isNew ? NEW : users?.find((u) => u.id === id);
  if (!users || !tags || !folders) return <Unready title={t("The user did not load")} error={error} />;
  if (!saved || id === "admin") return <Notice title={t("There is no such user")}><a class="button" href="#/settings/users">{t("All users")}</a></Notice>;
  return <UserForm key={id} saved={saved} isNew={isNew} tags={tags} libraries={folders.libraries} reload={reload} />;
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

function UserForm({ saved, isNew, tags, libraries, reload }:
  { saved: User; isNew: boolean; tags: Tag[]; libraries: Libraries["libraries"]; reload: () => Promise<void> }) {
  const [fresh] = useState(() => { const it = !!added && added === saved.id; added = ""; return it; });
  const [u, setUser] = useState(saved), [password, setPassword] = useState("");
  const [problem, setProblem] = useState(""), [note, setNote] = useState("");
  const change = (next: Partial<User>) => { setUser({ ...u, ...next }); setNote(""); };
  const taken = problem.startsWith("There is already");
  const submit = async (e: Event) => {
    e.preventDefault();
    const { name, disabled, fix, edit, upload, download, share, all_libraries, tag_access, unrated } = u;
    const body = { name, disabled, fix, edit, upload, download, share, all_libraries, tag_access, unrated, age_limit: u.age_limit ?? "none", tags: u.tags, libraries: u.libraries, ...(password && { password }) };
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
      setNote(t("Saved"));
    } catch (x) {
      setProblem((x as Error).message);
    }
  };
  return (
    <div class="settings">
      <a class="back" href="#/settings/users">{t("Users")}</a>
      <h1>{isNew ? t("Add a user") : saved.name}</h1>
      {fresh && <p role="status">Added. {saved.name} can sign in now, with the password you typed.</p>}
      <form class="profile" onSubmit={submit}>
        <section>
          <label>{t("Name")}<input class="field" value={u.name} maxLength={100} required autocomplete="off" onInput={(e) => change({ name: e.currentTarget.value })} /></label>
          {taken && <p class="problem" role="alert">{problem}</p>}
          <label>{isNew ? t("Password") : t("New password")}
            <input class="field" type="password" value={password} minLength={8} required={isNew} autocomplete="new-password"
              onInput={(e) => { setPassword(e.currentTarget.value); setNote(""); }} /></label>
          <p><small>{isNew ? t("At least 8 characters. They can change it in their settings.") : t("Leave this empty to keep the password they have. A new one signs them out everywhere.")}</small></p>
        </section>
        <section>
          <h2>{t("Comics")}</h2>
          <Choose label={t("Comics they see")} value={u.tag_access} onChange={(tag_access) => change({ tag_access })}
            choices={{ only: "Only these tags", except: "All except these tags", all: "All comics" }} />
          <p>{HINTS[u.tag_access]}</p>
          {u.tag_access !== "all" && (tags.length ? <Boxes label={t("Tags")} list={tags} chosen={u.tags} onChoose={(next) => change({ tags: next })} />
            : <p>There are no tags yet. Make them under <a href="#/settings/tags">{t("Tags")}</a>, or with Select in the library.</p>)}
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
              <p>Of the comics above, they see only those rated {u.age_limit ? `${ageName(u.age_limit)} or younger` : "Everyone"}. Rate comics where you tag them.</p>
              <div class="boxes"><label><input type="checkbox" checked={u.unrated} onChange={(e) => change({ unrated: e.currentTarget.checked })} />{t("Also show comics without a rating")}</label></div>
              {u.unrated && <p class="problem">{t("They also see new comics, whatever is in them, until you rate those.")}</p>}
            </>
          )}
        </section>
        {(libraries.length > 1 || !u.all_libraries) && (
          <section>
            <h2>{t("Libraries")}</h2>
            <Choose label={t("Libraries they see")} value={u.all_libraries ? "all" : "some"} choices={{ all: "All libraries", some: "Only these" }}
              onChange={(which) => change({ all_libraries: which === "all" })} />
            {!u.all_libraries && <Boxes label={t("Libraries")} list={libraries} chosen={u.libraries} onChoose={(next) => change({ libraries: next })} />}
          </section>
        )}
        <section class="boxes">
          <h2>{t("Rights")}</h2>
          <label><input type="checkbox" checked={u.fix} onChange={(e) => change({ fix: e.currentTarget.checked })} />{t("May find a comic’s panels again, fix them, and set the reading direction, for everyone")}</label>
          <label><input type="checkbox" checked={u.edit} onChange={(e) => change({ edit: e.currentTarget.checked })} />{t("May edit details, for everyone")}</label>
          <label><input type="checkbox" checked={u.upload} onChange={(e) => change({ upload: e.currentTarget.checked })} />{t("May upload comics, to the libraries they see")}</label>
          <label><input type="checkbox" checked={u.download} onChange={(e) => change({ download: e.currentTarget.checked })} />{t("May download comics they see, as files")}</label>
          <label><input type="checkbox" checked={u.share} onChange={(e) => change({ share: e.currentTarget.checked })} />{t("May share collections with everyone. Others see only the titles in them that they may see")}</label>
          {!isNew && <label><input type="checkbox" checked={!u.disabled} onChange={(e) => change({ disabled: !e.currentTarget.checked })} />{t("May sign in")}</label>}
        </section>
        <div class="actions">
          <button class="button main">{isNew ? t("Add user") : t("Save")}</button>
          <p role="status">{note}</p>
        </div>
        {problem && !taken && <p class="problem" role="alert">{problem}</p>}
      </form>
      {!isNew && <Seen key={JSON.stringify(saved)} user={saved} />}
      {!isNew && (
        <section>
          <Asking button={t("Delete user")} sure={`Delete ${saved.name}`} onYes={async () => {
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
        <summary>{user.name} can see {some(data.length)}</summary>
        <ul>{data.map((c) => <li key={c.id}><a href={to("comic", c.id)}>{c.title}</a></li>)}</ul>
      </details>
      {!!user.without_rating && <p>{user.without_rating} more {user.without_rating === 1 ? "is hidden because it has" : "are hidden because they have"} no rating.</p>}
    </section>
  );
}

/** A name with its own form to change it. */
function Renamed({ name, onName }: { name: string; onName: (name: string) => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  if (!open) return <button class="button" aria-label={`Rename ${name}`} onClick={() => setOpen(true)}>{t("Rename")}</button>;
  return (
    <>
      <NameForm label={t("Name")} name={name} button={t("Save")} onName={async (next) => { await onName(next); setOpen(false); }} />
      <button class="button" onClick={() => setOpen(false)}>{t("Cancel")}</button>
    </>
  );
}

/** A genre, to give it another name or leave it out. Says first when it becomes one with another. */
function GenreRow({ name, n, one, all, onChange }: { name: string; /** What it is on. */ one: string; n: number; all: string[]; onChange: () => Promise<unknown> }) {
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
      <span><a href={to("library", "genre", name)}>{name}</a><small>{some(n, one)}</small></span>
      <div>
        {!open ? <button type="button" class="button" ref={opener} aria-label={`Rename ${name}`} onClick={() => setOpen(true)}>{t("Rename")}</button> : into ? (
          <div class="asking">
            <span>There is already a genre {into}. The two become one.</span>
            <button type="button" class="button" onClick={() => save(into)}>Merge into {into}</button>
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
            <input ref={(el) => { if (el && !field.current) el.focus(); field.current = el; }} class="field" aria-label={`New name for ${name}`} list="all-genres" defaultValue={name} maxLength={100} required />
            <button class="button">{t("Save")}</button>
            <button type="button" class="button" onClick={close}>{t("Cancel")}</button>
            {problem && <p class="problem" role="alert">{problem}</p>}
          </form>
        )}
        {!open && <Asking button={t("Remove")} what={`Remove ${name}`} sure={`Remove ${name}`} onYes={() => put("")}>It is taken off all {one}s, also ones added later. You can undo it here.</Asking>}
      </div>
    </li>
  );
}

export function Tags() {
  const { data, error, reload } = useLoad<Tag[]>("tags"), { data: comics, error: unread, reload: again } = useComics(), { me, library } = useMe();
  const { data: known, reload: recount } = useLoad<Genres>("genres"), [undoing, setUndoing] = useState("");
  const changed = () => Promise.all([again(), recount()]), one = comics?.some((c) => c.kind === "book") ? "title" : "comic";
  const genres = countGenres(comics ?? []), where = me.libraries.find((l) => l.id === library)?.name;
  useScroll(!!data && !!(comics || unread));
  if (!data) return <Unready title={t("The tags did not load")} error={error} />;
  return (
    <div class="settings">
      <h1>{t("Tags")}</h1>
      <section>
        <p>{t("Your own tags decide which comics a user sees. Only you see them. Put them on a title from its own page or that of its series, or with Select in the library.")}</p>
        <NameForm label={t("New tag")} button={t("Create")} onName={async (name) => { await createTag(name); await reload(); }} />
        <ul class="rows">
          {data.map((item) => (
            <li key={item.id}>
              <span><a href={to("library", "tag", item.id)}>{item.name}</a>
                <small>{some(item.comics, one)}{!!item.users.length && `, decides what ${item.users.join(", ")} can see`}</small></span>
              <div>
                <Renamed name={item.name} onName={async (name) => { await api(`tags/${item.id}`, { method: "PUT", body: { name } }); await reload(); }} />
                <Asking button={t("Delete")} what={`Delete ${item.name}`} sure={`Delete ${item.name}`} onYes={async () => { await api(`tags/${item.id}`, { method: "DELETE" }); await reload(); }}>
                  {item.users.length ? `This changes what ${item.users.join(", ")} can see. ` : ""}It is taken off {some(item.comics, one)}.
                </Asking>
              </div>
            </li>
          ))}
        </ul>
      </section>
      {!!(genres.length || (unread && !comics)) && (
        <section aria-labelledby="from-genres">
          <h2 id="from-genres">{t("From genres")}</h2>
          {unread && !comics && <p class="problem" role="alert">The genres did not load: {unread}</p>}
          <p>The genres of the {one}s{where && ` in ${where}`} are tags too, to find related ones. They never decide what a user sees. A new name counts in every library, also for {one}s added later. Your files stay as they are.</p>
          <datalist id="all-genres">{known?.genres.map((g) => <option key={g} value={g} />)}</datalist>
          <ul class="rows">
            {genres.map(([name, n]) => <GenreRow key={name} one={one} name={name} n={n} all={known?.genres ?? []} onChange={changed} />)}
          </ul>
        </section>
      )}
      {!!(known?.changed.length || undoing) && (
        <section aria-labelledby="changed-genres">
          <h2 id="changed-genres">{t("Changed genres")}</h2>
          <p>{t("Undo brings back what the files say, once they are scanned. Genres typed by hand stay as they are now.")}</p>
          <ul class="rows">
            {known?.changed.map(({ genre, name }) => (
              <li key={genre}>
                <span>{genre}<small>{name ? `Shown as ${name}` : t("Left out")}</small></span>
                <div><button type="button" class="button" aria-label={`Undo ${genre}`} onClick={async () => {
                  try {
                    await api("genres/undo", { method: "POST", body: { genre } });
                    setUndoing(`${genre} comes back as the files are scanned.`);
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

const OFTEN: [number, string][] = [[1, "Every hour"], [6, "Every 6 hours"], [12, "Every 12 hours"], [24, "Once a day"], [168, "Once a week"], [0, "Never"]];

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
  const row = useRef<HTMLLIElement>(null), [problem, setProblem] = useState(""), [asking, setAsking] = useState<string[]>([]);        // those one had scanned here
  useEffect(() => {
    if (!data || !row.current) return;
    row.current.scrollIntoView({ block: "center" });
    row.current.focus({ preventScroll: true });
  }, [asked, !data]);
  const look = async (id: string) => {
    try {
      await api(`libraries/${id}/scan`, { method: "POST" });
      setProblem("");
      await reload();
      return setAsking((all) => [...all.filter((a) => a !== id), id]);        // it is going by now
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  const every = async (hours: number) => {
    try {
      await api("scan", { method: "PUT", body: { hours } });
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
  const place = (folder: string) => `Folder ${folder}`;
  return (
    <div class="settings">
      <h1>{t("Libraries")}</h1>
      {problem && <p class="problem" role="alert">{problem}</p>}
      <section>
        <ul class="rows">
          {data.libraries.map((l) => (
            <li key={l.id} tabIndex={-1} {...(l.id === asked ? { ref: row, class: "asked" } : {})}>
              <span>{l.name}<small>{l.folder.toLowerCase() !== l.name.toLowerCase() && `${place(l.folder)}, `}{l.comics || !l.books ? some(l.comics) : ""}{!!l.books && `${l.comics ? ", " : ""}${some(l.books, "book")}`}{l.upload && ", takes uploads"}{!!l.skipped && `, ${some(l.skipped, "folder")} skipped`}</small>
                {!!l.missing && <small><a href="#/library/show/missing" onClick={() => pick(l.id)}>{some(l.missing)} missing</a></small>}{l.error && !l.scanning && <small class="problem">{sentence(l.error)}</small>}<small aria-live="polite">{l.scanning ? t("Looking for new, changed and moved files.") : asking.includes(l.id) && !l.error && !error && t("Rescanned. New and changed files are in.")}</small>
                {l.chapters && <small role="status">{l.chapters.active ? `Looking for chapters: ${l.chapters.done} of ${some(l.chapters.of, "book")}` : `Chapters found in ${some(l.chapters.made, "book")}`}{l.chapters.active && !!l.chapters.made && `, found in ${l.chapters.made}`}</small>}</span>
              <div>
                <button type="button" class={l.error && !l.scanning ? "button main" : "button"} aria-label={`Rescan ${l.name}`} title={t("Looks for new, changed and moved files, and reads their details again. Where the panel finder is on, it also finds the panels again of comics from before version 1.4")} disabled={l.scanning} onClick={(e) => { e.currentTarget.closest("li")!.focus({ preventScroll: true }); void look(l.id); }}>{l.scanning ? t("Scanning") : t("Rescan")}</button>
                {!!l.books && <button type="button" class="button" aria-label={`${l.chapters?.active ? "Stop finding" : "Find"} chapters in ${l.name}`} onClick={() => chapters(l.id, !l.chapters?.active)}>{l.chapters?.active ? t("Stop") : t("Find chapters")}</button>}
                <Renamed name={l.name} onName={async (name) => { await api(`libraries/${l.id}`, { method: "PUT", body: { name } }); await update(); }} />
                <Asking button={t("Remove")} what={`Remove ${l.name}`} sure={`Remove ${l.name}`} onYes={async () => { await api(`libraries/${l.id}`, { method: "DELETE" }); await update(); }}>{t("This hides its comics for everyone. The files stay, and so does what was read: adding the folder again brings it all back.")}</Asking>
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
        <label class="often">{t("Scan all libraries")}<select class="field" value={data.scan_hours} onChange={(e) => every(Number(e.currentTarget.value))}>
            {OFTEN.map(([hours, name]) => <option key={hours} value={hours}>{name}</option>)}
          </select></label>
      </section>
      <AddLibrary data={data} onAdded={update} />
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

/** One's own columns of Calibre, which are filters in the library. */
function Columns({ library: l, onChange }: { library: Libraries["libraries"][number]; onChange: () => Promise<unknown> }) {
  const [problem, setProblem] = useState(""), [done, setDone] = useState("");
  const open = async (name: string, on: boolean) => {
    try {
      await api(`libraries/${l.id}/columns`, { method: "PUT", body: { name, open: on } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await onChange();
  };
  return (
    <details class="columns">
      <summary>Calibre columns ({l.columns.length})</summary>
      <p><small>{t("These are filters in the library. Only you see them, until you let everyone.")}</small></p>
      <ul>
        {l.columns.map((c) => (
          <li key={c.name}>
            <span>{c.name} <small>{c.yes === null ? `on ${some(c.comics, "title")}` : `yes on ${c.yes.toLocaleString()} of ${some(c.comics, "title")}`}</small></span>
            <label><input type="checkbox" aria-label={`Everyone sees ${c.name}`} checked={c.open} onChange={(e) => open(c.name, e.currentTarget.checked)} />{" "}{t("Everyone")}</label>
            {!!c.yes && (
              <Asking button={`Mark ${c.yes.toLocaleString()} as finished`} what={`Mark ${c.yes.toLocaleString()} as finished`} sure={t("Mark them")} onYes={async () => {
                const { marked } = await api<{ marked: number }>(`libraries/${l.id}/read`, { method: "POST", body: { name: c.name } });
                setDone(`${some(marked, "title")} marked as finished`);
              }}>For you alone, where {c.name} is yes. What you started, finished or marked as unread here stays as it is.</Asking>
            )}
          </li>
        ))}
      </ul>
      <p role="status">{done}</p>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </details>
  );
}

const REASONS = { locked: "Copy-protected", broken: "Cannot be read", twin: "There as CBZ or CBR too" };

/** The EPUBs that are not in a library, and why. */
function LeftOutOf({ library: l, onChange }: { library: Libraries["libraries"][number]; onChange: () => Promise<unknown> }) {
  const [open, setOpen] = useState(false), [problem, setProblem] = useState(""), [words, setWords] = useState(""), [found, setFound] = useState<LeftOut | null>(null);
  useEffect(() => {
    if (!open) return;
    let current = true;
    const timer = setTimeout(() => api<LeftOut>(`libraries/${l.id}/left-out?q=${encodeURIComponent(words)}`)
      .then((f) => { if (current) { setFound(f); setProblem(""); } }, (e: Error) => { if (current) setProblem(e.message); }), words ? 250 : 0);
    return () => { current = false; clearTimeout(timer); };
  }, [open, words, l.left_out]);
  const forget = async (path: string | null) => {
    try {
      await api(`libraries/${l.id}/left-out`, { method: "PUT", body: { path } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await onChange();
  };
  return (
    <div class="its-epubs">
      <button type="button" class="button" aria-expanded={open} aria-label={`EPUBs left out of ${l.name}`} onClick={() => setOpen(!open)}>{some(l.left_out, "EPUB")} left out</button>
      {problem && <p class="problem" role="alert">{problem}</p>}
      {open && found && (
        <div class="left-out" role="group" aria-label={`Left out of ${l.name}`}>
          <p>{t("These files are still in the folder. Forget takes a file off this list for good, unless it changes. The file itself stays.")}</p>
          <p><small>{(Object.keys(REASONS) as (keyof typeof REASONS)[]).filter((r) => found.counts[r]).map((r) => `${REASONS[r]}: ${found.counts[r]!.toLocaleString()}`).join(", ")}.</small></p>
          {!words && found.found > 1 && <button type="button" class="button" onClick={() => forget(null)}>Forget all {found.found.toLocaleString()}</button>}
          <input class="field" type="search" aria-label={t("Find a file")} placeholder={t("Find a file")} value={words} onInput={(e) => setWords(e.currentTarget.value)} />
          <ul>{found.files.map((f) => <li key={f.path}><span>{f.path}<small>{REASONS[f.reason]}, {size(f.size)}</small></span><button type="button" class="button" aria-label={`Forget ${f.path}`} onClick={() => forget(f.path)}>{t("Forget")}</button></li>)}</ul>
          {!found.files.length ? <p>{t("Nothing matches.")}</p> : found.found > found.files.length && <p><small>These are the first {found.files.length} of {found.found.toLocaleString()}. Type a name to find others.</small></p>}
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
          setDone(isNew ? `Added ${shownName.trim()}, in the new folder ${path}. Put comics in it, or upload them.`
            : `Added ${shownName.trim()}. Its comics appear as the folder is scanned.`);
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
        <p role="status">{done}{done && <> Panels are not found in it until you switch that on under <a href="#/settings/panels">{t("Panel finder")}</a>.</>}</p>
      </form>
    </section>
  );
}
