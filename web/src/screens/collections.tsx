import { t } from "../i18n";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Card, enter, focused, NameForm, Notice, Stack, Unready, useOnly, useReturn } from "../cards";
import { replace, to, useScroll } from "../route";
import { listed } from "../opened";
import { calledIn, withGaps } from "../lists";
import { useMe } from "../me";
import { readable } from "../picking";
import type { Collection, Comic, ReadList } from "../types";
import { Covering } from "./covering";
import { Importing } from "./importing";

const create = (name: string) => api<{ id: string }>("collections", { method: "POST", body: { name } });

export function Collections() {
  const { data, error, reload } = useLoad<Collection[]>("collections"), { data: comics, reload: again } = useLoad<Comic[]>("comics");
  const [list, setList] = useState<ReadList | null>(null), [problem, setProblem] = useState(""), file = useRef<HTMLInputElement>(null);
  useScroll(!!data && !!comics);
  if (!data || !comics) return <Unready title={t("The collections did not load")} error={error} />;
  if (list) return <Importing list={list} comics={comics} onClose={() => setList(null)} onSaved={reload} />;
  const open = async (chosen: File | undefined) => {
    if (!chosen) return;
    try {
      setList(await api<ReadList>("collections/read", { method: "POST", file: chosen }));
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };
  const known = new Map(comics.map((c) => [c.id, c]));
  listed([]);      // the edit window has nothing to step through here
  return (
    <Covering comics={data.flatMap((c) => c.comics.flatMap((id) => known.get(id) ?? []))} reload={async () => { await Promise.all([reload(), again()]); }}>
      <div class="bar">
        <h1>{t("{{count}} collections", { count: data.length })}</h1>
        <NameForm label={t("New collection")} button={t("Create")} onName={async (name) => {
          const { id } = await create(name);
          await reload();       // or its own screen would not know it yet
          location.hash = to("collections", id);
        }} />
        <button type="button" class="button" title={t("A reading list of another app (.cbl)")} onClick={() => file.current?.click()}>{t("Import a list")}</button>
        <input ref={file} type="file" accept=".cbl,.xml" hidden aria-label={t("Reading list")} onChange={(e) => { const box = e.currentTarget, chosen = box.files?.[0]; void open(chosen).then(() => { box.value = ""; }); }} />
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
      {!data.length && <Notice title={t("No collections yet")}><p>{t("Create one here, then add comics and books to it from their own pages.")}</p></Notice>}
      <div class="grid wide">
        {data.map((c) => {
          const found = c.comics.flatMap((id) => known.get(id) ?? []);
          return <Stack key={c.id} name={c.name} href={to("collections", c.id)} comics={found} note={c.owner !== null ? t("Shared by {{name}}", { name: c.owner }) : c.shared ? t("Shared") : found.length ? undefined : t("Empty")} />;
        })}
      </div>
    </Covering>
  );
}

export function OneCollection({ id }: { id: string }) {
  const { data, error, reload } = useLoad<Collection[]>("collections"), { data: comics, reload: again } = useLoad<Comic[]>("comics");
  const { me } = useMe(), [doing, setDoing] = useState<"" | "rename" | "arrange" | "delete">("");
  const [order, setOrder] = useState<string[] | null>(null);      // until the server has the new order
  const [problem, setProblem] = useState(""), [over, setOver] = useState(""), held = useRef("");
  const saves = useRef(Promise.resolve()), remover = useReturn(doing === "delete");
  useScroll(!!data && !!comics);
  if (!data || !comics) return <Unready title={t("The collection did not load")} error={error} />;
  const one = data.find((c) => c.id === id);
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

/** Which collections these comics are in. A box is half ticked when only some of them are in it. */
export function Collect({ comics, onChange }: { comics: string[]; onChange?: () => Promise<void> }) {
  const { data: all = [], reload } = useLoad<Collection[]>("collections"), data = all.filter((c) => c.owner === null);
  const [open, setOpen] = useOnly(), [busy, setBusy] = useState(false), [problem, setProblem] = useState("");
  useEffect(() => { if (!comics.length) setOpen(false); }, [!comics.length]);
  const held = useMemo(() => new Map(all.map((c) => [c.id, new Set(c.comics)])), [all]);
  const having = (c: Collection) => comics.filter((id) => held.get(c.id)!.has(id));
  const within = data.filter((c) => having(c).length);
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
      <button type="button" class="button" aria-expanded={open} disabled={!comics.length} onClick={() => setOpen(!open)}>{t("Collections")}{!!within.length && ` (${within.length})`}</button>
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
          <NameForm label={t("New collection")} button={t("Create and add")} onName={async (name) => put((await create(name)).id, comics, true)} />
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}
