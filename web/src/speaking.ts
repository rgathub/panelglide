/** Which language the app is in, and getting its texts: those that come with the app, and those the admin added.
 * The app starts after its language is there, so another language needs a reload. */
import { best, speak, tongue, type Texts } from "./i18n";

const BUILT = import.meta.glob<{ default: Texts }>(["./tongues/*.json", "!./tongues/en.json", "!./tongues/server.json"]);
const pathOf = (code: string) => `./tongues/${code}.json`;
/** The languages that come with the app. */
export const built = ["en", ...Object.keys(BUILT).map((path) => path.slice("./tongues/".length, -".json".length))];

const KEPT = "panelglide-language";
type Kept = { code: string; /** What the admin added to it. */ texts: Texts; /** Of those texts. */ version: string };
function kept(): Kept | null {
  try {
    const { code, texts, version } = JSON.parse(localStorage.getItem(KEPT) ?? "null") ?? {};
    return typeof code === "string" && texts && typeof texts === "object" ? { code, texts, version: String(version ?? "") } : null;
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
  speak(code, { ...await builtTexts(code), ...texts });
  document.documentElement.lang = code;
  // Else Chrome changes the texts back into the language it was set to. From English it may, for those whose language is not there
  document.documentElement.translate = code === "en";
  const said = document.querySelector('meta[name="google"]');      // Chrome starts by itself without this
  if (code === "en") said?.remove();
  else if (!said) document.head.append(Object.assign(document.createElement("meta"), { name: "google", content: "notranslate" }));
}
const asked = () => navigator.languages ?? [navigator.language];

/** The texts of a language that come with the app. */
export const builtTexts = async (code: string): Promise<Texts> => (await BUILT[pathOf(code)]?.())?.default ?? {};

/** For the start: the language this device had last, or what the browser asks for. */
export async function again() {
  const last = kept();
  await put(last?.code ?? best(asked(), built), last?.texts ?? {}).catch(() => {});
}

let turn = 0, shown = "";      // the language and version that is shown but could not be kept
/** Takes the language of the account, or that of the browser for "". `added` are the languages the server has with their versions, and `load` gets one.
 * Returns whether the app has to load again to show it. */
export async function use(wanted: string, added: Record<string, string>, load: (code: string) => Promise<Texts>): Promise<boolean> {
  const mine = ++turn, has = [...new Set([...built, ...Object.keys(added)])], code = wanted ? (has.includes(wanted) ? wanted : "en") : best(asked(), has);
  const last = kept(), version = added[code] ?? "";
  if (tongue() === code && (last?.code === code ? last.version === version : !version)) return false;
  if (shown === `${code} ${version}`) return false;
  try {
    const texts = version ? await load(code) : {};
    if (mine !== turn) return false;
    keep({ code, texts, version });
    await put(code, texts);
    shown = `${code} ${version}`;
  } catch {
    return false;      // it stays as it is until the texts can be had
  }
  // Without the choice kept here, it would load again forever
  const now = kept();
  return now?.code === code && now.version === version;
}
