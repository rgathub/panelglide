/** Edit details as a window over the page it was opened from, with tabs, and previous and next through that page's list. */
import { t } from "../i18n";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { keepFocus } from "../focus";
import { firstTab, neighbours, openedFor } from "../opened";
import { dropGuard, goTo, replace, to } from "../route";
import { EditComic, type Tab } from "./edit";

const TABS: [Tab, string][] = [["details", t("Details")], ["cover", t("Cover")], ["match", t("Match")], ["files", t("Files")]];

export function EditWindow({ id }: { id: string }) {
  const opened = openedFor(id), { previous, next } = neighbours(opened, id);
  const [tab, setTab] = useState<Tab>(firstTab), [title, setTitle] = useState(""), changed = useRef(false);
  const [asking, setAsking] = useState<(() => void) | null>(null);
  const box = useRef<HTMLElement>(null), keep = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    document.body.classList.add("windowed");
    return () => document.body.classList.remove("windowed");
  }, []);
  useLayoutEffect(() => {       // before a key can be pressed
    changed.current = false;       // until the next comic's form says otherwise
    box.current?.querySelector<HTMLElement>("[role=tab][aria-selected=true]")?.focus();
  }, [id]);
  useEffect(() => { if (asking) keep.current?.focus(); }, [asking]);

  /** Goes on, asking first when something is not saved. */
  const attempt = (go: () => void) => {
    if (!changed.current) return go();
    setAsking(() => () => { dropGuard(); changed.current = false; go(); });
  };
  const step = (other?: string) => other && attempt(() => replace(to("edit", other)));
  const close = () => attempt(() => goTo(opened.from));

  const keys = (e: KeyboardEvent) => {
    if (e.key === "Escape" && !asking) {
      e.preventDefault();
      close();
    } else keepFocus(e, box.current!);
  };
  const tabKeys = (e: KeyboardEvent, at: number) => {
    const by = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!by) return;
    const [name] = TABS[(at + by + TABS.length) % TABS.length]!;
    setTab(name);
    box.current?.querySelector<HTMLElement>(`#tab-${name}`)?.focus();
  };

  return (
    <div class="shade">
      <section ref={box} class={opened.ids.length ? "edit-window stepped" : "edit-window"} role="dialog" aria-modal="true" aria-labelledby="edit-heading" onKeyDown={keys}>
        <header>
          <div>
            <h1 id="edit-heading">{t("Edit details")}</h1>
            {title && <p class="which">{title}</p>}
          </div>
          {!!opened.ids.length && (
            <>
              <button type="button" class="button step previous" title={t("Previous")} aria-label={t("Previous comic")} disabled={!previous} onClick={() => step(previous)}>‹</button>
              <button type="button" class="button step next" title={t("Next")} aria-label={t("Next comic")} disabled={!next} onClick={() => step(next)}>›</button>
            </>
          )}
          <button type="button" class="button step" aria-label={t("Close the window")} onClick={close}>×</button>
        </header>
        <div role="tablist" class="tabs" aria-label={t("Edit details")}>
          {TABS.map(([name, label], at) => (
            <button type="button" role="tab" id={`tab-${name}`} key={name} aria-selected={tab === name} aria-controls="edit-tab" tabIndex={tab === name ? 0 : -1}
              onClick={() => setTab(name)} onKeyDown={(e) => tabKeys(e, at)}>{label}</button>
          ))}
        </div>
        <div id="edit-tab" role="tabpanel" aria-labelledby={`tab-${tab}`} class="pane">
          <EditComic key={id} id={id} tab={tab} onTab={setTab} from={opened.from} changed={changed} onTitle={setTitle} />
        </div>
        {asking && (
          <div class="asking leaving" role="alertdialog" aria-label={t("Leave without saving?")}>
            <span>{t("Your changes are not saved.")}</span>
            <button type="button" class="button" ref={keep} onClick={() => setAsking(null)}>{t("Keep editing")}</button>
            <button type="button" class="button" onClick={() => { const go = asking; setAsking(null); go(); }}>{t("Leave without saving")}</button>
          </div>
        )}
      </section>
    </div>
  );
}
