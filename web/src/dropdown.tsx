/** A button that opens a menu. A row of it can lead to more, which come beside it, or in its place on a narrow screen. */
import { t } from "./i18n";
import type { ComponentChildren } from "preact";
import { useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import { plain, suggest } from "./library";
import { touchOnly } from "./picking";

export type Choice = { key: string; name: string; /** Left out for what is not on or off. */ checked?: boolean; /** In place of the tick. */ mark?: string; pick: () => void };
export type Category = { key: string; name: string; /** What is chosen in it. */ now?: string; /** The label of the box to type in, when there are many. */ find: string; choices: () => Choice[]; /** Above them. */ form?: (done: () => void) => ComponentChildren };

/** More are found by typing, and no more than so many are drawn. */
const MANY = 12, MOST = 200;
const GAP = 4, EDGE = 8, HOVER = 120;
const narrow = () => matchMedia("(max-width: 720px)").matches;
const itemsOf = (box: HTMLElement | null) => [...(box?.querySelectorAll<HTMLElement>("[role^=menuitem]") ?? [])];
const isLetter = (e: KeyboardEvent) => e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey;

function Row({ one, single, done }: { one: Choice; /** One of them is always chosen. */ single?: boolean; done: () => void }) {
  const on = one.checked !== undefined;
  return (
    <button type="button" class="drop-row" tabIndex={-1} data-key={one.key} role={!on ? "menuitem" : single ? "menuitemradio" : "menuitemcheckbox"} aria-checked={on ? one.checked : undefined} onClick={() => { done(); one.pick(); }}>
      <span>{one.name}</span>{one.checked && <b aria-hidden="true">{one.mark ?? "✓"}</b>}
    </button>
  );
}

type Props = { /** What it is for, and what it is set to. */ label: string; now: string; /** It is set to something. */ active?: boolean; rows: (Choice | Category)[]; single?: boolean };
export function Dropdown({ label, now, active, rows, single }: Props) {
  // `entered` counts up when the focus is to go into what a row leads to. Pointing at the row only shows it
  const [open, setOpen] = useState(false), [sub, setSub] = useState<{ key: string; entered: number } | null>(null);
  const box = useRef<HTMLDivElement>(null), button = useRef<HTMLButtonElement>(null), first = useRef<HTMLDivElement>(null), second = useRef<HTMLDivElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined), left = useRef("");
  const category = open && sub ? rows.find((r): r is Category => "choices" in r && r.key === sub.key) : undefined, instead = !!category && narrow();

  const close = (focus = true) => { clearTimeout(timer.current); left.current = ""; setOpen(false); setSub(null); if (focus) button.current?.focus({ preventScroll: true }); };
  const enter = (key: string) => { clearTimeout(timer.current); setSub((s) => ({ key, entered: (s?.entered ?? 0) + 1 })); };
  const back = () => { left.current = sub?.key ?? ""; setSub(null); };
  const point = (row: HTMLElement, key: string | null) => {
    clearTimeout(timer.current);
    if (narrow()) return;
    // Not at once: the pointer crosses other rows on its way to what is beside them
    timer.current = setTimeout(() => {
      if ([...(second.current?.querySelectorAll("input") ?? [])].some((i) => i.value)) return;       // someone is typing there
      row.focus({ preventScroll: true });
      setSub((s) => (key === null ? null : s?.key === key ? s : { key, entered: 0 }));
    }, HOVER);
  };

  useLayoutEffect(() => {       // before anything can be pressed
    if (!open) return;
    const width = innerWidth, outside = (e: Event) => { if (!box.current?.contains(e.target as Node)) close(false); };
    const resized = () => { if (innerWidth !== width) close(false); };       // not when the keyboard of a phone comes up
    document.addEventListener("pointerdown", outside);
    addEventListener("resize", resized);
    return () => { document.removeEventListener("pointerdown", outside); removeEventListener("resize", resized); clearTimeout(timer.current); };
  }, [open]);

  useLayoutEffect(() => {
    const panel = first.current;
    if (!panel) return;
    const at = button.current!.getBoundingClientRect(), wide = document.documentElement.clientWidth;
    panel.style.left = `${Math.max(EDGE, Math.min(at.left, wide - panel.offsetWidth - EDGE)) - at.left}px`;
    panel.style.maxHeight = `${Math.max(220, roomBelow(at.bottom))}px`;
    const rows = itemsOf(panel);
    (rows.find((r) => r.dataset.key === left.current) || (single && rows.find((r) => r.ariaChecked === "true")) || rows[0])?.focus({ preventScroll: true });
    if (left.current) document.activeElement?.scrollIntoView({ block: "nearest" });
    left.current = "";
  }, [open, instead]);

  useLayoutEffect(() => {
    const panel = second.current;
    if (!panel || !category) return;
    const at = button.current!.getBoundingClientRect(), wide = document.documentElement.clientWidth, top = at.bottom + GAP, room = Math.max(220, roomBelow(at.bottom));
    panel.style.maxHeight = `${room}px`;
    if (instead) panel.style.left = `${Math.max(EDGE, Math.min(at.left, wide - panel.offsetWidth - EDGE)) - at.left}px`;
    else {
      const main = first.current!.getBoundingClientRect(), row = itemsOf(first.current).find((r) => r.dataset.key === category.key)!.getBoundingClientRect(), width = panel.offsetWidth;
      const x = main.right + width + EDGE <= wide ? main.right - 1 : Math.max(EDGE, main.left - width + 1);
      panel.style.left = `${x - at.left}px`;
      // Beside its row, or higher if it is long
      panel.style.top = `${Math.max(top, Math.min(row.top - 5, top + room - panel.offsetHeight)) - at.top}px`;
    }
  }, [category?.key, instead]);

  useLayoutEffect(() => {
    if (!category) {
      if (left.current) itemsOf(first.current).find((r) => r.dataset.key === left.current)?.focus({ preventScroll: true });
      if (first.current) left.current = "";
      return;
    }
    if (!sub!.entered) return;
    const panel = second.current!, rows = itemsOf(panel), touch = touchOnly();       // where a box to type in would bring up the keyboard
    ((!touch && panel.querySelector<HTMLElement>("input")) || rows.find((r) => r.ariaChecked === "true") || rows[0])?.focus({ preventScroll: true });
    document.activeElement?.scrollIntoView({ block: "nearest" });
  }, [category?.key, sub?.entered]);

  const keys = (e: KeyboardEvent) => {
    const target = e.target as HTMLElement, inside = !!second.current?.contains(target), panel = inside ? second.current : first.current, typing = target instanceof HTMLInputElement;
    const rows = itemsOf(panel), at = rows.indexOf(target.closest<HTMLElement>("[role^=menuitem]")!);
    const go = (n: number) => { const row = rows[(n + rows.length) % rows.length]; row?.focus({ preventScroll: true }); row?.scrollIntoView({ block: "nearest" }); };
    if (e.key === "Escape") inside ? back() : close();
    else if (e.key === "ArrowDown") go(at + 1);
    else if (e.key === "ArrowUp") go(at < 0 ? -1 : at - 1);
    else if (e.key === "Home" && !typing) go(0);
    else if (e.key === "End" && !typing) go(-1);
    else if (e.key === "ArrowLeft" && inside && !typing) back();
    else if (e.key === "ArrowRight" && !inside && target.ariaHasPopup) enter(target.dataset.key!);
    else if (e.key === "Tab" && at >= 0) return close();       // and on from the button
    else if (isLetter(e) && !typing) {
      const box = panel?.querySelector<HTMLInputElement>("input[type=search]");
      if (box) return box.focus();       // the letter goes into it
      const next = [...rows.slice(at + 1), ...rows.slice(0, at + 1)].find((r) => plain(r.textContent!).startsWith(plain(e.key)));
      if (next) go(rows.indexOf(next));
    } else return;
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <div class="drop" ref={box} onFocusOut={(e) => { if (open && e.relatedTarget && !box.current!.contains(e.relatedTarget as Node)) close(false); }}>
      <button type="button" ref={button} class="button drop-button" aria-haspopup="menu" aria-expanded={open} aria-label={`${label}: ${now}`} data-active={active || undefined}
        onClick={() => (open ? close() : setOpen(true))} onKeyDown={(e) => {
          if (e.key === "ArrowDown" && !open) setOpen(true);
          else if (e.key === "Escape" && open) close();       // Shift and Tab lead here from a box to type in
          else return;
          e.preventDefault();
          e.stopPropagation();
        }}>
        <span>{now}</span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && !instead && (
        <div class="drop-panel" ref={first} role="menu" aria-label={label} onKeyDown={keys}>
          {rows.map((r) => ("choices" in r ? (
            <button key={r.key} type="button" class="drop-row" tabIndex={-1} data-key={r.key} role="menuitem" aria-haspopup="menu" aria-expanded={category === r}
              data-active={r.now ? true : undefined} onClick={() => enter(r.key)} onPointerEnter={(e) => { if (e.pointerType === "mouse") point(e.currentTarget, r.key); }}>
              <span>{r.name}</span>{r.now && <small>{r.now}</small>}<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
            </button>
          ) : (
            <div key={r.key} role="none" onPointerEnter={(e) => { if (e.pointerType === "mouse") point(e.currentTarget.querySelector("button")!, null); }}><Row one={r} single={single} done={close} /></div>
          )))}
        </div>
      )}
      {category && (
        <div class="drop-panel" ref={second} onKeyDown={keys} onPointerEnter={() => clearTimeout(timer.current)}>
          {instead && <button type="button" class="drop-row drop-back" aria-label={t("Back")} onClick={back}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg><span>{category.name}</span></button>}
          {category.form?.(close)}
          <Choices key={category.key} of={category} done={close} />
        </div>
      )}
    </div>
  );
}

