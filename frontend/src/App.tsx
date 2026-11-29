import { useEffect, useState } from "react";
import { FlowLine } from "./components/FlowLine";
import { TopBar } from "./components/TopBar";
import { parseRoute } from "./lib/routes";
import { DetectorView } from "./pages/DetectorView";
import { HelpView } from "./pages/HelpView";
import { ResultsView } from "./pages/ResultsView";
import { StartView } from "./pages/StartView";
import { useView } from "./store";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

/** Two screens: #/ (new inspection) and #/inspection/<id>[/<crackId>] (review; the optional
 * crack id opens that crack, so a link can point at one crack). */
export function App() {
  const hash = useHash();
  const route = parseRoute(hash);
  const lastInspectionId = useView((s) => s.lastInspectionId);

  let view = <StartView />;
  if (route.view === "results") view = <ResultsView id={route.id} initialCrackId={route.crackId} />;
  if (route.view === "detector") view = <DetectorView />;
  if (route.view === "help") view = <HelpView />;

  return (
    <div className="app-shell">
      <FlowLine view={route.view} />
      <TopBar route={route} lastInspectionId={lastInspectionId} />
      <div className="app-main">{view}</div>
    </div>
  );
}
