import { useLoad } from "../api";
import { Notice, ShelfRow } from "../cards";
import { useScroll } from "../route";
import type { Shelf } from "../types";

export function Home() {
  const { data, error } = useLoad<Shelf[]>("home");
  useScroll(!!data);
  if (!data) return error ? <Notice title="Home did not load"><p>{error}</p></Notice> : null;
  if (!data.length) {
    return (
      <Notice title="No comics yet">
        <p>Put CBZ or CBR files in the library folder, then scan it.</p>
        <a class="button" href="#/settings">Open settings</a>
      </Notice>
    );
  }
  return <div class="shelves">{data.map((s) => <ShelfRow key={s.name} shelf={s} />)}</div>;
}
