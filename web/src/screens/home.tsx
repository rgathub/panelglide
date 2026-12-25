import { t } from "../i18n";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Covering } from "./covering";
import { Empty, focusTitle, ShelfRow, Unready } from "../cards";
import { shelfOf } from "../finding";
import { useMe, within } from "../me";
import { to, useScroll } from "../route";
import type { Comic, SavedFilter, Shelf } from "../types";

type Hiding = { comic: Comic; /** All of its series. */ series: boolean };
const hide = ({ comic: c, series }: Hiding, hidden: boolean) => (series
  ? api("series/hidden", { method: "PUT", body: { library: c.library, key: c.series_key, hidden } })
  : api(`comics/${c.id}/hidden`, { method: "PUT", body: { hidden } }));

export function Home() {
  const { library, me } = useMe(), { data, error, reload: again } = useLoad<Shelf[]>(within("home", library));
  // The whole list is only loaded for someone who has a filter here
  const { data: filters } = useLoad<SavedFilter[]>("filters"), kept = (filters ?? []).filter((f) => f.home && f.library === library);
  const { data: all, reload: relisted } = useLoad<Comic[]>(kept.length ? within("comics", library) : "");
  const reload = async () => { await Promise.all([again(), relisted()]); };
  const own = useMemo(() => (all ? kept.map((f) => ({ id: f.id, name: f.name, comics: shelfOf(all, f.view, me.admin) })).filter((s) => s.comics.length) : []), [all, filters, library, me.admin]);
  const [gone, setGone] = useState<Hiding | null>(null), [problem, setProblem] = useState(""), undo = useRef<HTMLButtonElement>(null);
  useScroll(!!data);
  useEffect(() => { setGone(null); setProblem(""); }, [library]);
  if (!data) return <Unready title={t("Home did not load")} error={error} />;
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
        {on(c, "Continue reading") && item(t("Hide from Continue reading"), false)}
        {on(c, "Continue series", "New in series") && item(t("Hide this series from Home"), true)}
      </>
    );
  };
  const note = (gone || problem) && (
    <div class="selecting hid" role="group" aria-label={t("Hidden from Home")}>
      {problem ? <p class="problem" role="alert">{problem}</p>
        : <p role="status">{t("{{name}} is hidden until you read it again.", { name: gone!.series ? gone!.comic.series : gone!.comic.title })}</p>}
      {gone && <button type="button" class="button" ref={undo} onClick={() => change(gone, false)}>{t("Undo")}</button>}
      <button type="button" class="button" onClick={() => { setGone(null); setProblem(""); focusTitle(); }}>{t("Close")}</button>
    </div>
  );
  return (
    <Covering comics={[...data, ...own].flatMap((s) => s.comics)} reload={reload} extra={extra} note={note}>
      <h1 class="unseen">{t("Home")}</h1>
      <div class="shelves">{data.map((s) => <ShelfRow key={s.name} shelf={s} />)}{own.map((s) => <ShelfRow key={s.id} shelf={s} href={to("library", "saved", s.id)} />)}</div>
    </Covering>
  );
}
