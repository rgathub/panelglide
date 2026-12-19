import { useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Card, Fan, Notice } from "../cards";
import { replace, to, useScroll } from "../route";
import type { Collection, Comic } from "../types";

function NameForm({ label, name = "", button, onName }: { label: string; name?: string; button: string; onName: (name: string) => Promise<unknown> }) {
  const field = useRef<HTMLInputElement>(null), [problem, setProblem] = useState("");
  return (
    <form onSubmit={async (e) => {
      e.preventDefault();
      try {
        await onName(field.current!.value);
        setProblem("");
        if (field.current) field.current.value = "";
      } catch (x) {
        setProblem((x as Error).message);
      }
    }}>
      <input ref={field} class="field" aria-label={label} placeholder={label} defaultValue={name} maxLength={100} required />
      <button class="button">{button}</button>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </form>
  );
}

const create = (name: string) => api<{ id: string }>("collections", { method: "POST", body: { name } });

export function Collections() {
  const { data, error, reload } = useLoad<Collection[]>("collections"), { data: comics } = useLoad<Comic[]>("comics");
  useScroll(!!data && !!comics);
  if (!data || !comics) return error ? <Notice title="The collections did not load"><p>{error}</p></Notice> : null;
  const known = new Map(comics.map((c) => [c.id, c]));
  return (
    <>
      <div class="bar">
        <h1>{data.length} {data.length === 1 ? "collection" : "collections"}</h1>
        <NameForm label="New collection" button="Create" onName={async (name) => {
          const { id } = await create(name);
          await reload();       // or its own screen would not know it yet
          location.hash = to("collections", id);
        }} />
      </div>
      {!data.length && <Notice title="No collections yet"><p>Create one here, then add comics to it from their own pages.</p></Notice>}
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
  const { data, error, reload } = useLoad<Collection[]>("collections"), { data: comics } = useLoad<Comic[]>("comics");
  const [doing, setDoing] = useState<"" | "rename" | "arrange" | "delete">("");
  const [order, setOrder] = useState<string[] | null>(null);      // until the server has the new order
  const [problem, setProblem] = useState(""), [over, setOver] = useState(""), held = useRef("");
  const saves = useRef(Promise.resolve());
  useScroll(!!data && !!comics);
  if (!data || !comics) return error ? <Notice title="The collection did not load"><p>{error}</p></Notice> : null;
  const one = data.find((c) => c.id === id);
  if (!one) return <Notice title="There is no such collection"><a class="button" href="#/collections">All collections</a></Notice>;
  const known = new Map(comics.map((c) => [c.id, c]));
  const ids = (order ?? one.comics).filter((c) => known.has(c));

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
    <>
      <div class="bar">
        <h1>{one.name}, {ids.length} {ids.length === 1 ? "comic" : "comics"}</h1>
        <button class="button" aria-pressed={arranging} onClick={toggle("arrange")} disabled={!ids.length}>Arrange</button>
        <button class="button" aria-pressed={doing === "rename"} onClick={toggle("rename")}>Rename</button>
        <button class="button" aria-pressed={doing === "delete"} onClick={toggle("delete")}>Delete</button>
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
            <button class="button" onClick={() => setDoing("")}>Keep it</button>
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
              <div inert><Card comic={comic} text /></div>
              <div class="arrange" role="group" aria-label={comic.title}>
                <button class="button" disabled={!i} onClick={() => put(key, i - 1)}>Earlier</button>
                <button class="button" disabled={i === ids.length - 1} onClick={() => put(key, i + 1)}>Later</button>
                <button class="button" onClick={() => remove(key)}>Remove</button>
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}

/** On a comic's page: which collections it is in. */
export function Collect({ comic }: { comic: string }) {
  const { data = [], reload } = useLoad<Collection[]>("collections");
  const [open, setOpen] = useState(false), [problem, setProblem] = useState("");
  const put = (key: string, wanted = true) => api(`collections/${key}/comics/${comic}`, { method: wanted ? "PUT" : "DELETE" });
  const within = data.filter((c) => c.comics.includes(comic));
  return (
    <div class="collect">
      <button class="button" aria-expanded={open} onClick={() => setOpen(!open)}>Collections{!!within.length && ` (${within.length})`}</button>
      {open && (
        <fieldset aria-label="Collections">
          {data.map((c) => (
            <label key={c.id}>
              <input type="checkbox" checked={c.comics.includes(comic)} onChange={async (e) => {
                try {
                  await put(c.id, e.currentTarget.checked);
                  setProblem("");
                } catch (x) {
                  setProblem((x as Error).message);
                }
                await reload();
              }} />
              {c.name}
            </label>
          ))}
          <NameForm label="New collection" button="Create and add" onName={async (name) => {
            await put((await create(name)).id);
            await reload();
          }} />
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}
