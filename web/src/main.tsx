import "@fontsource/barlow/400.css";
import "@fontsource/barlow/600.css";
import "./style.css";
import { render } from "preact";
import { useEffect, useState } from "preact/hooks";
import { onSignIn } from "./api";
import { Notice } from "./cards";
import { Frame, SignIn } from "./frame";
import { Reader } from "./reader/reader";
import { useRoute } from "./route";
import { ComicPage } from "./screens/comic";
import { Home } from "./screens/home";
import { Library } from "./screens/library";
import { OneSeries, Series } from "./screens/series";
import { SettingsPage } from "./screens/settings";
import { settings } from "./settings";

function Screen({ route: [place = "", id = "", value = ""] }: { route: string[] }) {
  switch (place) {
    case "": return <Home />;
    case "library": return <Library key={`${id}/${value}`} kind={id} value={value} />;
    case "series": return id ? <OneSeries key={id} series={id} /> : <Series />;
    case "comic": return <ComicPage key={id} id={id} />;
    case "settings": return <SettingsPage />;
    default: return <Notice title="There is nothing here"><a class="button" href="#/">Home</a></Notice>;
  }
}

function App() {
  const route = useRoute();
  const [signedOut, setSignedOut] = useState(false);
  onSignIn(setSignedOut);
  useEffect(() => { document.body.dataset.shelves = settings.shelves; }, []);
  return (
    <>
      <div inert={signedOut}>
        {route[0] === "read" && route[1] ? <Reader key={route[1]} id={route[1]} />
          : <Frame place={route[0] ?? ""}><Screen route={route} /></Frame>}
      </div>
      {signedOut && <SignIn />}
    </>
  );
}

render(<App />, document.getElementById("app")!);
