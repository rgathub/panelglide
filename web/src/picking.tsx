/** What every cover can do besides opening its comic: its buttons, and being selected. The page around it is a `Covering`. */
import { t } from "./i18n";
import { createContext, type ComponentChildren } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";
import { useMe } from "./me";
import { openEdit } from "./opened";
import { to } from "./route";
import type { Comic } from "./types";

type CoversValue = {
  /** While selecting. */ picked: Set<string> | null;
  /** Ticks or unticks a holder's comics, and starts selecting. With `through`, ticks all from the last one to here. */
  toggle: (holder: HTMLElement, through: boolean) => void;
  select: (on: boolean) => void;
  /** The comic whose menu is open. */ menu: string | null; openMenu: (id: string) => void;
};
export const Covers = createContext<CoversValue | null>(null);

/** Nothing can point at a cover here, so its menu button always shows. */
export const touchOnly = () => matchMedia("(hover: none)").matches;
export const readable = (c: Comic) => !c.missing && c.state !== "failed";

const HOLD = 450, MOVED = 10;
const Icon = ({ path }: { path: string }) => <svg viewBox="0 0 24 24" aria-hidden="true"><path d={path} /></svg>;
const PLAY = "M8 5v14l11-7z", PENCIL = "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3", DOTS = "M12 5v.01M12 12v.01M12 19v.01";
export const Dots = () => <span class="dots"><Icon path={DOTS} /></span>;

/** Around a cover, or several as one when there is no `comic`: those can only be selected. */
export function Holder({ ids, name, comic: c, children }: { ids: string[]; name: string; comic?: Comic; children: ComponentChildren }) {
  const covers = useContext(Covers), { me } = useMe(), [near, setNear] = useState(false);
  const box = useRef<HTMLDivElement>(null), press = useRef<{ x: number; y: number; timer: ReturnType<typeof setTimeout> } | null>(null), held = useRef(false), tapping = useRef(false);
  useEffect(() => () => clearTimeout(press.current?.timer), []);
  if (!covers) return <div class="holder">{children}</div>;
  const { picked, toggle, menu, openMenu } = covers, selecting = !!picked, on = selecting && ids.every((id) => picked.has(id));
  const release = () => { if (press.current) clearTimeout(press.current.timer); press.current = null; };
  const shown = near || (!!c && menu === c.id);
  return (
    <div ref={box} class={`holder${c ? " one" : ""}${selecting ? " selecting-it" : ""}${on ? " on" : ""}`} data-ids={ids.join(" ")}
      onPointerEnter={(e) => { if (e.pointerType === "mouse") setNear(true); }}
      onPointerLeave={() => { release(); if (!box.current?.querySelector(":focus-visible")) setNear(false); }}
      // Not during a tap: the buttons would come between the finger and the link
      onFocusIn={() => { if (!tapping.current) setNear(true); }}
      onFocusOut={(e) => { if (!box.current?.contains(e.relatedTarget as Node | null) && !box.current?.matches(":hover")) setNear(false); }}
      onPointerDown={(e) => {
        held.current = false;
        tapping.current = e.pointerType !== "mouse";
        release();
        if (e.pointerType === "mouse" || selecting || (e.target as Element).closest("button")) return;
        press.current = { x: e.clientX, y: e.clientY, timer: setTimeout(() => {
          press.current = null;
          if (!box.current) return;       // it left the page before the effect above ran
          held.current = true;
          toggle(box.current, false);
        }, HOLD) };
      }}
      onPointerMove={(e) => { if (press.current && Math.hypot(e.clientX - press.current.x, e.clientY - press.current.y) > MOVED) release(); }}
      onPointerUp={release} onPointerCancel={() => { release(); tapping.current = false; }}
      onContextMenu={(e) => { if (held.current || press.current) e.preventDefault(); }}
      onDragStart={(e) => { if (held.current || press.current) e.preventDefault(); }}
      onClick={(e) => {
        tapping.current = false;
        if (held.current) {       // the finger that started the selecting comes up
          held.current = false;
          e.preventDefault();
        } else if (selecting && !(e.target instanceof HTMLInputElement)) toggle(box.current!, e.shiftKey);
      }}>
      <div inert={selecting}>{children}</div>
      {(selecting || (shown && !!c && !touchOnly())) && (
        <input type="checkbox" aria-label={name} checked={on} onClick={(e) => toggle(box.current!, e.shiftKey)} />
      )}
      {c && !selecting && (shown || touchOnly()) && (
        <div class="cover-buttons">
          {shown && !touchOnly() && readable(c) && (
            <button type="button" class="read" aria-label={t("Read {{title}}", { title: c.title })} title={t("Read")} onClick={() => { location.hash = to("read", c.id); }}><Icon path={PLAY} /></button>
          )}
          {shown && !touchOnly() && me.edit && (
            <button type="button" class="edit" aria-label={t("Edit {{title}}", { title: c.title })} title={t("Edit details")} onClick={() => openEdit(c.id)}><Icon path={PENCIL} /></button>
          )}
          <button type="button" class="menu" aria-label={t("More for {{title}}", { title: c.title })} title={t("More")} aria-haspopup="dialog" onClick={() => openMenu(c.id)}><Icon path={DOTS} /></button>
        </div>
      )}
    </div>
  );
}

/** Starts and stops selecting. */
export function SelectButton() {
  const { picked, select } = useContext(Covers)!;
  return <button type="button" class="button by-select" aria-pressed={!!picked} onClick={() => select(!picked)}>{t("Select")}</button>;
}
