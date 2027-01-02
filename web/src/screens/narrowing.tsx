/** What is shown of a library, and in which order: the library and the collections that fill themselves have the same controls.
 * They are told what is chosen and say what changes, and keep nothing themselves. */
import { t } from "../i18n";
import { useMemo } from "preact/hooks";
import { useLoad } from "../api";
import { Card, focusTitle, Stack } from "../cards";
import type { Shown } from "../finding";
import { type Filter, type Group, groupSeries, sameFilter } from "../library";
import { useMe } from "../me";
import { useMore } from "../more";
import { to } from "../route";
import type { Comic, Tag } from "../types";
import { FilterMenu, nameOf, SortMenu } from "./filtering";

/** For the admin, who has tags. */
export function useTags() {
  const { me } = useMe();
  const { data } = useLoad<Tag[]>(me.admin ? "tags" : "");
  return me.admin ? data ?? [] : [];
}

type Narrowed = { comics: Comic[]; tags: Tag[]; admin: boolean; view: Shown; onChange: (next: Partial<Shown> & { seed?: number }) => void; /** A random order can be another one at once, and not only tomorrow. */ shuffles?: boolean };
export function Narrowing({ comics, tags, admin, view: { filters, sort, descending, group }, onChange, shuffles }: Narrowed) {
  return (
    <>
      <button type="button" class="button" aria-label={t("Group series")} aria-pressed={group} onClick={() => onChange({ group: !group })}><span class="roomy">{t("Group series")}</span><span class="tight">{t("Group")}</span></button>
      <FilterMenu comics={comics} tags={tags} admin={admin} filters={filters} onFilters={(next) => onChange({ filters: next })} />
      <span class="sorting">
        <SortMenu sort={sort} descending={descending} onChange={onChange} />
        {sort !== "random" ? <button type="button" class="button icon" aria-label={descending ? t("Sorted high to low") : t("Sorted low to high")}
          title={t("Reverse the order")} onClick={() => onChange({ descending: !descending })}>{descending ? "↓" : "↑"}</button>
          : shuffles && <button type="button" class="button" onClick={() => onChange({ seed: Date.now() % 2 ** 31 })}>{t("Shuffle")}</button>}
      </span>
    </>
  );
}

/** The filters that are on. Without `onFilters` they are only told. */
export function Chosen({ filters, tags, onFilters }: { filters: Filter[]; tags: Tag[]; onFilters?: (next: Filter[]) => void }) {
  return (
    <ul class={onFilters ? "filters" : "filters told-only"} aria-label={t("Filters")}>
      {filters.map((f) => {
        const name = nameOf(f, tags);
        return <li key={`${f.kind} ${f.value}`}>{name}{onFilters && <button type="button" aria-label={t("Remove filter {{name}}", { name })} onClick={() => { onFilters(filters.filter((other) => !sameFilter(other, f))); focusTitle(); }}>×</button>}</li>;
      })}
      {onFilters && filters.length > 1 && <li class="all"><button type="button" onClick={() => { onFilters([]); focusTitle(); }}>{t("Clear all")}</button></li>}
    </ul>
  );
}

/** Their covers, in this order, or a stack for each series. `all` is the whole library, as a stack also tells of the volumes that are not shown. */
export function Listing({ comics, all, view: { filters, sort, group }, of }: { comics: Comic[]; all: Comic[]; view: Shown; /** What is listed: another one starts from the top. */ of: string }) {
  const whole = useMemo(() => (group ? new Map(groupSeries(all).map((g) => [g.key, g.comics])) : null), [all, group]);
  const groups = useMemo(() => (group ? groupSeries(comics) : null), [group, comics]), stars = sort === "rating" || filters.some((f) => f.kind === "stars");
  const { some, end } = useMore<Comic | Group>(groups ?? comics, of);
  return (
    <>
      <div class={group ? "grid grouped" : "grid"}>
        {some.map((one) => ("comics" in one ? one : { key: "", name: one.title, comics: [one] })).map(({ key, name, comics }) => {
          if (!key) return <Card key={comics[0]!.id} comic={comics[0]!} text stars={stars} />;
          return <Stack key={key} name={name} href={to("series", key)} comics={comics} volumes={whole!.get(key)} />;
        })}
      </div>
      {end}
    </>
  );
}
