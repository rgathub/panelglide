import { useState } from "preact/hooks";
import { listed } from "../opened";
import { api } from "../api";
import { Card, Direction, Fan, Notice } from "../cards";
import { choose } from "../edit";
import { compare, groupSeries } from "../library";
import { useComics, useElsewhere, useMe } from "../me";
import { to, useScroll } from "../route";
import type { Comic } from "../types";
import { Covering } from "./covering";
import { TagPicker } from "./tags";

export function Series() {
  const { data, error } = useComics();
  useScroll(!!data);
  if (!data) return error ? <Notice title="The series did not load"><p>{error}</p></Notice> : null;
  const groups = groupSeries(data.filter((c) => c.series_key)).sort((a, b) => compare(a.name, b.name));
  if (!groups.length) {
    return <Notice title="No series yet"><p>Comics join a series through their Calibre details or their file names.</p></Notice>;
  }
  return (
    <>
      <div class="bar"><h1>{groups.length} series</h1></div>
      <div class="grid wide">{groups.map((g) => <Fan key={g.key} name={g.name} href={to("series", g.key)} comics={g.comics} />)}</div>
    </>
  );
}

export function OneSeries({ series }: { series: string }) {
  const list = useComics(), { data, error, reload } = list, { me, library } = useMe();
  const [problem, setProblem] = useState("");
  const volumes = data && groupSeries(data.filter((c) => c.series_key === series))[0]?.comics;
  const first = volumes?.[0], looking = useElsewhere(list, (c) => c.series_key === series);
  useScroll(!!data && !looking);
  if (looking) return null;
  if (!data) return error ? <Notice title="The series did not load"><p>{error}</p></Notice> : null;
  if (!first) return <Notice title="There is no such series"><a class="button" href="#/series">All series</a></Notice>;
  const here = volumes.filter((c) => !c.missing);
  listed(volumes.map((c) => c.id));      // for the edit window
  const next = here.find((c) => c.place && !c.finished) ?? here.find((c) => !c.finished);
  const turn = async (direction: Comic["direction"]) => {
    try {
      await api("series/direction", { method: "PUT", body: { library, key: series, direction } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  return (
    <Covering comics={volumes} reload={reload}>
      <div class="bar">
        <h1>{first.series}, {volumes.length} {volumes.length === 1 ? "volume" : "volumes"}</h1>
        {me.fix && <Direction value={volumes.every((c) => c.direction === first.direction) ? first.direction : null} onChange={turn} />}
        {me.edit && <button type="button" class="button" onClick={() => choose(volumes.map((c) => c.id))}>Edit details</button>}
        {me.admin && <TagPicker comics={volumes} onChange={reload} />}
        {next && (
          <a class="button main" href={to("read", next.id)}>
            {next.place ? "Continue" : "Read"} {next.series_index === null ? next.title : `#${next.series_index}`}
          </a>
        )}
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
      <div class="grid">{volumes.map((c) => <Card key={c.id} comic={c} text />)}</div>
    </Covering>
  );
}
