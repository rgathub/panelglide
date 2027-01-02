import { t } from "../i18n";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Card, enter, focused, NameForm, Notice, Stack, Unready, useOnly, useReturn } from "../cards";
import { replace, to, useScroll } from "../route";
import { listed } from "../opened";
import { calledIn, withGaps } from "../lists";
import { filled, nameOf, type Offer, offers, sent } from "../finding";
import { byName, called, filterComics } from "../library";
import { useItsLibrary } from "../its";
import { useComics, useMe, within } from "../me";
import { readable } from "../picking";
import type { Collection, Comic, ReadList, SavedFilter } from "../types";
import { Covering } from "./covering";
import { Filled } from "./filled";
import { Importing } from "./importing";

const create = (name: string, library: string) => api<{ id: string }>("collections", { method: "POST", body: { name, library: library || null } });

/** Asks first what kind it should be. */
function Making({ onName }: { onName: (name: string) => Promise<unknown> }) {
  const [doing, setDoing] = useState<"" | "choose" | "name">(""), opener = useReturn(!!doing);
  return (
    <>
      <button type="button" class="button" ref={opener} aria-expanded={!!doing} onClick={() => setDoing(doing ? "" : "choose")}>{t("New collection")}</button>
      {doing === "choose" && (
        <div class="kinds" role="group" aria-label={t("New collection")} ref={enter}>
          <button type="button" class="button" onClick={() => setDoing("name")}><b>{t("I choose the titles")}</b><small>{t("For a list in your own order")}</small></button>
          <a class="button" href="#/collections/new"><b>{t("It fills itself")}</b><small>{t("With a genre, a publisher or other filters")}</small></a>
        </div>
      )}
      {doing === "name" && <div class="kinds" ref={enter}><NameForm label={t("Name")} button={t("Create")} onName={onName} /></div>}
    </>
  );
}

/** Collections that are worth making here and are not there yet, each with one click. */
function Offers({ comics, library, rules, names }: { comics: Comic[]; library: string; rules: SavedFilter["view"][]; names: string[] }) {
  const all = useMemo(() => offers(comics, rules, names), [comics, rules, names]), busy = useRef(false), [problem, setProblem] = useState("");
  const make = async ({ kind, value }: Offer) => {
    if (busy.current) return;
    busy.current = true;
    try {
      const { id } = await api<{ id: string }>("filters", { method: "POST", body: { name: nameOf(value), home: false, library, view: sent({ filters: [{ kind, value }], sort: "title", descending: false, group: false }) } });
      location.hash = to("collections", id);
    } catch (e) {
      setProblem((e as Error).message);
      busy.current = false;
    }
  };
  if (!all.length) return null;
  return (
    <section class="offers">
      <h2>{t("Made with one click")}</h2>
      <p>{t("These fill themselves, also with titles that come later.")}</p>
      <div role="group" aria-label={t("Made with one click")}>
        {all.map((o) => (
          <button key={`${o.kind} ${o.value}`} type="button" class="button" onClick={() => void make(o)}><b>{o.value}</b><small>{o.kind === "genre" ? t("Genre") : t("Publisher")}, {called(filterComics(comics, [{ kind: o.kind, value: o.value }]), o.count)}</small></button>
        ))}
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </section>
  );
}

