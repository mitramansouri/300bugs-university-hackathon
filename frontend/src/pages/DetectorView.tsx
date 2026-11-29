import { ModelPanel } from "../components/ModelPanel";

export function DetectorView() {
  return (
    <main className="view-content utility-view">
      <header className="page-title">
        <h1>Crack detector</h1>
        <p>Check which detector is active and try it with a single image.</p>
      </header>
      <ModelPanel />
    </main>
  );
}
