/** Around a page with covers: which comics are selected, the bar for them, and the menu of one. */
import { t } from "../i18n";
import type { ComponentChildren } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { focused, focusTitle, useReturn } from "../cards";
import { choose } from "../edit";
import { called } from "../library";
import { keepFocus } from "../focus";
import { useMe } from "../me";
import { openEdit } from "../opened";
import { Covers, nextOf, readable, touchOnly } from "../picking";
import { setFinished } from "../place";
import { to } from "../route";
import { StarPicker } from "../stars";
import type { Comic } from "../types";
import { Collect } from "./collections";
import { LookUpThem } from "./lookup";
import { AgePicker, KindsPicker, TagPicker } from "./tags";
import { DeleteThem } from "./trash";

const onlyLibrary = (all: Comic[]) => (all.every((c) => c.library === all[0]!.library) ? all[0]?.library ?? "" : null);
const begun = (c: Comic) => !!(c.place || c.finished);

/** Marks each, and says what went wrong with any. Goes on after one that failed. */
async function mark(comics: Comic[], finished: boolean) {
  const failed: Comic[] = [];
  let why = "";
  for (const c of comics) {
    try {
      await setFinished(c.id, finished);
    } catch (e) {
      failed.push(c);
      why = (e as Error).message;
    }
  }
  return failed.length ? t("{{what}} could not be marked: {{why}}", { what: called(failed), why }) : "";
}