/** How high a menu can be under this. On a phone the bar of the app is at the bottom. */
const roomBelow = (y: number) => innerHeight - y - GAP - 12 - (narrow() ? 66 : 0);

function Choices({ of, done }: { of: Category; done: () => void }) {
  const [text, setText] = useState(""), all = of.choices(), names = all.map((c) => c.name).join("\n");
  const { some, more } = useMemo(() => {
    if (!text.trim()) return { some: null, more: Math.max(0, all.length - MOST) };
    const { names, more } = suggest(all.map((c) => c.name), text, MOST);
    return { some: names, more };
  }, [names, text]);
  const byName = new Map(all.map((c) => [c.name, c])), shown = some ? some.map((n) => byName.get(n)!) : all.slice(0, MOST);
  return (
    <>
      {all.length > MANY && (
        <input type="search" class="field drop-find" autocomplete="off" aria-label={of.find} placeholder={of.find} onInput={(e) => setText(e.currentTarget.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); if (text.trim() && shown[0]) { done(); shown[0].pick(); } } }} />
      )}
      <div role="menu" aria-label={of.name}>{shown.map((c) => <Row key={c.key} one={c} done={done} />)}</div>
      {all.length > MANY && <p role="status">{!shown.length ? t("Nothing found") : more ? t("{{count}} more. Type to find them", { count: more }) : ""}</p>}
    </>
  );
}
