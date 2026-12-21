/** Which comics the edit window steps through: the last list seen, in its order, and where to go when it closes. */
const KEY = "panelglide-opened";
export type Opened = { ids: string[]; from: string };
let list: string[] = [];
let opened: Opened | null = null;

/** A page shows these comics in this order. */
export function listed(ids: string[]) {
  list = ids;
}

/** Opens the edit window on this comic, stepping through the last list if it holds it. */
export function openEdit(id: string, from = location.hash) {
  opened = { ids: list.includes(id) ? list : [], from: from.startsWith("#/edit") ? "#/library" : from };
  try { sessionStorage.setItem(KEY, JSON.stringify(opened)); } catch { /* kept until the page is closed */ }
  location.hash = `#/edit/${encodeURIComponent(id)}`;
}

/** What the window was opened with. Opened from a link, there is no list, and it closes to the comic. */
export function openedFor(id: string): Opened {
  try { opened ??= JSON.parse(sessionStorage.getItem(KEY) ?? "null"); } catch { /* none */ }
  return opened ?? { ids: [], from: `#/comic/${encodeURIComponent(id)}` };
}

export function neighbours({ ids }: Opened, id: string): { previous?: string; next?: string } {
  const at = ids.indexOf(id);
  if (at < 0) return {};
  return { previous: ids[at - 1], next: ids[at + 1] };
}
