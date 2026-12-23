import { useEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Card, enter, Fan, focused, NameForm, Notice, Unready, useOnly, useReturn } from "../cards";
import { many } from "../library";
import { replace, to, useScroll } from "../route";
import { listed } from "../opened";
import type { Collection, Comic } from "../types";
import { Covering } from "./covering";

const create = (name: string) => api<{ id: string }>("collections", { method: "POST", body: { name } });

export function Collections() {
  const { data, error, reload } = useLoad<Collection[]>("collections"), { data: comics } = useLoad<Comic[]>("comics");
  useScroll(!!data && !!comics);
  if (!data || !comics) return <Unready title="The collections did not load" error={error} />;
  const known = new Map(comics.map((c) => [c.id, c]));
  return (
    <>
      <div class="bar">
        <h1>{many(data.length, "collection")}</h1>
        <NameForm label="New collection" button="Create" onName={async (name) => {
          const { id } = await create(name);
          await reload();       // or its own screen would not know it yet
          location.hash = to("collections", id);
        }} />
      </div>
      {!data.length && <Notice title="No collections yet"><p>Create one here, then add comics and books to it from their own pages.</p></Notice>}
      <div class="grid wide">
        {data.map((c) => {
          const found = c.comics.flatMap((id) => known.get(id) ?? []);
          return <Fan key={c.id} name={c.name} href={to("collections", c.id)} comics={found} note={found.length ? undefined : "Empty"} />;
        })}
      </div>
    </>
  );
}

export function OneCollection({ id }: { id: string }) {
  const { data, error, reload } = useLoad<Collection[]>("collections"), { data: comics, reload: again } = useLoad<Comic[]>("comics");
  const [doing, setDoing] = useState<"" | "rename" | "arrange" | "delete">("");
  const [order, setOrder] = useState<string[] | null>(null);      // until the server has the new order
  const [problem, setProblem] = useState(""), [over, setOver] = useState(""), held = useRef("");
  const saves = useRef(Promise.resolve()), remover = useReturn(doing === "delete");
  useScroll(!!data && !!comics);
  if (!data || !comics) return <Unready title="The collection did not load" error={error} />;
  const one = data.find((c) => c.id === id);
  if (!one) return <Notice title="There is no such collection"><a class="button" href="#/collections">All collections</a></Notice>;
  const known = new Map(comics.map((c) => [c.id, c]));
  const ids = (order ?? one.comics).filter((c) => known.has(c));
  listed(ids);      // for the edit window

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
        <h1>{one.name}, {ids.length} {ids.length === 1 ? "comic" : "comics"}</h1>
        <button class="button" aria-pressed={arranging} onClick={toggle("arrange")} disabled={!ids.length}>Arrange</button>
        <button class="button" aria-pressed={doing === "rename"} onClick={toggle("rename")}>Rename</button>
        <button class="button" ref={remover} aria-pressed={doing === "delete"} onClick={toggle("delete")}>Delete</button>
        {doing === "rename" && <NameForm label="Name" name={one.name} button="Save" onName={async (name) => {
          await api(`collections/${id}`, { method: "PUT", body: { name } });
          await reload();
          setDoing("");
        }} />}
        {doing === "delete" && (
          <p class="asking">
            <span>This deletes the collection, not its comics.</span>
            <button class="button" onClick={async () => {
              try {
                await api(`collections/${id}`, { method: "DELETE" });
                replace("#/collections");
              } catch (e) {
                setProblem((e as Error).message);
              }
            }}>Delete collection</button>
            <button class="button" ref={focused} onClick={() => setDoing("")}>Keep it</button>
          </p>
        )}
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
      {!ids.length && <Notice title="Nothing here yet"><p>Open a comic and use Collections to add it.</p><a class="button" href="#/library">Library</a></Notice>}
      <div class="grid">
        {ids.map((key, i) => {
          const comic = known.get(key)!;
          if (!arranging) return <Card key={key} comic={comic} text />;
          return (
            <div key={key} class={over === key ? "movable over" : "movable"} draggable
              onDragStart={(e) => { held.current = key; e.dataTransfer?.setData("text/plain", comic.title); }}
              onDragOver={(e) => { if (held.current) { e.preventDefault(); setOver(key); } }}
              onDragEnd={() => { held.current = ""; setOver(""); }}
              onDrop={(e) => { e.preventDefault(); put(held.current, i); held.current = ""; setOver(""); }}>
              <div inert><Card comic={comic} text plain /></div>
              <div class="arrange" role="group" aria-label={comic.title}>
                <button class="button" disabled={!i} onClick={() => put(key, i - 1)}>Earlier</button>
                <button class="button" disabled={i === ids.length - 1} onClick={() => put(key, i + 1)}>Later</button>
                <button class="button" aria-label={`Remove ${comic.title}`} onClick={() => remove(key)}>Remove</button>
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
  const { data = [], reload } = useLoad<Collection[]>("collections");
  const [open, setOpen] = useOnly(), [busy, setBusy] = useState(false), [problem, setProblem] = useState("");
  useEffect(() => { if (!comics.length) setOpen(false); }, [!comics.length]);
  const having = (c: Collection) => comics.filter((id) => c.comics.includes(id));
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
      <button type="button" class="button" aria-expanded={open} disabled={!comics.length} onClick={() => setOpen(!open)}>Collections{!!within.length && ` (${within.length})`}</button>
      {open && !!comics.length && (
        <fieldset ref={enter} aria-label="Collections">
          {data.map((c) => {
            const those = having(c), n = those.length;
            return (
              <label key={c.id}>
                <input type="checkbox" checked={n === comics.length} indeterminate={n > 0 && n < comics.length} disabled={busy} onChange={async (e) => {
                  const wanted = e.currentTarget.checked;
                  try {
                    await put(c.id, wanted ? comics.filter((id) => !those.includes(id)) : those, wanted);
                    setProblem("");
                  } catch (x) {
                    setProblem((x as Error).message);
                  }
                }} />
                {c.name}
              </label>
            );
          })}
          <NameForm label="New collection" button="Create and add" onName={async (name) => put((await create(name)).id, comics, true)} />
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}
