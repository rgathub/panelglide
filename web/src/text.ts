/** Places in the text of a chapter, counted in letters from its beginning. The same in the page and in a copy that is not shown. */
import type { Light } from "./types";

/** The chapter as elements that load nothing. */
export function unshown(html: string): HTMLElement {
  const { body } = document.implementation.createHTMLDocument("");
  body.innerHTML = html;
  return body;
}

/** From one letter to another. Nothing when there is no such text. */
export function rangeOf(root: Node, start: number, end: number): Range | null {
  const walker = root.ownerDocument!.createTreeWalker(root, NodeFilter.SHOW_TEXT), range = root.ownerDocument!.createRange();
  let before = 0, begun = false;
  for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
    if (!begun && start < before + node.length) { range.setStart(node, start - before); begun = true; }
    if (begun && end <= before + node.length) { range.setEnd(node, end - before); return range; }
    before += node.length;
  }
  return null;
}

/** The letters that are selected in this chapter, without the space around them. */
export function lettersOf(root: Node, range: Range): { start: number; end: number; text: string } | null {
  if (!range.intersectsNode(root)) return null;
  const inside = range.cloneRange(), before = range.cloneRange();
  if (!root.contains(inside.startContainer)) inside.setStart(root, 0);
  if (!root.contains(inside.endContainer)) inside.setEnd(root, root.childNodes.length);
  before.selectNodeContents(root);
  before.setEnd(inside.startContainer, inside.startOffset);
  const all = inside.toString(), text = all.trim(), start = before.toString().length + all.length - all.trimStart().length;
  return text ? { start, end: start + text.length, text } : null;
}

export const paragraphOf = (range: Range) => {
  const at = range.startContainer, el = at instanceof Element || at.nodeType === 1 ? at as Element : at.parentElement;
  return Number(el?.closest("[data-p]")?.getAttribute("data-p") ?? 0);
};

/** Where a highlight is now. The file can be another one since then, so its text is looked for near its place. */
export function placeOf(text: string, { start, end, text: marked }: Pick<Light, "start" | "end" | "text">): { start: number; end: number } | null {
  if (text.slice(start, end) === marked) return { start, end };
  const after = text.indexOf(marked, start), before = text.lastIndexOf(marked, start);
  const at = after < 0 || (before >= 0 && start - before < after - start) ? before : after;
  return at < 0 ? null : { start: at, end: at + marked.length };
}
