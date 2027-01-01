/** The menus over the library: what is shown, and in which order. */
import { t } from "../i18n";
import { useMemo } from "preact/hooks";
import { AGES, ageName } from "../ages";
import { type Category, type Choice, Dropdown } from "../dropdown";
import { columnsOf, ownFilter, ownName, said } from "../finding";
import { named } from "../languages";
import { byName, compare, countNames, decade, type Filter, type Lack, LACKS, ownOf, READ, sameFilter, SHOWS, type Sort, sortOf, SORTS, withFilter } from "../library";
import type { Comic, SavedFilter, Tag } from "../types";
import { Years } from "./saving";

const unique = (values: string[], order = compare) => [...new Set(values.filter(Boolean))].sort(order);
const STARS = { 5: t("5 stars"), 4: t("4 stars and up"), 3: t("3 stars and up"), "": t("Not rated") };
const SHOWN: Record<(typeof SHOWS)[number], string> = { "not started": t("Not started"), "in progress": t("In progress"), finished: t("Finished"), "shown whole": t("Shown whole"),
  "not processed": t("Not processed"), failed: t("Failed"), missing: t("Missing") };
/** Kinds of names: what the menu calls each, the box to find one, and those of a comic. */
const NAMES = {
  genre: [t("Genre"), t("Find a genre"), (c: Comic) => c.genres], label: [t("Tag"), t("Find a tag"), (c: Comic) => c.labels ?? []], author: [t("Author"), t("Find an author"), (c: Comic) => c.authors], publisher: [t("Publisher"), t("Find a publisher"), (c: Comic) => [c.publisher]],
  character: [t("Character"), t("Find a character"), (c: Comic) => c.characters ?? []], team: [t("Team"), t("Find a team"), (c: Comic) => c.teams ?? []], arc: [t("Story arc"), t("Find a story arc"), (c: Comic) => c.arcs ?? []],
} as const;
const sentence = (text: string) => text[0]!.toUpperCase() + text.slice(1);

export const nameOf = ({ kind, value }: Filter, tags: Tag[]) => {
  switch (kind) {
    case "show": return SHOWN[value];
    case "kind": return value === "book" ? t("Books") : value === "magazine" ? t("Magazines") : t("Comics");
    case "direction": return value === "ltr" ? t("Left to right") : t("Right to left");
    case "age": return value ? ageName(Number(value)) : t("No rating");
    case "stars": return STARS[value];
    case "tag": return value ? tags.find((x) => x.id === value)?.name ?? t("Tag") : t("No tag of your own");
    case "lacks": return LACKS[value];
    case "decade": return t("{{year}}s", { year: value });
    case "language": return value ? named(value) : t("No language");
    case "read": return READ[value];
    case "own": return ownName(value);
    case "years": {
      const [from, to] = value.split("-");
      return !to ? t("From {{from}}", { from: from! }) : !from ? t("Up to {{to}}", { to }) : from === to ? from! : t("{{from}} to {{to}}", { from, to });
    }
  }
  return value;
};

