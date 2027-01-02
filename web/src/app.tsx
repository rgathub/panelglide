import "@fontsource/barlow/400.css";
import "@fontsource/barlow/600.css";
import "@fontsource-variable/literata/wght.css";
import "@fontsource-variable/literata/wght-italic.css";
import "@fontsource-variable/lora/wght.css";
import "@fontsource-variable/lora/wght-italic.css";
import "@fontsource-variable/atkinson-hyperlegible-next/wght.css";
import "@fontsource-variable/atkinson-hyperlegible-next/wght-italic.css";
import "@fontsource/opendyslexic/400.css";
import "@fontsource/opendyslexic/400-italic.css";
import "@fontsource/opendyslexic/700.css";
import "@fontsource/opendyslexic/700-italic.css";
import "./style.css";
import { render } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { moved } from "./lists";
import { actAs, api, onSignedOutElsewhere, onSignIn, unreachable } from "./api";
import { Notice } from "./cards";
import { t, type Texts } from "./i18n";
import { FirstPassword, Frame, SignIn } from "./frame";
import { connected, forgetAll, keeperOf, sendWaiting, setAway, isKeeping } from "./kept";
import { current, Session, useMe } from "./me";
import { Reader } from "./reader/reader";
import { freshness } from "./fresh";
import { anyUnsaved } from "./place";
import { isGuarded, routeOf, useRoute } from "./route";
import { Authors, OneAuthor } from "./screens/authors";
import { Bookmarks } from "./screens/bookmarks";
import { Away } from "./screens/offline";
import { AnyCollection, Collections } from "./screens/collections";
import { ComicPage } from "./screens/comic";
import { EditSeveral } from "./screens/grid";
import { EditWindow } from "./screens/window";
import { openedFor } from "./opened";
import { HistoryPage } from "./screens/history";
import { JustTrashed } from "./screens/trash";
import { Home } from "./screens/home";
import { Library } from "./screens/library";
import { Rules } from "./screens/rules";
import { OneSeries, Series } from "./screens/series";
import { SettingsPage } from "./screens/settings";
import { More, StatsPage } from "./screens/stats";
import { Upload } from "./screens/upload";
import { remember, settings, sizeCovers, wear } from "./settings";
import { use } from "./speaking";
import { arrive, asking } from "./travel";
import type { Me } from "./types";

function Screen({ route: [place = "", id = "", value = ""] }: { route: string[] }) {
  const { library } = useMe();
  switch (place) {
    case "": return <Home />;
    case "library": return <Library key={`${library}/${id}/${value}`} kind={id} value={value} />;
    case "series": return id ? <OneSeries key={id} series={id} /> : <Series />;
    case "collections": return id === "new" ? <Rules key="new" /> : value === "rules" ? <Rules key={`rules ${id}`} id={id} /> : id ? <AnyCollection key={id} id={id} /> : <Collections key={library} />;
    case "authors": return id ? <OneAuthor key={id} name={id} /> : <Authors />;
    case "bookmarks": return <Bookmarks key={library} />;
    case "stats": return id === "history" ? <HistoryPage /> : <StatsPage />;
    case "more": return <More />;
    case "comic": return <ComicPage key={id} id={id} />;
    case "edit": {
      if (!id) return <EditSeveral />;
      const beneath = routeOf(openedFor(id).from);
      return (
        <>
          <div inert>{beneath[0] !== "edit" && <Screen route={beneath} />}</div>
          <EditWindow id={id} />
        </>
      );
    }
    case "upload": return <Upload key={library} />;
    case "settings": return <SettingsPage section={id} value={value} />;
    default: return <Notice title={t("There is nothing here")}><a class="button" href="#/">{t("Home")}</a></Notice>;
  }
}

/** The bookmark that an address opens. */
function markOf([, , at, page, panel]: string[]) {
  const spot = { page: Number(page), panel: Number(panel) };
  return at === "at" && Number.isInteger(spot.page) && Number.isInteger(spot.panel) && spot.page >= 0 && spot.panel >= 0 ? spot : null;
}

/** The language is another one than the app started in. */
let another = false;
const reloadSafely = () => { if (another && safe()) location.reload(); };

