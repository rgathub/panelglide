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
  const act = async (path: string, method: "POST" | "PUT" = "POST", body?: unknown) => {
    try {
      await api(path, { method, body });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await Promise.all([reload(), reloadComics()]);
  };
  const facts = s && [s.worker?.device && `Runs on ${s.worker.device}`,
    s.current && s.pages_per_minute && `${Math.round(s.pages_per_minute)} pages a minute`].filter(Boolean).join(", ");
  return (
    <section>
      <h2>Panel finder</h2>
      {facts && <p>{facts}</p>}
      {s?.worker?.warning && <p class="problem">{s.worker.warning}</p>}
      {(problem || error) && <p class="problem" role="alert">{problem || error}</p>}
      {s && !s.libraries.length && <p>There is no library yet. <a href="#/settings/libraries">Add one</a>, then start looking for panels in it here.</p>}
      <ul class="rows finder">
        {s?.libraries.map((l) => {
          const total = Object.values(l.counts).reduce((x, y) => x + y, 0), done = l.counts.done ?? 0, current = s.current?.library === l.id ? s.current : null;
          const doing = current ? `${current.title}: page ${current.pages_done} of ${current.page_count || "?"}`
            : total === done + (l.counts.failed ?? 0) ? (total ? "Nothing left to do" : "") : !l.running ? "Paused" : s.current ? "Waiting for another library" : "Getting ready";
          const failed = comics.filter((c) => c.library === l.id && c.state === "failed" && !c.missing);
          return (
            <li key={l.id} role="group" aria-label={l.name}>
              <span>
                {l.name}
                <small aria-live="polite">{[total ? `${done} of ${total} comics done.` : l.missing ? "No comics here now." : "No comics yet.", doing && `${doing}.`, l.missing && `${l.missing} ${l.missing === 1 ? "file" : "files"} missing.`].filter(Boolean).join(" ")}</small>
                {!!total && <progress max={total} value={done} aria-label={`Comics done in ${l.name}`} />}
                {l.error && <small class="problem">{l.error}</small>}
              </span>
              <div>
                <button type="button" class="button" aria-label={`${l.running ? "Pause" : "Start"} ${l.name}`} onClick={() => act(`libraries/${l.id}/finding`, "PUT", { running: !l.running })}>{l.running ? "Pause" : "Start"}</button>
                <button type="button" class="button" aria-label={`Scan ${l.name}`} disabled={l.scanning} onClick={() => act(`libraries/${l.id}/scan`)}>{l.scanning ? "Scanning" : "Scan"}</button>
              </div>
              {!!failed.length && (
                <div class="failed">
                  <h3>Failed comics</h3>
                  <ul class="rows">{failed.map((c) => (
                    <li key={c.id}>
                      <span><a href={to("comic", c.id)}>{c.title}</a><small>{c.error}</small></span>
                      <button type="button" class="button" aria-label={`Try ${c.title} again`} onClick={() => act(`comics/${c.id}/process`)}>Try again</button>
                    </li>
                  ))}</ul>
                </div>
              )}
            </li>
          );
        })}
      </ul>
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
