import { useEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Choose } from "../cards";
import { PasswordForm } from "../frame";
import { useMe } from "../me";
import { to } from "../route";
import { remember, settings, type Settings } from "../settings";
import type { Comic, Provider, Status } from "../types";

function PanelFinder() {
  const { data: s, error, reload } = useLoad<Status>("status");
  const { data: comics = [], reload: reloadComics } = useLoad<Comic[]>("comics");
  const [problem, setProblem] = useState("");
  // One at a time: while signed out, each one waits for the sign-in
  const busy = useRef(false);
  const poll = async () => { busy.current = true; await reload(); busy.current = false; };
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden && !busy.current) poll(); }, 3000);
    return () => clearInterval(timer);
  }, []);
  const act = async (path: string, body?: unknown) => {
    try {
      await api(path, { method: "POST", body });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await Promise.all([reload(), reloadComics()]);
  };
  const total = Object.values(s?.counts ?? {}).reduce((a, b) => a + b, 0), done = s?.counts.done ?? 0;
  const failed = comics.filter((c) => c.state === "failed" && !c.missing);
  const doing = !s ? "" : s.current ? `${s.current.title}: page ${s.current.pages_done} of ${s.current.page_count || "?"}`
    : total === done + (s.counts.failed ?? 0) ? "Nothing left to do" : s.running ? "Getting ready" : "Paused";
  const facts = s && [s.worker?.device && `Runs on ${s.worker.device}`,
    s.current && s.pages_per_minute && `${Math.round(s.pages_per_minute)} pages a minute`,
    s.missing && `${s.missing} files missing`].filter(Boolean).join(", ");
  return (
    <section>
      <h2>Panel finder</h2>
      {s && (
        <>
          <p aria-live="polite">{done} of {total} comics done. {doing}</p>
          <progress max={total || 1} value={done} aria-label="Comics done" />
          {facts && <p>{facts}</p>}
          {(s.worker?.warning || s.scan?.error) && <p class="problem">{[s.worker?.warning, s.scan?.error].filter(Boolean).join(" ")}</p>}
          <div class="actions">
            <button class="button" onClick={() => act("worker", { running: !s.running })}>{s.running ? "Pause" : "Start"}</button>
            <button class="button" disabled={s.scan?.active} onClick={() => act("scan")}>{s.scan?.active ? "Scanning" : "Scan library"}</button>
          </div>
        </>
      )}
      {(problem || error) && <p class="problem" role="alert">{problem || error}</p>}
      {!!failed.length && (
        <>
          <h3>Failed comics</h3>
          <ul>{failed.map((c) => (
            <li key={c.id}>
              <span><a href={to("comic", c.id)}>{c.title}</a><small>{c.error}</small></span>
              <button class="button" onClick={() => act(`comics/${c.id}/process`)}>Try again</button>
            </li>
          ))}</ul>
        </>
      )}
    </section>
  );
}

/** Where Match looks for details. The secrets are container settings, so this only turns providers on and off. */
function MatchProviders() {
  const { data, reload } = useLoad<Provider[]>("match/providers"), [problem, setProblem] = useState("");
  const turn = async (p: Provider, on: boolean) => {
    try {
      await api(`match/providers/${p.id}`, { method: "PUT", body: { on } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  return (
    <section>
      <h2>Match</h2>
      <p>Where Edit details can look for a comic’s details. Keys and passwords go in the container’s settings.</p>
      <ul class="rows">
        {(data ?? []).map((p) => (
          <li key={p.id}>
            <span>{p.name}<small>{p.ready ? "Ready" : `Needs ${p.needs.join(" and ")}`}</small></span>
            <label class="switch"><input type="checkbox" aria-label={`Use ${p.name}`} checked={p.on} disabled={!p.ready} onChange={(e) => turn(p, e.currentTarget.checked)} />{p.on ? "On" : "Off"}</label>
          </li>
        ))}
      </ul>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </section>
  );
}

export function SettingsPage() {
  const { me, refresh } = useMe();
  const [, redraw] = useState(settings), [problem, setProblem] = useState(""), [changed, setChanged] = useState(false);
  const change = (next: Partial<Settings>) => {
    remember(next);
    document.body.dataset.shelves = settings.shelves;
    redraw(settings);
  };
  const [whole, setWhole] = useState(me.whole_page), [unsaved, setUnsaved] = useState("");
  const showWhole = async (whole_page: boolean) => {
    setWhole(whole_page);
    try {
      await api("me/preferences", { method: "PUT", body: { whole_page } });
      setUnsaved("");
      await refresh();
    } catch (e) {
      setWhole(!whole_page);
      setUnsaved((e as Error).message);
    }
  };
  const signOut = async () => {
    try {
      await api("logout", { method: "POST" });
    } catch (e) {
      return setProblem((e as Error).message);
    }
    location.hash = "#/";
    location.reload();      // drops everything that was loaded
  };
  return (
    <div class="settings">
      <h1>Settings</h1>
      {me.admin && <PanelFinder />}
      {me.admin && <MatchProviders />}
      {me.admin && (
        <section>
          <h2>People and comics</h2>
          <ul class="rows">
            <li><span><a href="#/settings/users">Users</a><small>Who can sign in, and what they see</small></span></li>
            <li><span><a href="#/settings/tags">Tags</a><small>Mark comics, to show or hide them</small></span></li>
            <li><span><a href="#/settings/libraries">Libraries</a><small>The folders with comics</small></span></li>
          </ul>
        </section>
      )}
      <section>
        <h2>Reading</h2>
        <p>How a comic opens on this device.</p>
        <Choose label="Open comics in" value={settings.view} choices={{ panels: "Panels", full: "Full pages" }} onChange={(view) => change({ view })} />
        <div class="boxes">
          <label><input type="checkbox" checked={whole} onChange={(e) => showWhole(e.currentTarget.checked)} />Show the whole page after its last panel</label>
        </div>
        <p><small>For you, on every device. When you read by panel, each page is shown whole before the next one.</small></p>
        {unsaved && <p class="problem" role="alert">{unsaved}</p>}
      </section>
      <section>
        <h2>Shelves</h2>
        <p>The look of the shelves on Home.</p>
        <Choose label="Shelves" value={settings.shelves} choices={{ slate: "Slate", wood: "Wood" }} onChange={(shelves) => change({ shelves })} />
      </section>
      <section>
        <h2>Account</h2>
        <p>You are signed in as {me.name}.</p>
        {problem && <p class="problem" role="alert">{problem}</p>}
        <button class="button" onClick={signOut}>Sign out</button>
        <details onToggle={() => setChanged(false)}>
          <summary>Change password</summary>
          <PasswordForm name={me.name} onDone={() => setChanged(true)} />
          <p role="status">{changed && "Your password is changed. Other devices have to sign in again."}</p>
        </details>
      </section>
    </div>
  );
}
