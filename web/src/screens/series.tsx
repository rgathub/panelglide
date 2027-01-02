import { t } from "../i18n";
import { useMemo, useRef, useState } from "preact/hooks";
import { listed } from "../opened";
import { api } from "../api";
import { Card, Direction, Notice, Stack, Unready } from "../cards";
import { choose } from "../edit";
import { arrange, groupSeries, SERIES_SHOWS, SERIES_SORTS, type SeriesShow, type SeriesSort } from "../library";
import { useComics, useElsewhere, useMe } from "../me";
import { useMore } from "../more";
import { to, useScroll } from "../route";
import { MAGAZINES, OPENINGS } from "../settings";
import type { Comic } from "../types";
import { Dots, nextOf } from "../picking";
import { Covering, Marks, MenuWindow } from "./covering";
import { AgePicker, TagPicker } from "./tags";

const SHOWN: Record<(typeof SERIES_SHOWS)[number], string> = { "not started": t("Not started"), "in progress": t("In progress"), finished: t("Finished") };

/** Until the page is closed. */
let view: { sort: SeriesSort; descending: boolean; show: SeriesShow } = { sort: "name", descending: false, show: "" };

export function Series() {
  const { data, error, reload } = useComics(), [{ sort, descending, show }, redraw] = useState(view);
  const change = (next: Partial<typeof view>) => { view = { ...view, ...next }; redraw(view); };
  const groups = useMemo(() => groupSeries((data ?? []).filter((c) => c.series_key)), [data]);
  const shown = useMemo(() => arrange(groups, sort, descending, show), [groups, sort, descending, show]);
  const { some, end } = useMore(shown, `${useMe().library} ${sort} ${descending} ${show}`);
  useScroll(!!data);
  if (!data) return <Unready title={t("The series did not load")} error={error} />;
  if (!groups.length) {
    return <Notice title={t("No series yet")}><p>{t("Comics join a series through their Calibre details or their file names.")}</p></Notice>;
  }
  listed([]);      // the edit window has nothing to step through here
  return (
    <Covering comics={shown.flatMap((g) => g.comics)} reload={reload}>
      <div class="bar">
        <h1>{show ? t("{{shown}} of {{all}}", { shown: shown.length, all: t("{{count}} series", { count: groups.length }) }) : t("{{count}} series", { count: groups.length })}</h1>
        <select aria-label={t("Show")} value={show} onChange={(e) => change({ show: e.currentTarget.value as SeriesShow })}>
          <option value="">{t("All series")}</option>
          {SERIES_SHOWS.map((s) => <option key={s} value={s}>{SHOWN[s]}</option>)}
        </select>
        <select aria-label={t("Sort by")} value={sort} onChange={(e) => {
          const by = e.currentTarget.value as SeriesSort;
          change({ sort: by, descending: by !== "name" });
        }}>
          {Object.entries(SERIES_SORTS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
        </select>
        <button type="button" class="button icon" aria-label={descending ? t("Sorted high to low") : t("Sorted low to high")}
          title={t("Reverse the order")} onClick={() => change({ descending: !descending })}>{descending ? "↓" : "↑"}</button>
      </div>
      {!shown.length ? <Notice title={t("Nothing matches")}><button type="button" class="button" onClick={() => change({ show: "" })}>{t("Show all series")}</button></Notice>
        : <><div class="grid wide">{some.map((g) => <Stack key={g.key} name={g.name} href={to("series", g.key)} comics={g.comics} volumes={g.comics} />)}</div>{end}</>}
    </Covering>
  );
}

export function OneSeries({ series }: { series: string }) {
  const list = useComics(), { data, error, reload } = list, { me, library } = useMe();
  const [problem, setProblem] = useState(""), [more, setMore] = useState(false), opener = useRef<HTMLButtonElement>(null);
  const close = () => { setMore(false); opener.current?.focus(); };
  const volumes = data && groupSeries(data.filter((c) => c.series_key === series))[0]?.comics;
  const first = volumes?.[0], looking = useElsewhere(list, (c) => c.series_key === series);
  useScroll(!!data && !looking);
  if (looking) return <Unready title="" error="" />;
  if (!data) return <Unready title={t("The series did not load")} error={error} />;
  if (!first) return <Notice title={t("There is no such series")}><a class="button" href="#/series">{t("All series")}</a></Notice>;
  const here = volumes.filter((c) => !c.missing);
  listed(volumes.map((c) => c.id));      // for the edit window
  const next = nextOf(volumes);
  const send = async (path: "direction" | "hidden", change: { direction: Comic["direction"] } | { hidden: boolean }) => {
    try {
      await api(`series/${path}`, { method: "PUT", body: { library, key: series, ...change } });
      setProblem("");
      if (path === "hidden") close();
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  const asUsual = async () => {
    try {
      await api(`comics/${first.id}/view`, { method: "PUT", body: { view: null } });
      close();
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  return (
    <Covering comics={volumes} reload={reload}>
      <div class="bar of-series">
        <h1>{t("{{name}}, {{count}} volumes", { name: first.series, count: volumes.length })}</h1>
        {next && (
          <a class="button main" href={to("read", next.id)}>
            {next.place ? t("Continue {{volume}}", { volume: next.series_index === null ? next.title : `#${next.series_index}` })
              : t("Read {{volume}}", { volume: next.series_index === null ? next.title : `#${next.series_index}` })}
          </a>
        )}
        {me.edit && <button type="button" class="button" onClick={() => choose(volumes.map((c) => c.id))}>{t("Edit details")}</button>}
        <button type="button" class="button icon" ref={opener} aria-label={t("More for {{name}}", { name: first.series })} title={t("More")} aria-haspopup="dialog" onClick={() => { setProblem(""); setMore(true); }}><Dots /></button>
      </div>
      {problem && !more && <p class="problem" role="alert">{problem}</p>}
      {more && (
        <MenuWindow title={first.series} onClose={close}>
          {me.fix && <Direction value={volumes.every((c) => c.direction === first.direction) ? first.direction : null} onChange={(direction) => send("direction", { direction })} />}
          {first.opens && <button type="button" class="button" onClick={asUsual}>{t("Always opens in {{opening}}. Open as usual again", { opening: { ...MAGAZINES, ...OPENINGS, columns: t("Columns") }[first.opens] })}</button>}
          {first.series_hidden && <button type="button" class="button" onClick={() => send("hidden", { hidden: false })}>{t("Show on Home")}</button>}
          <Marks comics={here} reload={reload} all={close} />
          {me.admin && <TagPicker comics={volumes} onChange={reload} />}
          {me.admin && <AgePicker comics={volumes} onChange={reload} />}
          {problem && <p class="problem" role="alert">{problem}</p>}
        </MenuWindow>
      )}
      <div class="grid">{volumes.map((c) => <Card key={c.id} comic={c} text />)}</div>
    </Covering>
  );
}