type Filtering = { comics: Comic[]; tags: Tag[]; admin: boolean; saved: SavedFilter[]; filters: Filter[]; onFilters: (next: Filter[]) => void; onSaved: (one: SavedFilter) => void };
export function FilterMenu({ comics: all, tags, admin, saved, filters, onFilters, onSaved }: Filtering) {
  const options = useMemo(() => ({
    names: (Object.keys(NAMES) as (keyof typeof NAMES)[]).map((kind) => [kind, kind === "genre" || kind === "label" ? countNames(all, kind === "genre" ? "genres" : "labels").map(([name]) => name).sort(byName)
      : unique(all.flatMap((c) => NAMES[kind][2](c) as string[]), byName)] as const).filter(([, names]) => names.length),
    language: unique(all.map((c) => c.language ?? "")).sort((a, b) => compare(named(a), named(b))), own: columnsOf(all), decade: unique(all.map((c) => (c.year === null ? "" : decade(c.year)))).reverse(),
    lacks: (Object.keys(LACKS) as Lack[]).filter((l) => all.some((c) => c.lacks.includes(l))),
    kinds: (["comic", "magazine", "book"] as const).filter((kind) => all.some((c) => sortOf(c) === kind)),
  }), [all]);
  // Choosing what is on already takes it off
  const choice = (f: Filter, name = nameOf(f, tags)): Choice => {
    const checked = filters.some((other) => sameFilter(other, f));
    return { key: `${f.kind}:${f.value}`, name, checked, pick: () => onFilters(checked ? filters.filter((other) => !sameFilter(other, f)) : withFilter(filters, f)) };
  };
  const category = (kinds: Filter["kind"][], name: string, values: () => Filter[], find = t("Search")): Category => {
    const on = filters.find((f) => kinds.includes(f.kind));
    return { key: kinds[0]!, name, now: on && nameOf(on, tags), find, choices: () => values().map((f) => choice(f)) };
  };
  const names = new Map(options.names.map(([kind, values]) => [kind, category([kind], NAMES[kind][0], () => values.map((value) => ({ kind, value })), NAMES[kind][1])]));
  // The admin's own, which decide what users see, and those of the files
  const own: Filter[] = admin ? tags.map(({ id }) => ({ kind: "tag", value: id })) : [];
  const labels = (options.names.find(([kind]) => kind === "label")?.[1] ?? []).map((value): Filter => ({ kind: "label", value }));
  const some = (...list: (Category | false | undefined)[]) => list.filter((c) => !!c);
  const everything = options.kinds.length > 1 ? (options.kinds.includes("magazine") ? t("All titles") : t("All comics and books")) : options.kinds[0] === "book" ? t("All books") : options.kinds[0] === "magazine" ? t("All magazines") : t("All comics");
  const rows: (Choice | Category)[] = [
    { key: "", name: everything, checked: !filters.length, pick: () => onFilters([]) },
    ...some(
      !!saved.length && { key: "saved", name: t("Saved"), find: t("Search"), choices: () => saved.map((f) => ({ key: `saved:${f.id}`, name: f.name, pick: () => onSaved(f) })) },
      category(["show"], t("Status"), () => SHOWS.map((value) => ({ kind: "show", value }))),
      (options.kinds.length > 1 || filters.some((f) => f.kind === "kind")) && category(["kind"], t("Kind"), () => options.kinds.map((value) => ({ kind: "kind", value }))),
      names.get("genre"),
      !!(own.length || labels.length) && { ...category(["tag", "label"], t("Tag"), () => [], t("Find a tag")),
        choices: () => [...[...own, ...labels].sort((a, b) => byName(nameOf(a, tags), nameOf(b, tags))).map((f) => choice(f, f.kind === "tag" ? t("{{name}} (your own)", { name: nameOf(f, tags) }) : f.value)), ...(own.length ? [choice({ kind: "tag", value: "" })] : [])] },
      names.get("author"), names.get("publisher"), names.get("character"), names.get("team"), names.get("arc"),
      !!options.decade.length && { ...category(["decade", "years"], t("Year"), () => options.decade.map((value) => ({ kind: "decade", value }))),
        form: (done) => <Years onPick={(value) => { done(); onFilters(withFilter(filters, { kind: "years", value })); }} /> },
      !!options.language.length && category(["language"], t("Language"), () => [...options.language, ""].map((value) => ({ kind: "language", value }))),
      category(["stars"], t("Rating"), () => (["5", "4", "3", ""] as const).map((value) => ({ kind: "stars", value }))),
      category(["age"], t("Age rating"), () => [...AGES.map(([age]) => String(age)), ""].map((value) => ({ kind: "age", value }))),
      category(["read"], t("Last read"), () => (Object.keys(READ) as (keyof typeof READ)[]).map((value) => ({ kind: "read", value }))),
      category(["direction"], t("Reads"), () => [{ kind: "direction", value: "ltr" }, { kind: "direction", value: "rtl" }]),
      !!options.lacks.length && category(["lacks"], t("Missing details"), () => options.lacks.map((value) => ({ kind: "lacks", value }))),
    ),
    ...options.own.map(([column, values]): Category => {
      const shown = (v: unknown) => (typeof v === "boolean" ? (v ? t("Yes") : t("No")) : sentence(said(v)));
      const on = filters.map((f) => (f.kind === "own" ? ownOf(f.value) : null)).find((own) => own?.[0] === column);
      return { key: `own ${column}`, name: column, now: on ? shown(on[1]) : undefined, find: /^[aeiou]/i.test(column) ? t("Find an {{name}}", { name: column }) : t("Find a {{name}}", { name: column }),
        choices: () => values.map((v) => choice(ownFilter(column, v), shown(v))) };
    }),
  ];
  return <Dropdown label={t("Show")} now={!filters.length ? everything : filters.length === 1 ? nameOf(filters[0]!, tags) : t("{{count}} filters", { count: filters.length })} active={!!filters.length} rows={rows} />;
}

type Sorting = { sort: Sort; descending: boolean; onChange: (next: { sort?: Sort; descending?: boolean; seed?: number }) => void };
/** Choosing the order it has already turns it round, or shuffles again. */
export function SortMenu({ sort, descending, onChange }: Sorting) {
  const pick = (by: Sort) => {
    if (by === "random") onChange({ sort: by, seed: Date.now() % 2 ** 31, ...(by !== sort && { descending: true }) });
    else onChange({ sort: by, descending: by === sort ? !descending : !["title", "author", "surname"].includes(by) });
  };
  return <Dropdown single label={t("Sort by")} now={SORTS[sort]} rows={(Object.keys(SORTS) as Sort[]).map((by) => ({ key: by, name: SORTS[by], checked: by === sort, mark: by === "random" ? "✓" : descending ? "↓" : "↑", pick: () => pick(by) }))} />;
}
