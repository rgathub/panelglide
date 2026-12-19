import { useEffect, useState } from "preact/hooks";
import type { Comic } from "./types";

type Options = { method?: "GET" | "POST" | "PUT" | "DELETE"; /** A function is called for each try. */ body?: unknown; keepalive?: boolean };

let signedIn: (() => void) | null = null, waiting: Promise<void> | null = null;
let showSignIn: (show: boolean) => void = () => {};
export const onSignIn = (show: (show: boolean) => void) => { showSignIn = show; };

/** Shows the sign-in form over the current screen; resolves once signed in. */
function askToSignIn() {
  waiting ??= new Promise<void>((resolve) => { signedIn = resolve; });
  showSignIn(true);
  return waiting;
}

async function problem(response: Response) {
  const detail = (await response.json().catch(() => null))?.detail;
  return new Error(typeof detail === "string" ? detail : `The server answered ${response.status}`);
}

const changes = new Set<Promise<unknown>>();

/** Waits for changes still on their way, such as the place of a comic just closed, but not for long. */
async function settled() {
  const end = Date.now() + 2000;
  while (changes.size && Date.now() < end) {
    await Promise.race([Promise.allSettled(changes), new Promise((r) => setTimeout(r, end - Date.now()))]);
  }
}

/** Calls the server. When signed out, waits for the sign-in and then goes on. */
export function api<T = null>(path: string, options: Options = {}): Promise<T> {
  const answer = call<T>(path, options);
  if (options.method && options.method !== "GET") {
    changes.add(answer);
    const done = () => { changes.delete(answer); };
    answer.then(done, done);
  }
  return answer;
}

async function call<T>(path: string, { method = "GET", body, keepalive }: Options): Promise<T> {
  for (;;) {
    const content = typeof body === "function" ? body() : body;
    const response = await fetch(`/api/${path}`, {
      method, keepalive, body: content === undefined ? undefined : JSON.stringify(content),
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    if (response.status === 401) await askToSignIn();
    else if (!response.ok) throw await problem(response);
    else return response.status === 200 ? response.json() : (null as T);
  }
}

export async function signIn(password: string) {
  const response = await fetch("/api/login", {
    method: "POST", body: JSON.stringify({ password }), headers: { "Content-Type": "application/json" },
  });
  if (!response.ok) throw await problem(response);
  showSignIn(false);
  signedIn?.();
  signedIn = waiting = null;
}

const known = new Map<string, unknown>();

/** Loads a path, showing what it gave last time until the new answer is there. */
export function useLoad<T>(path: string) {
  const [, redraw] = useState(0);
  const [error, setError] = useState("");
  const load = async () => {
    try {
      await settled();
      known.set(path, await api<T>(path));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
    redraw((n) => n + 1);
  };
  useEffect(() => { setError(""); load(); }, [path]);
  return { data: known.get(path) as T | undefined, error, reload: load };
}

export const coverUrl = (c: Comic, width: number) => `/api/comics/${c.id}/cover?width=${width}&v=${c.cover_version}`;
export const pageUrl = (c: Comic, page: number, width: number) =>
  `/api/comics/${c.id}/pages/${page}?width=${width}&v=${c.cover_version}`;