type Marking = { comics: Comic[]; reload: () => Promise<void>; onDone?: () => void; /** A whole series: asks before finishing too, and calls this afterwards. */ all?: () => void };
/** The buttons for finished and unread. Those that are so already are left alone, so that they keep their date. */
export function Marks({ comics, reload, onDone, all }: Marking) {
  const [asking, setAsking] = useState<"" | "finished" | "unread">(""), [busy, setBusy] = useState(false), [problem, setProblem] = useState("");
  const unread = useReturn(asking === "unread"), finish = useReturn(asking === "finished"), open = comics.filter((c) => !c.finished), started = comics.filter(begun), one = !!onDone;
  useEffect(() => { if (!started.length) setAsking((now) => (now === "unread" ? "" : now)); }, [!started.length]);
  useEffect(() => { if (!open.length) setAsking((now) => (now === "finished" ? "" : now)); }, [!open.length]);
  const go = async (list: Comic[], finished: boolean) => {
    setAsking("");
    setBusy(true);
    const wrong = await mark(list, finished);
    setProblem(wrong);
    if (!wrong) onDone?.();
    await reload();       // first, or a second click would mark them again
    setBusy(false);
    if (!wrong) all?.();
  };
  return (
    <>
      {(!one || !!open.length) && asking !== "finished" && (
        <button type="button" class="button" ref={finish} disabled={busy || !open.length} onClick={() => (all ? setAsking("finished") : go(open, true))}>{all ? t("Mark all as finished") : t("Mark as finished")}</button>
      )}
      {asking === "finished" && !!open.length && (
        <p class="asking">
          <span>{t("{{what}} will count as finished today in Stats.", { what: called(open) })}</span>
          <button type="button" class="button" onClick={() => go(open, true)}>{t("Mark as finished")}</button>
          <button type="button" class="button" ref={focused} onClick={() => setAsking("")}>{t("Cancel")}</button>
        </p>
      )}
      {(!one || !!started.length) && asking !== "unread" && <button type="button" class="button" ref={unread} disabled={busy || !started.length} onClick={() => setAsking("unread")}>{all ? t("Mark all as unread") : t("Mark as unread")}</button>}
      {asking === "unread" && !!started.length && (
        <p class="asking">
          <span>{one ? t("This forgets your place.") : t("This forgets your place in {{what}}.", { what: called(started) })}</span>
          <button type="button" class="button" onClick={() => go(started, false)}>{t("Mark as unread")}</button>
          <button type="button" class="button" ref={focused} onClick={() => setAsking("")}>{t("Keep it")}</button>
        </p>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
    </>
  );
}

/** A small window with buttons. */
export function MenuWindow({ title, label = t("More for {{title}}", { title }), onClose, children }: { title: string; label?: string; onClose: () => void; children: ComponentChildren }) {
  const box = useRef<HTMLElement>(null), close = useRef(onClose);
  close.current = onClose;
  useLayoutEffect(() => {       // before a key can be pressed
    document.body.classList.add("windowed");
    box.current?.querySelector<HTMLElement>("button, a")?.focus();
    // On the document, as the focus is lost when what has it is disabled
    const keys = (e: KeyboardEvent) => {
      if (box.current!.closest("[inert]")) return;       // the sign-in form is over it
      if (e.key === "Escape") { e.preventDefault(); close.current(); } else keepFocus(e, box.current!);
    };
    document.addEventListener("keydown", keys);
    return () => { document.removeEventListener("keydown", keys); document.body.classList.remove("windowed"); };
  }, []);
  return (
    <div class="shade" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <section ref={box} class="cover-menu" role="dialog" aria-modal="true" tabIndex={-1} aria-label={label}>
        <header><h2>{title}</h2><button type="button" class="button icon" aria-label={t("Close")} onClick={onClose}>×</button></header>
        {children}
      </section>
    </div>
  );
}

type MenuProps = { title: string; comics: Comic[]; reload: () => Promise<void>; onClose: () => void; onSelect: () => void; children?: ComponentChildren };
function Menu({ title, comics, reload, onClose, onSelect, children }: MenuProps) {
  const { me } = useMe(), touch = touchOnly(), ids = comics.map((c) => c.id);
  if (comics.length > 1) {
    const next = nextOf(comics);
    return (
      <MenuWindow title={title} onClose={onClose}>
        {touch && next && <a class="button" href={to("read", next.id)}>{t("Read {{title}}", { title: next.title })}</a>}
        {touch && me.edit && <button type="button" class="button" onClick={() => choose(ids)}>{t("Edit details")}</button>}
        {touch && <button type="button" class="button" onClick={onSelect}>{t("Select")}</button>}
        <Marks comics={comics.filter((c) => !c.missing)} reload={reload} all={onClose} />
        <StarPicker comics={comics} onChange={reload} />
        <Collect comics={ids} library={onlyLibrary(comics)} onChange={reload} />
        {me.admin && <TagPicker comics={comics} onChange={reload} />}
        {me.admin && <AgePicker comics={comics} onChange={reload} />}
      </MenuWindow>
    );
  }
  const c = comics[0]!;
  return (
    <MenuWindow title={title} onClose={onClose}>
        {touch && readable(c) && <a class="button" href={to("read", c.id)}>{c.finished ? t("Read again") : c.place ? t("Continue reading") : t("Read")}</a>}
        {readable(c) && !!c.place && !c.finished && <a class="button" href={to("read", c.id, "start")}>{t("Read from beginning")}</a>}
        <a class="button" href={to("comic", c.id)}>{t("Go to its page")}</a>
        {touch && me.edit && <button type="button" class="button" onClick={() => openEdit(c.id)}>{t("Edit details")}</button>}
        {touch && <button type="button" class="button" onClick={onSelect}>{t("Select")}</button>}
        <Marks comics={[c]} reload={reload} onDone={onClose} />
        {children}
        <StarPicker comics={[c]} onChange={reload} />
        {me.edit && <button type="button" class="button" onClick={() => openEdit(c.id, undefined, "match")}>{t("Match")}</button>}
        <Collect comics={[c.id]} library={c.library} onChange={reload} />
        {me.admin && <TagPicker comics={[c]} onChange={reload} />}
        {me.admin && <AgePicker comics={[c]} onChange={reload} />}
    </MenuWindow>
  );
}

/** The button of the picker that is open in the bar for selected comics. */
const openPicker = () => document.querySelector<HTMLElement>(".selecting [aria-expanded=true]");

type Around = { comics: Comic[]; reload: () => Promise<void>; children: ComponentChildren; /** More for the menu of a comic. */ extra?: (c: Comic, close: () => void) => ComponentChildren; /** At the bottom, where the bar for selecting comes. */ note?: ComponentChildren };
/** `comics` are those on the screen, in their order: only they can be changed, so that nothing is changed unseen. */
export function Covering({ comics, reload, children, extra, note }: Around) {
  const { me } = useMe(), [picked, setPicked] = useState<Set<string> | null>(null), [menu, setMenu] = useState<{ holder: string; ids: string[]; title: string } | null>(null);
  const last = useRef<HTMLElement | null>(null), opener = useRef<HTMLElement | null>(null);
  const select = (on: boolean) => { last.current = null; setPicked(on ? new Set() : null); };
  const toggle = (holder: HTMLElement, through: boolean) => {
    const own = holder.dataset.ids!.split(" ");
    let ids = own, on = !(picked && own.every((id) => picked.has(id)));
    if (through && picked && last.current?.isConnected) {
      const all = [...document.querySelectorAll<HTMLElement>("main [data-ids]")];
      const [from, to] = [all.indexOf(last.current), all.indexOf(holder)].sort((a, b) => a - b) as [number, number];
      ids = all.slice(from, to + 1).flatMap((h) => h.dataset.ids!.split(" "));
      on = true;
    }
    last.current = holder;
    setPicked((before) => {
      const next = new Set(before);
      for (const id of ids) if (on) next.add(id); else next.delete(id);
      return next;
    });
  };
  const selecting = !!picked;
  useEffect(() => {
    if (!selecting) return;
    const stop = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || (e.target as Element).closest?.("input:not([type=checkbox]), select, textarea")) return;
      const open = openPicker();
      if (!open) return select(false);
      open.click();      // first only what is open in the bar
      open.focus();
    };
    document.addEventListener("keydown", stop);
    return () => document.removeEventListener("keydown", stop);
  }, [selecting]);

  const unique = [...new Map(comics.map((c) => [c.id, c])).values()];       // Home can have one on two shelves
  const chosen = picked ? unique.filter((c) => picked.has(c.id)) : [], opened = new Set(menu?.ids), more = unique.filter((c) => opened.has(c.id));
  // What was chosen can leave the list, as when it got the rating or tag it lacked, and the button pressed goes with it
  const done = useRef<HTMLButtonElement>(null), had = useRef(false);
  useEffect(() => {
    if (picked && had.current && !chosen.length && document.activeElement === document.body) done.current?.focus();
    had.current = !!chosen.length;
  }, [chosen.length]);
  // It can leave the page through its own menu, as from a collection
  useEffect(() => { if (menu && !more.length) { setMenu(null); focusTitle(); } }, [menu, !more.length]);
  const close = () => { if (opener.current?.isConnected) opener.current.focus(); setMenu(null); };
  return (
    <Covers.Provider value={{ picked, toggle, select, menu: menu && menu.holder, openMenu: (holder, ids, title) => { opener.current = document.activeElement as HTMLElement | null; setMenu({ holder, ids, title }); } }}>
      {children}
      {!picked && note}
      {picked && (
        <div class="selecting" role="group" aria-label={t("Selected comics")} onClickCapture={(e) => {
          // One picker at a time
          if ((e.target as Element).closest("[aria-expanded=false]")) openPicker()?.click();
        }}>
          <p role="status">{t("{{count}} selected", { count: chosen.length })}</p>
          <button type="button" class="button" disabled={!unique.length} onClick={() => setPicked(new Set(chosen.length < unique.length ? unique.map((c) => c.id) : []))}>
            {chosen.length < unique.length ? t("Select all {{count}}", { count: unique.length }) : t("Select none")}</button>
          {me.edit && <button type="button" class="button" disabled={!chosen.length} onClick={() => choose(chosen.map((c) => c.id))}>{t("Edit details")}</button>}
          {me.edit && <LookUpThem comics={chosen.map((c) => c.id)} />}
          {me.admin && <TagPicker comics={chosen} onChange={reload} />}
          {me.admin && <AgePicker comics={chosen} onChange={reload} />}
          {me.admin && <KindsPicker comics={chosen} onChange={reload} />}
          <StarPicker comics={chosen} onChange={reload} />
          <Collect comics={chosen.map((c) => c.id)} library={onlyLibrary(chosen)} onChange={reload} />
          <Marks comics={chosen} reload={reload} />
          {me.admin && <DeleteThem comics={chosen} onChange={reload} />}
          <button type="button" class="button" ref={done} onClick={() => select(false)}>{t("Done")}</button>
        </div>
      )}
      {menu && !!more.length && <Menu key={menu.holder} title={menu.title} comics={more} reload={reload} onClose={close} onSelect={() => { setMenu(null); setPicked(new Set(more.map((c) => c.id))); }}>{more.length === 1 && extra?.(more[0]!, close)}</Menu>}
    </Covers.Provider>
  );
}
