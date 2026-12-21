import { useMemo, useState } from "preact/hooks";
import { listed } from "../opened";
import { useLoad } from "../api";
import type { ComponentChildren } from "preact";
import { Card, Empty, Fan, Notice } from "../cards";
import { choose } from "../edit";
import { compare, filterComics, type Filter, groupSeries, search, SHOWS, type Sort, sortComics, SORTS } from "../library";
import { useComics, useMe } from "../me";
import { to, useScroll } from "../route";
import { remember, settings } from "../settings";
import type { Tag } from "../types";
import { TagPicker } from "./tags";

const unique = (values: string[]) => [...new Set(values.filter(Boolean))].sort(compare);
const sentence = (text: string) => text[0]!.toUpperCase() + text.slice(1);

/** A card that is ticked instead of opened. */
const Pick = ({ name, on, onPick, children }: { name: string; on: boolean; onPick: (on: boolean) => void; children: ComponentChildren }) => (
  <label class={on ? "pick on" : "pick"}>
    <input type="checkbox" aria-label={name} checked={on} onChange={(e) => onPick(e.currentTarget.checked)} />
    <div inert>{children}</div>
  </label>
);

/** For the admin, who has tags. */
function useTags() {
  const { me } = useMe();
  const { data } = useLoad<Tag[]>(me.admin ? "tags" : "");
  return me.admin ? data ?? [] : [];
}

/** `kind` and `value` come from the address: a search, or the comics of one author or genre. */
export function Library({ kind, value }: { kind: string; value: string }) {
  const { data, error, reload } = useComics(), { me } = useMe(), tags = useTags();
  const [picked, setPicked] = useState<Set<string> | null>(null);      // while selecting
  const [{ sort, descending, group, filter: kept }, redraw] = useState(settings);
  const filter = useMemo(() => {
    const wanted = !kind ? kept : ["author", "genre", "publisher", "tag"].includes(kind) ? { kind, value } as Filter : null;
    return wanted?.kind === "tag" && !me.admin ? null : wanted;
  }, [kind, value, kept, me.admin]);
  const change = (next: Partial<typeof settings>) => { remember(next); redraw(settings); };
  useScroll(!!data);

  const shown = useMemo(() => {
    const all = data ?? [];
    return sortComics(filterComics(kind === "search" ? search(all, value).comics : all, filter), sort, descending);
  }, [data, kind, value, filter, sort, descending]);
  const options = useMemo(() => {
    const all = data ?? [];
    return {
      genre: unique(all.flatMap((c) => c.genres)), publisher: unique(all.map((c) => c.publisher)),
      author: unique(all.flatMap((c) => c.authors)),
    };
  }, [data]);
  if (!data) return error ? <Notice title="The library did not load"><p>{error}</p></Notice> : null;
  if (!data.length) return <Empty />;
  // Only what is on the screen, so that nothing is tagged unseen
  const chosen = picked ? shown.filter((c) => picked.has(c.id)) : [];
  const pick = (ids: string[], on: boolean) => setPicked((before) => {
    const next = new Set(before);
    for (const id of ids) if (on) next.add(id); else next.delete(id);
    return next;
  });

  const pickFilter = (text: string) => {
    const at = text.indexOf(":");
    change({ filter: text ? ({ kind: text.slice(0, at), value: text.slice(at + 1) } as Filter) : null });
    if (kind) location.hash = "#/library";
  };
  const heading = kind === "search" ? `${shown.length} for “${value}”`
    : filter ? `${shown.length} of ${data.length} comics` : `${data.length} comics`;
  listed((group ? groupSeries(shown).flatMap((g) => g.comics) : shown).map((c) => c.id));      // for the edit window
  return (
    <>
      <div class="bar">
        <h1>{heading}</h1>
        {kind === "search" && <a class="button" href="#/library">Clear search</a>}
        {(me.upload || me.admin) && <a class="button" href="#/upload">Upload</a>}
        {(me.admin || me.edit) && <button type="button" class="button" aria-pressed={!!picked} onClick={() => setPicked(picked ? null : new Set())}>Select</button>}
        <button type="button" class="button" aria-pressed={group} onClick={() => change({ group: !group })}>Group series</button>
        <select aria-label="Show" value={filter ? `${filter.kind}:${filter.value}` : ""} onChange={(e) => pickFilter(e.currentTarget.value)}>
          <option value="">All comics</option>
          <optgroup label="Show">{SHOWS.map((s) => <option key={s} value={`show:${s}`}>{sentence(s)}</option>)}</optgroup>
          <optgroup label="Reads">
            <option value="direction:ltr">Left to right</option>
            <option value="direction:rtl">Right to left</option>
          </optgroup>
          {me.admin && (
            <optgroup label="Tag">
              {tags.map((t) => <option key={t.id} value={`tag:${t.id}`}>{t.name}</option>)}
              <option value="tag:">No tag</option>
            </optgroup>
          )}
          {(["genre", "publisher", "author"] as const).map((k) => !!options[k].length && (
            <optgroup key={k} label={sentence(k)}>{options[k].map((v) => <option key={v} value={`${k}:${v}`}>{v}</option>)}</optgroup>
          ))}
        </select>
        <select aria-label="Sort by" value={sort} onChange={(e) => {
          const by = e.currentTarget.value as Sort;
          change({ sort: by, descending: by !== "title" && by !== "author" });
        }}>
          {Object.entries(SORTS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
        </select>
        <button type="button" class="button icon" aria-label={descending ? "Sorted high to low" : "Sorted low to high"}
          title="Reverse the order" onClick={() => change({ descending: !descending })}>{descending ? "↓" : "↑"}</button>
      </div>
      {!shown.length ? <Notice title="Nothing matches"><button class="button" onClick={() => pickFilter("")}>Show all comics</button></Notice> : (
        <div class={group ? "grid grouped" : "grid"}>
          {(group ? groupSeries(shown) : shown.map((c) => ({ key: "", name: c.title, comics: [c] }))).map(({ key, name, comics }) => {
            const id = key || comics[0]!.id, ids = comics.map((c) => c.id);
            const card = key ? <Fan key={id} name={name} href={to("series", key)} comics={comics} /> : <Card key={id} comic={comics[0]!} text />;
            if (!picked) return card;
            return <Pick key={id} name={name || comics[0]!.title} on={ids.every((i) => picked.has(i))} onPick={(on) => pick(ids, on)}>{card}</Pick>;
          })}
        </div>
      )}
      {picked && (
        <div class="selecting" role="group" aria-label="Selected comics">
          <p role="status">{chosen.length} selected</p>
          <button type="button" class="button" onClick={() => pick(shown.map((c) => c.id), chosen.length < shown.length)}>
            {chosen.length < shown.length ? `Select all ${shown.length}` : "Select none"}</button>
          {me.edit && <button type="button" class="button" disabled={!chosen.length} onClick={() => choose((group ? groupSeries(chosen).flatMap((g) => g.comics) : chosen).map((c) => c.id))}>Edit details</button>}
          {me.admin && <TagPicker comics={chosen} onChange={reload} />}
        </div>
      )}
    </>
  );
}
