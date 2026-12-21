/** Tab stays inside `box`, for a window over the page. */
export function keepFocus(e: KeyboardEvent, box: HTMLElement) {
  if (e.key !== "Tab") return;
  const all = [...box.querySelectorAll<HTMLElement>("button:not([disabled]), [href], input:not([disabled]), textarea, select, [tabindex='0']")]
    .filter((el) => el.offsetParent !== null);
  const [first, last] = [all[0], all[all.length - 1]];
  if (!box.contains(document.activeElement)) { e.preventDefault(); first?.focus(); }
  else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last?.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
}
