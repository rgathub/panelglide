import { useEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Covering } from "./covering";
import { Empty, focusTitle, Notice, ShelfRow } from "../cards";
import { useMe, within } from "../me";
import { useScroll } from "../route";
import type { Comic, Shelf } from "../types";

type Hiding = { comic: Comic; /** All of its series. */ series: boolean };
const hide = ({ comic: c, series }: Hiding, hidden: boolean) => (series
  ? api("series/hidden", { method: "PUT", body: { library: c.library, key: c.series_key, hidden } })
  : api(`comics/${c.id}/hidden`, { method: "PUT", body: { hidden } }));

export function Home() {
  const { library } = useMe(), { data, error, reload } = useLoad<Shelf[]>(within("home", library));
  const [gone, setGone] = useState<Hiding | null>(null), [problem, setProblem] = useState(""), undo = useRef<HTMLButtonElement>(null);
  useScroll(!!data);
  useEffect(() => { setGone(null); setProblem(""); }, [library]);
  if (!data) return error ? <Notice title="Home did not load"><p>{error}</p></Notice> : null;
  if (!data.length) return <Empty />;
  const on = (c: Comic, ...names: string[]) => data.some((s) => names.includes(s.name) && s.comics.some((o) => o.id === c.id));
  const change = async (what: Hiding, hidden: boolean) => {
    try {
      await hide(what, hidden);
      setProblem("");
      setGone(hidden ? what : null);
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
    if (hidden) undo.current?.focus(); else focusTitle();       // what had the focus can be gone
  };
  const extra = (c: Comic, close: () => void) => {
    const item = (text: string, series: boolean) => <button type="button" class="button" onClick={() => { close(); change({ comic: c, series }, true); }}>{text}</button>;
    return (
      <>
        {on(c, "Continue reading") && item("Hide from Continue reading", false)}
        {on(c, "Continue series", "New in series") && item("Hide this series from Home", true)}
      </>
    );
  };
  const note = (gone || problem) && (
    <div class="selecting hid" role="group" aria-label="Hidden from Home">
      {problem ? <p class="problem" role="alert">{problem}</p>
        : <p role="status">{gone!.series ? gone!.comic.series : gone!.comic.title} is hidden until you read it again.</p>}
      {gone && <button type="button" class="button" ref={undo} onClick={() => change(gone, false)}>Undo</button>}
      <button type="button" class="button" onClick={() => { setGone(null); setProblem(""); focusTitle(); }}>Close</button>
    </div>
  );
  return (
    <Covering comics={data.flatMap((s) => s.comics)} reload={reload} extra={extra} note={note}>
      <h1 class="unseen">Home</h1>
      <div class="shelves">{data.map((s) => <ShelfRow key={s.name} shelf={s} />)}</div>
    </Covering>
  );
}
