/** Which language the app is in, and getting its texts: those that come with the app, and those the admin added.
 * The app starts after its language is there, so another language needs a reload. */
import { best, speak, tongue, type Texts } from "./i18n";

const BUILT = import.meta.glob<{ default: Texts }>(["./tongues/*.json", "!./tongues/en.json", "!./tongues/server.json"]);
const pathOf = (code: string) => `./tongues/${code}.json`;
/** The languages that come with the app. */
export const built = ["en", ...Object.keys(BUILT).map((path) => path.slice("./tongues/".length, -".json".length))];

const KEPT = "panelglide-language";
type Kept = { code: string; /** What the admin added to it. */ texts: Texts };
function kept(): Kept | null {
  try {
    const { code, texts } = JSON.parse(localStorage.getItem(KEPT) ?? "null") ?? {};
    return typeof code === "string" && texts && typeof texts === "object" ? { code, texts } : null;
  } catch {
    return null;
  }
}
function keep(what: Kept) {
  try {
    localStorage.setItem(KEPT, JSON.stringify(what));
  } catch { /* private windows may refuse, and long texts may not fit */ }
}

async function put(code: string, texts: Texts) {
  speak(code, { ...(await BUILT[pathOf(code)]?.())?.default, ...texts });
  document.documentElement.lang = code;
}
const asked = () => navigator.languages ?? [navigator.language];

/** For the start: the language this device had last, or what the browser asks for. */
export async function again() {
  const last = kept();
  await put(last?.code ?? best(asked(), built), last?.texts ?? {}).catch(() => {});
}

let turn = 0;
/** Takes the language of the account, or that of the browser for "". `added` are the codes the server has, and `load` gets one of them. */
export async function use(wanted: string, added: string[], load: (code: string) => Promise<Texts>) {
  const mine = ++turn, has = [...new Set([...built, ...added])], code = wanted ? (has.includes(wanted) ? wanted : "en") : best(asked(), has);
  try {
    const texts = added.includes(code) ? await load(code) : {};
    if (mine !== turn) return;
    keep({ code, texts });
    await put(code, texts);
  } catch { /* it stays as it is until the texts can be had */ }
}
/** Whether a reload would start in this language. Without that it would go on forever. */
export const stays = () => kept()?.code === tongue();