/** Keeps the choices of one person from the next one on this device, and has those of their account. */
function arrived(me: Me, /** Its settings are the newest. */ counts: boolean) {
  actAs(me.id);
  if (counts || settings.user !== me.id) arrive(me.id, me.settings);
  if (settings.user !== me.id) remember({ user: me.id, filters: [], library: "", shifted: {} });
  remember({ name: me.name, looks: Object.fromEntries(me.looks.map(({ id, ...look }) => [id, look])) });
  wear();
  void use(settings.language, me.languages ?? {}, (code) => api<Texts>(`tongues/${code}`)).then((again) => { another ||= again; reloadSafely(); });
}

// After an update, an open app gets the new one
const safe = () => !isKeeping() && !isGuarded() && !anyUnsaved() && !location.hash.startsWith("#/read/");
const fresh = freshness({
  ask: () => fetch("/api/health", { cache: "no-store" }).then((r) => r.json()).then((h: { version?: string | null }) => h.version ?? null),
  reload: () => location.reload(),
  safe,
});
void fresh.start();
document.addEventListener("visibilitychange", () => { if (!document.hidden) void fresh.shown(); });

function App() {
  const route = useRoute();
  useLayoutEffect(() => moved(route), [route]);
  useEffect(() => { void fresh.moved(); reloadSafely(); }, [route]);
  const [signedOut, setSignedOut] = useState(false), [problem, setProblem] = useState("");
  const [me, setMe] = useState<Me | null>(null), [library, setLibrary] = useState(settings.library), [locked, lock] = useState(false), [away, setAwayNow] = useState(false), was = useRef<boolean | null>(null);
  // What could not be sent while signed out goes now
  onSignIn((show) => { setSignedOut(show); if (!show) void sendWaiting(); });
  const refresh = async () => {
    try {
      const counts = asking(), now = await api<Me>("me", keeperOf() ? { timeout: 5000 } : {});
      arrived(now, counts());
      setAway(false);
      setAwayNow(false);
      if (was.current !== false) void connected(now);
      was.current = false;
      setLibrary(settings.library);
      setMe(now);
      setProblem("");
    } catch (e) {
      const keeper = keeperOf();
      if (!keeper || !unreachable(e)) return setProblem((e as Error).message);
      actAs(keeper.id);
      setAway(was.current = true);
      setAwayNow(true);
      setMe((before) => before ?? keeper);
    }
  };
  useEffect(() => {
    if (!away) return;
    const timer = setInterval(refresh, 15_000);
    addEventListener("online", refresh);
    return () => { clearInterval(timer); removeEventListener("online", refresh); };
  }, [away]);
  // What they may do can change while the app is open
  useEffect(() => { refresh(); }, [route[0]]);
  const pick = (id: string) => { remember({ library: id, filters: [] }); setLibrary(id); };
  const shown = me && current(me, library);
  return (
    <>
      <div inert={signedOut}>
        {!me ? problem && !signedOut && <Notice title={t("PanelGlide did not load")}><p>{problem}</p><button class="button" onClick={refresh}>{t("Try again")}</button></Notice>
          : me.must_change ? <FirstPassword name={me.name} onDone={refresh} />
          : (
            <Session.Provider value={{ me: away ? { ...me, admin: false, fix: false, edit: false, upload: false, download: false, share: false } : me, library: shown!, pick, locked, lock, refresh }}>
              {route[0] === "read" && route[1] ? <Reader key={route[1]} id={route[1]} fromStart={route[2] === "start"} mark={markOf(route)} />
                : away ? <Away onRetry={refresh} />
                : <Frame place={route[0] ?? ""} section={route[1] ?? ""}><Screen route={route} />{me.admin && <JustTrashed />}</Frame>}
            </Session.Provider>
          )}
      </div>
      {signedOut && <SignIn />}
    </>
  );
}

wear();      // before the first screen is drawn
sizeCovers();
onSignedOutElsewhere(() => { remember({ filters: [], library: "", shifted: {} }); return forgetAll(); });      // this device may be lost
render(<App />, document.getElementById("app")!);
