import { beforeEach, expect, test, vi } from "vitest";

const reload = vi.fn();
let answers: [number, unknown][], sent: [string, RequestInit][];

beforeEach(() => {
  vi.resetModules();
  reload.mockClear();
  answers = []; sent = [];
  vi.stubGlobal("location", { hash: "#/library", reload });
  vi.stubGlobal("fetch", async (path: string, options: RequestInit) => {
    sent.push([path, options]);
    const [status, body] = answers.shift()!;
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
});
const tick = () => new Promise((r) => setTimeout(r));
const header = (n: number) => (sent[n]![1].headers as Record<string, string>)["PanelGlide-User"];

test("after signing in again as the same person, what was waiting goes on", async () => {
  const { api, actAs, signIn } = await import("./api");
  actAs("a");
  answers = [[401, {}], [200, { id: "a", must_change: false }], [204, null]];
  const place = api("comics/1/place", { method: "PUT", body: { page: 1 } });
  await tick();
  await signIn("A", "password");
  await place;
  expect(sent.map(([path]) => path)).toEqual(["/api/comics/1/place", "/api/login", "/api/comics/1/place"]);
  expect([header(0), header(2)]).toEqual(["a", "a"]);
  expect(reload).not.toHaveBeenCalled();
});

test("an answer from before the sign-in does not ask for another one", async () => {
  const { api, onSignedOutElsewhere, onSignIn, signIn } = await import("./api");
  const show = vi.fn(), forget = vi.fn(async () => {});
  onSignIn(show);
  onSignedOutElsewhere(forget);
  let late: ((answer: Response) => void) | undefined;
  const plain = fetch;
  vi.stubGlobal("fetch", (path: string, options: RequestInit) => {
    if (path !== "/api/me" || late) return plain(path, options);
    return new Promise<Response>((resolve) => { late = resolve; });
  });
  answers = [[200, { id: "a", must_change: false }], [200, { id: "a" }]];
  const me = api("me");
  await signIn("A", "password");
  late!(new Response(JSON.stringify({ ended: true }), { status: 401 }));
  expect(await me).toEqual({ id: "a" });
  expect(show.mock.calls).toEqual([[false]]);
  expect(forget).not.toHaveBeenCalled();
});

test("nothing of one person is sent once another signs in", async () => {
  const { api, actAs, signIn } = await import("./api");
  actAs("a");
  answers = [[401, {}], [200, { id: "b", must_change: false }]];
  const done = vi.fn();
  api("comics/1/place", { method: "PUT", body: { page: 1 } }).then(done, done);
  await tick();
  await signIn("B", "password");
  api("comics/1/place", { method: "PUT", body: { page: 2 }, keepalive: true }).then(done, done);    // as the page closes
  await tick();
  expect(sent.length).toBe(2);
  expect(done).not.toHaveBeenCalled();
  expect(reload).toHaveBeenCalledOnce();
  expect(location.hash).toBe("#/");
});

test("an answer that is not right says what it was", async () => {
  const { api, Refused } = await import("./api");
  answers = [[404, { detail: "No such comic" }]];
  const error = await api("comics/1").catch((e) => e);
  expect(error).toBeInstanceOf(Refused);
  expect([error.status, error.message]).toEqual([404, "No such comic"]);
});

test("an error page of what is in front of the server is not its answer", async () => {
  const { api, isAnswering, Refused, refusedWith, unreachable } = await import("./api");
  const failed = (status: number, body: unknown) => { answers = [[status, body]]; return api("comics/1").catch((e) => e); };
  for (const status of [403, 404, 422, 502, 521]) {
    const error = await failed(status, "404 page not found");
    expect([error instanceof Refused, unreachable(error), refusedWith(error, 404), isAnswering()]).toEqual([true, true, false, false]);
  }
  for (const [status, body] of [[404, { detail: "No such comic" }], [500, "Internal Server Error"]] as const) {
    const error = await failed(status, body);
    expect([unreachable(error), refusedWith(error, 404), isAnswering()]).toEqual([false, status === 404, true]);
  }
});


test("what is kept anyway does not wait for the sign-in", async () => {
  const { api, onSignIn } = await import("./api");
  const show = vi.fn();
  onSignIn(show);
  answers = [[401, {}]];
  const error = await api("comics/1/place", { method: "PUT", body: {}, now: true }).catch((e) => e);
  expect(error.status).toBe(401);
  expect(show).toHaveBeenCalledWith(true);
});

test("what several ask for at the same time is loaded once, and again after a change", async () => {
  const { api, shared } = await import("./api");
  answers = [[200, ["old"]], [200, ["other"]], [204, null], [200, ["new"]], [500, { detail: "No" }], [200, ["again"]]];
  expect(await Promise.all([shared("comics"), shared("comics"), shared("comics?library=a")])).toEqual([["old"], ["old"], ["other"]]);
  const before = shared("comics");       // gets the answer to what was sent before the change
  answers = [[204, null], [200, ["new"]], [500, { detail: "No" }], [200, ["again"]]];
  await before.catch(() => {});
  const change = api("comics/1", { method: "PUT", body: {} }), during = shared("comics");
  await change;
  const after = shared("comics");
  await Promise.allSettled([during, after]);
  expect(sent.map(([path]) => path)).toEqual(["/api/comics", "/api/comics?library=a", "/api/comics", "/api/comics/1", "/api/comics", "/api/comics"]);
  await tick();
  expect(await shared("comics")).toEqual(["again"]);        // one that failed is not kept
});

test("a load that hangs holds up nobody who asks later, and a reload asks anew", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  try {
    const { shared } = await import("./api");
    vi.stubGlobal("fetch", async (path: string, options: RequestInit) => { sent.push([path, options]); return new Promise(() => {}); });
    shared("lookup"); shared("lookup");
    expect(sent.length).toBe(1);
    shared("lookup", true);
    expect(sent.length).toBe(2);
    shared("lookup");
    expect(sent.length).toBe(2);
    vi.setSystemTime(Date.now() + 5000);
    shared("lookup");
    expect(sent.length).toBe(3);
  } finally {
    vi.useRealTimers();
  }
});
