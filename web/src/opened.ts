/** Which comics the edit window steps through: the last list seen, in its order, and where to go when it closes. */
const KEY = "panelglide-opened";
export type Opened = { ids: string[]; from: string };
type Kept = Opened & { /** The comic it was opened on. */ id: string };
let list: string[] = [];
let opened: Kept | null = null;
let first: "details" | "match" = "details";
/** The tab the window opens on, once. */
export const firstTab = () => { const tab = first; first = "details"; return tab; };

/** A page shows these comics in this order. */
export function listed(ids: string[]) {
  list = ids;
}

/** Opens the edit window on this comic, stepping through the last list if it holds it. */
export function openEdit(id: string, from = location.hash, tab: "details" | "match" = "details") {
  first = tab;
  opened = { id, ids: list.includes(id) ? list : [], from: from.startsWith("#/edit") ? "#/library" : from };
  try { sessionStorage.setItem(KEY, JSON.stringify(opened)); } catch { /* kept until the page is closed */ }
  location.hash = `#/edit/${encodeURIComponent(id)}`;
}

/** What the window was opened with. Opened from a link, there is no list, and it closes to the comic. */
export function openedFor(id: string): Opened {
  try { opened ??= JSON.parse(sessionStorage.getItem(KEY) ?? "null"); } catch { /* none */ }
  // Stepping keeps the list; a link to a comic not in it starts afresh
  if (opened && (opened.id === id || opened.ids.includes(id))) return { ids: opened.ids, from: opened.from };
  return { ids: [], from: `#/comic/${encodeURIComponent(id)}` };
}

export function neighbours({ ids }: Opened, id: string): { previous?: string; next?: string } {
  const at = ids.indexOf(id);
  if (at < 0) return {};
  return { previous: ids[at - 1], next: ids[at + 1] };
}
