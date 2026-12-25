/** Choosing the look of the app, and making one. */
import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "../api";
import { Asking } from "../cards";
import { asText, fromText, LOOK_NAMES, LOOKS, mended, type Own, shades, unreadable } from "../looks";
import { useMe } from "../me";
import { lookNow, settings, tryOn, wear } from "../settings";
import { share } from "../travel";

/** Slate and Wood are in style.css, so their small pictures have these. */
const SMALL: Record<string, Own> = {
  slate: { name: "Slate", background: "#262b34", text: "#eeebe3", accent: "#8fd0ea", shelf: "#3d4654" },
  wood: { name: "Wood", background: "#2c221a", text: "#f3ebdf", accent: "#ecbb76", shelf: "#8f653c" },
};
const names = (): Record<string, string> => ({ ...LOOK_NAMES, ...Object.fromEntries(Object.entries(settings.looks).map(([id, l]) => [id, l.name])) });
/** Only what someone can choose. The rest of a look that comes with the app would stay as it is under other colors. */
function colorsOf(id: string): Own {
  const { background, text, accent, shelf } = settings.looks[id] ?? SMALL[id] ?? (LOOKS as Record<string, Omit<Own, "name">>)[id]!;
  return { name: names()[id]!, background, text, accent, shelf };
}

function Preview({ id }: { id: string }) {
  const s = shades(id in LOOKS ? (LOOKS as Record<string, Parameters<typeof shades>[0]>)[id]! : colorsOf(id));
  return (
    <span class="look-small" aria-hidden="true" style={{ background: s["--bg"], borderColor: s["--ledge"] }}>
      <i style={{ background: s["--frame"] }} /><b style={{ background: s["--accent"] }} /><b style={{ background: s["--text"] }} /><b style={{ background: s["--soft"] }} /><u style={{ background: s["--shelf"] }} />
    </span>
  );
}

const COLORS = { background: t("Background"), text: t("Text"), accent: t("Buttons and links"), shelf: t("Shelf") } as const;

function Making({ start, id, onDone }: { start: Own; /** Changes this one. */ id?: string; onDone: (id?: string) => Promise<void> }) {
  const [look, setLook] = useState(start), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false), first = useRef<HTMLInputElement>(null);
  const hard = unreadable(look);
  useEffect(() => { first.current?.focus(); return () => tryOn(); }, []);
  useEffect(() => tryOn(look), [look]);
  const save = async () => {
    setBusy(true);
    try {
      const done = id ? (await api(`me/looks/${id}`, { method: "PUT", body: look }), id) : (await api<{ id: string }>("me/looks", { method: "POST", body: look })).id;
      await onDone(done);
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };
  return (
    // While the colors are hard to read, this form has the nearest that can be read, or nobody would find the way back
    <form class="look-making" style={hard.length ? { ...shades(mended(look)), color: "var(--text)", background: "var(--bg)" } : undefined} aria-label={id ? t("Change look") : t("New look")} onSubmit={(e) => { e.preventDefault(); if (!hard.length) void save(); }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); void onDone(); } }}>
      <label class="named">{t("Name")}<input ref={first} class="field" value={look.name} maxLength={60} required onInput={(e) => setLook({ ...look, name: e.currentTarget.value })} /></label>
      <div class="look-colors">
        {(Object.entries(COLORS) as [keyof typeof COLORS, string][]).map(([key, name]) => (
          <label key={key}><input type="color" value={look[key]} onInput={(e) => setLook({ ...look, [key]: e.currentTarget.value.toLowerCase() })} />{name}</label>
        ))}
      </div>
      <p><small>{t("The app shows the colors as you choose. The others are worked out from these four.")}</small></p>
      <div role="status">{!!hard.length && (
        <p class="hard">{hard.length === 2 ? t("Text, buttons and links are hard to read with these colors.") : hard[0] === "text" ? t("Text is hard to read with these colors.") : t("Buttons and links are hard to read with these colors.")}{" "}
          <button type="button" class="button" onClick={() => setLook(mended(look))}>{t("Use the nearest that can be read")}</button></p>
      )}</div>
      <div class="actions">
        <button class="button main" disabled={busy || !!hard.length || !look.name.trim()}>{t("Save look")}</button>
        <button type="button" class="button" onClick={() => onDone()}>{t("Cancel")}</button>
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </form>
  );
}

