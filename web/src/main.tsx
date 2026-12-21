import "@fontsource/barlow/400.css";
import "@fontsource/barlow/600.css";
import "./style.css";
import { render } from "preact";
import { useEffect, useState } from "preact/hooks";
import { actAs, api, onSignIn } from "./api";
import { Notice } from "./cards";
import { FirstPassword, Frame, SignIn } from "./frame";
import { current, Session, useMe } from "./me";
import { Reader } from "./reader/reader";
import { freshness } from "./fresh";
import { anyUnsaved } from "./place";
import { isGuarded, routeOf, useRoute } from "./route";
import { LibrariesPage, OneUser, Tags, Users } from "./screens/admin";
import { Authors, OneAuthor } from "./screens/authors";
import { Collections, OneCollection } from "./screens/collections";
import { ComicPage } from "./screens/comic";
import { EditSeveral } from "./screens/grid";
import { EditWindow } from "./screens/window";
import { openedFor } from "./opened";
import { Home } from "./screens/home";
import { Library } from "./screens/library";
import { OneSeries, Series } from "./screens/series";
import { SettingsPage } from "./screens/settings";
import { More, StatsPage } from "./screens/stats";
import { Upload } from "./screens/upload";
import { remember, settings } from "./settings";
import type { Me } from "./types";

function Screen({ route: [place = "", id = "", value = ""] }: { route: string[] }) {
  const { me, library } = useMe();
  if (place === "settings" && id && me.admin) {
    switch (id) {
      case "users": return value ? <OneUser key={value} id={value} /> : <Users />;
      case "tags": return <Tags />;
      case "libraries": return <LibrariesPage />;
    }
  }
  switch (place) {
    case "": return <Home />;
    case "library": return <Library key={`${library}/${id}/${value}`} kind={id} value={value} />;
    case "series": return id ? <OneSeries key={id} series={id} /> : <Series />;
    case "collections": return id ? <OneCollection key={id} id={id} /> : <Collections />;
    case "authors": return id ? <OneAuthor key={id} name={id} /> : <Authors />;
    case "stats": return <StatsPage />;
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
    case "settings": return <SettingsPage />;
    default: return <Notice title="There is nothing here"><a class="button" href="#/">Home</a></Notice>;
  }
}

/** Keeps the choices of one person from the next one on this device. */
function arrived(me: Me) {
  actAs(me.id);
  if (settings.user !== me.id) remember({ user: me.id, filter: null, library: "" });
  remember({ name: me.name });
}

// After an update, an open app gets the new one
const fresh = freshness({
  ask: () => fetch("/api/health", { cache: "no-store" }).then((r) => r.json()).then((h: { version?: string | null }) => h.version ?? null),
  reload: () => location.reload(),
  safe: () => !isGuarded() && !anyUnsaved() && !location.hash.startsWith("#/read/"),
});
void fresh.start();
document.addEventListener("visibilitychange", () => { if (!document.hidden) void fresh.shown(); });

function App() {
  const route = useRoute();
  useEffect(() => { void fresh.moved(); }, [route]);
  const [signedOut, setSignedOut] = useState(false), [problem, setProblem] = useState("");
  const [me, setMe] = useState<Me | null>(null), [library, setLibrary] = useState(settings.library), [locked, lock] = useState(false);
  onSignIn(setSignedOut);
  const refresh = async () => {
    try {
      const now = await api<Me>("me");
      arrived(now);
      setLibrary(settings.library);
      setMe(now);
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };
  useEffect(() => { document.body.dataset.shelves = settings.shelves; }, []);
  // What they may do can change while the app is open
  useEffect(() => { refresh(); }, [route[0]]);
  const pick = (id: string) => { remember({ library: id, filter: null }); setLibrary(id); };
  const shown = me && current(me, library);
  return (
    <>
      <div inert={signedOut}>
        {!me ? problem && !signedOut && <Notice title="PanelGlide did not load"><p>{problem}</p><button class="button" onClick={refresh}>Try again</button></Notice>
          : me.must_change ? <FirstPassword name={me.name} onDone={refresh} />
          : (
            <Session.Provider value={{ me, library: shown!, pick, locked, lock, refresh }}>
              {route[0] === "read" && route[1] ? <Reader key={route[1]} id={route[1]} fromStart={route[2] === "start"} />
                : <Frame place={route[0] ?? ""}><Screen route={route} /></Frame>}
            </Session.Provider>
          )}
      </div>
      {signedOut && <SignIn />}
    </>
  );
}

render(<App />, document.getElementById("app")!);
