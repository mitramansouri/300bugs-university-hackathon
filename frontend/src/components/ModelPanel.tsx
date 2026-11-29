import { useEffect, useState } from "react";
import { getModel, testModel } from "../api/client";
import type { ModelStatus } from "../types";

/** Which crack detector is loaded, and a one-frame check (spec FR-009, US3). */
export function ModelPanel() {
  const [status, setStatus] = useState<ModelStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [image, setImage] = useState<File | null>(null);
  const [result, setResult] = useState<{ imageUrl: string; msPerFrame: number; score: number } | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = () => getModel().then(setStatus, (e: Error) => setLoadError(e.message));
  useEffect(() => {
    void refresh();
  }, []);

  async function runTest() {
    setBusy(true);
    setTestError(null);
    try {
      if (result) URL.revokeObjectURL(result.imageUrl);
      setResult(await testModel(image ?? undefined));
      void refresh();
    } catch (e) {
      setTestError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card model-panel">
      <h2>Crack detector</h2>
      {loadError && <p className="banner banner-error">Backend not reachable: {loadError}</p>}
      {status && (
        <p>
          <span className={`badge ${status.loaded ? "badge-ok" : "badge-bad"}`}>{status.loaded ? "loaded" : "not loaded"}</span>{" "}
          <strong>{status.name}</strong>
          {status.name === "mock" && <span className="muted"> (stand-in until the real model is installed)</span>}
          {status.msPerFrame != null && <span className="muted"> · {status.msPerFrame} ms per frame</span>}
        </p>
      )}
      {status?.error && <p className="banner banner-error">{status.error}</p>}
      <div className="row">
        <label className="file">
          Test image (optional)
          <input type="file" accept="image/*" onChange={(e) => setImage(e.target.files?.[0] ?? null)} />
        </label>
        <button className="btn" onClick={() => void runTest()} disabled={busy}>
          {busy ? "Testing…" : "Test model"}
        </button>
      </div>
      {busy && status?.cloud && <p className="small-print">A cloud model can take up to a minute to answer.</p>}
      {testError && <p className="banner banner-error">{testError}</p>}
      {result && (
        <figure className="test-result">
          <img src={result.imageUrl} alt="Test frame with the detected crack area highlighted in red" />
          <figcaption>
            Crack confidence {Math.round(result.score * 100)}% · {result.msPerFrame.toFixed(1)} ms for this frame
          </figcaption>
        </figure>
      )}
    </section>
  );
}