export function Collections() {
  const { me, library } = useMe(), { data, error, reload } = useLoad<Collection[]>("collections"), { data: kept, error: fault } = useLoad<SavedFilter[]>("filters"), { data: comics, error: lost, reload: again } = useComics();
  const [list, setList] = useState<ReadList | null>(null), [problem, setProblem] = useState(""), file = useRef<HTMLInputElement>(null), ready = !!data && !!comics && !!kept;
  useScroll(ready);
  const ruled = useMemo(() => (kept ?? []).filter((f) => f.library === library).map((f) => ({ key: f.id, name: f.name, owner: null, note: t("Fills itself"), comics: filled(comics ?? [], f.view, me.admin).comics })), [kept, comics, library, me.admin]);
  const known = useMemo(() => new Map((comics ?? []).map((c) => [c.id, c])), [comics]);
  const [rules, names] = useMemo(() => {
    const here = (kept ?? []).filter((f) => f.library === library), mine = (data ?? []).filter((c) => c.owner === null && (!c.library || c.library === library));
    return [here.map((f) => f.view), [...here, ...mine].map((c) => c.name)];
  }, [kept, data, library]);
  if (!ready) return <Unready title={t("The collections did not load")} error={error || fault || lost} />;
  if (list) return <Importing list={list} comics={comics} library={library} onClose={() => setList(null)} onSaved={reload} />;
  const open = async (chosen: File | undefined) => {
    if (!chosen) return;
    try {
      setList(await api<ReadList>(within("collections/read", library), { method: "POST", file: chosen }));
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };
  const chosen = data.filter((c) => !c.library || c.library === library).map((c) => {
    const found = c.comics.flatMap((id) => known.get(id) ?? []);
    return { key: c.id, name: c.name, owner: c.owner, comics: found, note: c.owner !== null ? t("Shared by {{name}}", { name: c.owner }) : c.shared ? t("Shared") : found.length ? undefined : t("Empty") };
  });
  const all = [...ruled, ...chosen].sort((a, b) => Number(a.owner !== null) - Number(b.owner !== null) || byName(a.name, b.name));
  listed([]);      // the edit window has nothing to step through here
  return (
    <Covering comics={all.flatMap((c) => c.comics)} reload={async () => { await Promise.all([reload(), again()]); }}>
      <div class="bar">
        <h1>{t("{{count}} collections", { count: all.length })}</h1>
        <Making onName={async (name) => {
          const { id } = await create(name, library);
          await reload();       // or its own screen would not know it yet
          location.hash = to("collections", id);
        }} />
        <button type="button" class="button" title={t("A reading list of another app (.cbl)")} onClick={() => file.current?.click()}>{t("Import a list")}</button>
        <input ref={file} type="file" accept=".cbl,.xml" hidden aria-label={t("Reading list")} onChange={(e) => { const box = e.currentTarget, chosen = box.files?.[0]; void open(chosen).then(() => { box.value = ""; }); }} />
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
      {!all.length && <Notice title={t("No collections yet")}><p>{t("A collection can fill itself, such as with all romance novels, or have the titles that you choose.")}</p></Notice>}
      {!!all.length && <div class="grid wide">{all.map((c) => <Stack key={c.key} name={c.name} href={to("collections", c.key)} comics={c.comics} note={c.note} />)}</div>}
      <Offers key={library} comics={comics} library={library} rules={rules} names={names} />
    </Covering>
  );
}

/** One that fills itself, or one made by hand. */
export function AnyCollection({ id }: { id: string }) {
  const { data, error, fresh } = useLoad<SavedFilter[]>("filters"), one = data?.find((f) => f.id === id);
  if (one) return <Filled one={one} />;
  return data ? <OneCollection id={id} sure={fresh || !!error} /> : <Unready title={t("The collection did not load")} error={error} />;
}

function OneCollection({ id, sure }: { id: string; /** It is none that fills itself, by a list that is new. */ sure: boolean }) {
  const { data, error, reload, fresh } = useLoad<Collection[]>("collections"), one = data?.find((c) => c.id === id), here = useItsLibrary(one?.library), { data: comics, error: lost, reload: again } = useComics();
  const { me } = useMe(), [doing, setDoing] = useState<"" | "rename" | "arrange" | "delete">("");
  const [order, setOrder] = useState<string[] | null>(null);      // until the server has the new order
  const [problem, setProblem] = useState(""), [over, setOver] = useState(""), held = useRef("");
  const saves = useRef(Promise.resolve()), remover = useReturn(doing === "delete");
  useScroll(!!one && here && !!comics);
  if (!data || !comics || !here || !one && !(sure && (fresh || error))) return <Unready title={t("The collection did not load")} error={error || lost} />;
  if (!one) return <Notice title={t("There is no such collection")}><a class="button" href="#/collections">{t("All collections")}</a></Notice>;
  const known = new Map(comics.map((c) => [c.id, c]));
  const ids = (order ?? one.comics).filter((c) => known.has(c));
  listed(ids);      // for the edit window
  const mine = one.owner === null, waiting = ids.map((c) => known.get(c)!).filter(readable), next = waiting.find((c) => !c.finished);

  const send = async (path: string, method: "PUT" | "DELETE", body?: unknown) => {
    try {
      await api(`collections/${id}${path}`, { method, body });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };
  /** Puts a comic where another one is. Saves one after the other, so the last order wins. */
  const put = (comic: string, at: number) => {
    const from = ids.indexOf(comic);
    if (from < 0 || at < 0 || at >= ids.length || from === at) return;
    const next = ids.filter((c) => c !== comic);
    next.splice(at, 0, comic);
    setOrder(next);
    saves.current = saves.current.then(() => send("", "PUT", { comics: next }));
  };
  const remove = async (comic: string) => {
    setOrder(ids.filter((c) => c !== comic));
    await send(`/comics/${comic}`, "DELETE");
    await reload();
  };
  const toggle = (what: typeof doing) => () => setDoing(doing === what ? "" : what);
  const arranging = doing === "arrange";
  return (
    <Covering comics={arranging ? [] : ids.map((c) => known.get(c)!)} reload={async () => { await Promise.all([reload(), again()]); setOrder(null); }}>
      <div class="bar">
        <h1>{one.name}, {t("{{count}} comics", { count: ids.length })}</h1>
        {!mine && <span>{t("Shared by {{name}}", { name: one.owner! })}</span>}
        {next && <a class="button main" href={to("read", next.id)} title={next.title}>{next.place || waiting.some((c) => c.finished) ? t("Continue") : t("Start reading")}</a>}
        {mine && <>
          <button class="button" aria-pressed={arranging} onClick={() => { toggle("arrange")(); if (arranging) void saves.current.then(reload).then(() => setOrder(null)); }} disabled={!ids.length}>{t("Arrange")}</button>
          <button class="button" aria-pressed={doing === "rename"} onClick={toggle("rename")}>{t("Rename")}</button>
          {(me.share || one.shared) && <button class="button" aria-pressed={one.shared} title={one.shared ? t("Everyone sees it, with the titles they may see") : t("Let everyone see it, with the titles they may see")}
            onClick={async () => { await send("", "PUT", { shared: !one.shared }); await reload(); }}>{one.shared ? t("Shared") : t("Share")}</button>}
          <button class="button" ref={remover} aria-pressed={doing === "delete"} onClick={toggle("delete")}>{t("Delete")}</button>
        </>}
        <a class="button" href={`/api/collections/${id}/file`} download title={t("As a reading list for other apps (.cbl)")}>{t("Export")}</a>
        {doing === "rename" && <NameForm label={t("Name")} name={one.name} button={t("Save")} onName={async (name) => {
          await api(`collections/${id}`, { method: "PUT", body: { name } });
          await reload();
          setDoing("");
        }} />}
        {doing === "delete" && (
          <p class="asking">
            <span>{t("This deletes the collection, not its comics.")}</span>
            <button class="button" onClick={async () => {
              try {
                await api(`collections/${id}`, { method: "DELETE" });
                replace("#/collections");
              } catch (e) {
                setProblem((e as Error).message);
              }
            }}>{t("Delete collection")}</button>
            <button class="button" ref={focused} onClick={() => setDoing("")}>{t("Keep it")}</button>
          </p>
        )}
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
      {!ids.length && !one.gaps.length && <Notice title={t("Nothing here yet")}><p>{t("Open a comic and use Collections to add it.")}</p><a class="button" href="#/library">{t("Library")}</a></Notice>}
      <div class="grid">
        {withGaps(ids, arranging || order ? [] : one.gaps).map((key) => {
          if (typeof key !== "string") return (
            <div key={`gap ${key.id}`} class="gap" role="group" aria-label={calledIn(key)}>
              <b>{calledIn(key)}</b><small>{t("Not in the library")}</small>
              <button type="button" class="button" aria-label={t("Remove {{title}}", { title: calledIn(key) })} onClick={async () => { await send(`/gaps/${key.id}`, "DELETE"); await reload(); }}>{t("Remove")}</button>
            </div>
          );
          const comic = known.get(key)!, i = ids.indexOf(key);
          if (!arranging) return <Card key={key} comic={comic} text />;
          return (
            <div key={key} class={over === key ? "movable over" : "movable"} draggable
              onDragStart={(e) => { held.current = key; e.dataTransfer?.setData("text/plain", comic.title); }}
              onDragOver={(e) => { if (held.current) { e.preventDefault(); setOver(key); } }}
              onDragEnd={() => { held.current = ""; setOver(""); }}
              onDrop={(e) => { e.preventDefault(); put(held.current, i); held.current = ""; setOver(""); }}>
              <div inert><Card comic={comic} text plain /></div>
              <div class="arrange" role="group" aria-label={comic.title}>
                <button class="button" disabled={!i} onClick={() => put(key, i - 1)}>{t("Earlier")}</button>
                <button class="button" disabled={i === ids.length - 1} onClick={() => put(key, i + 1)}>{t("Later")}</button>
                <button class="button" aria-label={t("Remove {{title}}", { title: comic.title })} onClick={() => remove(key)}>{t("Remove")}</button>
              </div>
            </div>
          );
        })}
      </div>
    </Covering>
  );
}

/** Which collections made by hand these comics are in. A box is half ticked when only some of them are in it. Each collection is of one library. */
export function Collect({ comics, library, onChange }: { comics: string[]; /** The one all of them are of, or null if they are of several. */ library: string | null; onChange?: () => Promise<void> }) {
  const { data: all = [], reload } = useLoad<Collection[]>("collections"), data = library === null ? [] : all.filter((c) => c.owner === null && (!c.library || c.library === library));
  const [open, setOpen] = useOnly(), [busy, setBusy] = useState(false), [problem, setProblem] = useState("");
  useEffect(() => { if (!comics.length) setOpen(false); }, [!comics.length]);
  const held = useMemo(() => new Map(all.map((c) => [c.id, new Set(c.comics)])), [all]);
  const having = (c: Collection) => comics.filter((id) => held.get(c.id)!.has(id));
  const around = data.filter((c) => having(c).length);
  /** One after the other, so that they are in the collection in the order they have here. */
  const put = async (key: string, ids: string[], wanted: boolean) => {
    setBusy(true);
    try {
      for (const id of ids) await api(`collections/${key}/comics/${id}`, { method: wanted ? "PUT" : "DELETE" });
    } finally {
      await reload();
      await onChange?.();
      setBusy(false);
    }
  };
  return (
    <div class="collect">
      <button type="button" class="button" aria-expanded={open} disabled={!comics.length} onClick={() => setOpen(!open)}>{t("Collections")}{!!around.length && ` (${around.length})`}</button>
      {open && !!comics.length && (
        <fieldset ref={enter} aria-label={t("Collections")}>
          {data.map((c) => {
            const those = having(c), n = those.length;
            return (
              <label key={c.id}>
                <input type="checkbox" checked={n === comics.length} indeterminate={n > 0 && n < comics.length} disabled={busy} onChange={async (e) => {
                  const wanted = e.currentTarget.checked;
                  try {
                    await put(c.id, wanted ? comics.filter((id) => !held.get(c.id)!.has(id)) : those, wanted);
                    setProblem("");
                  } catch (x) {
                    setProblem((x as Error).message);
                  }
                }} />
                {c.name}
              </label>
            );
          })}
          {library === null ? <p>{t("These are of several libraries. A collection has titles of one.")}</p>
            : <NameForm label={t("New collection")} button={t("Create and add")} onName={async (name) => put((await create(name, library)).id, comics, true)} />}
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}
