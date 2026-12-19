const $ = (id) => document.getElementById(id);
let running = false, comics = [];

async function api(path, options = {}) {
  if (options.body) options.headers = { "Content-Type": "application/json" };
  const response = await fetch("/api/" + path, options);
  if (response.status === 401 && path !== "login") show(false);
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || response.statusText);
  return response.status === 200 ? response.json() : null;
}

function show(signedIn) {
  $("login").hidden = signedIn;
  $("status").hidden = !signedIn;
}

function stateText(c) {
  if (c.missing) return "file missing";
  if (c.state === "failed") return `failed: ${c.error}`;
  return c.state === "done" && c.unsure_pages ? `done, ${c.unsure_pages} unsure` : c.state;
}

function drawComics() {
  const find = $("find").value.toLowerCase();
  const shown = comics.filter((c) => `${c.title} ${c.series} ${c.authors}`.toLowerCase().includes(find));
  $("comics").replaceChildren(...shown.map((c) => {
    const row = document.createElement("tr");
    row.append(...[c.title, c.page_count || "", stateText(c)].map((text) => {
      const cell = document.createElement("td");
      cell.textContent = text;
      return cell;
    }));
    return row;
  }));
}

async function refresh() {
  try {
    const s = await api("status");
    show(true);
    running = s.running;
    const total = Object.values(s.counts).reduce((a, b) => a + b, 0), done = s.counts.done || 0;
    $("summary").textContent = `${done} of ${total} comics processed` + (s.counts.failed ? `, ${s.counts.failed} failed` : "");
    $("bar").max = total || 1;
    $("bar").value = done;
    $("detail").textContent = [
      s.current ? `${s.current.title}: page ${s.current.pages_done} of ${s.current.page_count || "?"}`
        : running ? "Waiting for comics" : "Paused",
      s.worker?.device && `Device: ${s.worker.device}`,
      s.pages_per_minute && `${Math.round(s.pages_per_minute)} pages a minute`,
      s.scan?.active && "Scanning the library",
    ].filter(Boolean).join(" · ");
    $("warning").textContent = [s.worker?.warning, s.scan?.error].filter(Boolean).join(" ");
    $("toggle").textContent = running ? "Pause" : "Start";
    comics = await api("comics");
    drawComics();
  } catch (e) {
    if (!$("status").hidden) $("warning").textContent = e.message;
  }
}

async function act(path, body) {
  try {
    await api(path, { method: "POST", body: body && JSON.stringify(body) });
    await refresh();
  } catch (e) {
    $("warning").textContent = e.message;
  }
}

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target, alert = form.querySelector("[role=alert]");
  try {
    await api("login", { method: "POST", body: JSON.stringify({ password: form.password.value }) });
    form.reset();
    alert.textContent = "";
    await refresh();
  } catch (e) {
    alert.textContent = e.message;
  }
});
$("toggle").addEventListener("click", () => act("worker", { running: !running }));
$("scan").addEventListener("click", () => act("scan"));
$("find").addEventListener("input", drawComics);
refresh();
setInterval(() => { if (!$("status").hidden && !document.hidden) refresh(); }, 3000);