export function Looks() {
  const { refresh } = useMe(), [, redraw] = useState(0);
  const [making, setMaking] = useState<{ start: Own; id?: string } | null>(null), [adding, setAdding] = useState(false), [said, setSaid] = useState(""), [problem, setProblem] = useState("");
  const text = useRef<HTMLInputElement>(null), opener = useRef<HTMLButtonElement>(null);
  const change = (next: Parameters<typeof share>[0]) => { share(next); wear(); setSaid(""); redraw((n) => n + 1); };
  const all = names(), now = lookNow(settings, matchMedia("(prefers-color-scheme: dark)").matches), mine = settings.looks[now];
  const back = () => setTimeout(() => opener.current?.focus());
  const done = async (id?: string) => {
    if (id) {
      await refresh();       // it brings the look
      change(settings.follow ? {} : { shelves: id });
    }
    setMaking(null);
    back();
  };
  if (making) return <Making start={making.start} id={making.id} onDone={done} />;
  const add = () => {
    const found = fromText(text.current!.value);
    if (!found) return setProblem(t("This is not a look. It starts with “PanelGlide look:” and has four colors."));
    setProblem("");
    setAdding(false);
    setMaking({ start: found });
  };
  const copy = async () => {
    const line = asText(mine!);
    const copied = navigator.clipboard ? await navigator.clipboard.writeText(line).then(() => true, () => false) : false;
    setSaid(copied ? t("Copied") : line);       // browsers have no clipboard on plain http
  };
  const pick = (label: string, key: "day" | "night") => (
    <label>{label}<select value={settings[key] in all ? settings[key] : "slate"} onChange={(e) => change({ [key]: e.currentTarget.value })}>{Object.entries(all).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
  );
  return (
    <>
      {settings.follow ? <div class="look-pair">{pick(t("While this device is light"), "day")}{pick(t("While this device is dark"), "night")}</div> : (
        <div class="looks" role="group" aria-label={t("Look")}>
          {Object.entries(all).map(([id, name]) => <button key={id} type="button" aria-pressed={id === now} onClick={() => change({ shelves: id })}><Preview id={id} />{name}</button>)}
        </div>
      )}
      <div class="boxes"><label><input type="checkbox" checked={settings.follow} onChange={(e) => change({ follow: e.currentTarget.checked })} />{t("Follow the light and dark mode of this device")}</label></div>
      <div class="actions">
        <button type="button" class="button" ref={opener} onClick={() => setMaking({ start: { ...colorsOf(now === "wood" ? "slate" : now), name: "" } })}>{t("Make your own")}</button>
        <button type="button" class="button" aria-expanded={adding} onClick={() => { setAdding(!adding); setProblem(""); }}>{t("Add from text")}</button>
        {mine && <button type="button" class="button" onClick={() => setMaking({ start: mine, id: now })}>{t("Change {{name}}", { name: mine.name })}</button>}
        {mine && <button type="button" class="button" onClick={copy}>{t("Copy {{name}} as text", { name: mine.name })}</button>}
        {mine && <Asking button={t("Delete {{name}}", { name: mine.name })} sure={t("Delete the look")} onYes={async () => { await api(`me/looks/${now}`, { method: "DELETE" }); await refresh(); change({}); }}>{t("The app then shows Slate.")}</Asking>}
      </div>
      {adding && (
        <form class="look-adding" onSubmit={(e) => { e.preventDefault(); add(); }}>
          <input ref={(el) => { if (el && text.current !== el) el.focus(); text.current = el; }} class="field" aria-label={t("Look as text")} placeholder={t("PanelGlide look: …")} spellcheck={false} />
          <button class="button main">{t("Add")}</button>
        </form>
      )}
      <p role="status" class="look-said">{said}</p>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </>
  );
}
