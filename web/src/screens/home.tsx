import { useLoad } from "../api";
import { Covering } from "./covering";
import { Empty, Notice, ShelfRow } from "../cards";
import { useMe, within } from "../me";
import { useScroll } from "../route";
import type { Shelf } from "../types";

export function Home() {
  const { data, error, reload } = useLoad<Shelf[]>(within("home", useMe().library));
  useScroll(!!data);
  if (!data) return error ? <Notice title="Home did not load"><p>{error}</p></Notice> : null;
  if (!data.length) return <Empty />;
  return (
    <Covering comics={data.flatMap((s) => s.comics)} reload={reload}>
      <div class="shelves">{data.map((s) => <ShelfRow key={s.name} shelf={s} />)}</div>
    </Covering>
  );
}
