import { useEffect, useRef, useState } from "react";
import { createInspection, getModel, getStatus, USE_MOCK } from "../api/client";
import { Icon } from "../components/Icon";
import { stageDetail, stepFromStatus } from "../lib/progress";
import type { JobStatus } from "../types";

const VIDEO_EXTENSIONS = [".mp4", ".mov", ".avi", ".mkv"];
const VIDEO_ACCEPT = VIDEO_EXTENSIONS.join(",");
const STEPS = ["Uploading", "Detecting cracks", "Locating cracks", "Done"];
type Phase = "idle" | "uploading" | "processing" | "error";
type ServiceState = "checking" | "ready" | "offline";

function videoProblem(file: File): string | null {
  if (!VIDEO_EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext))) {
    return "Choose an MP4, MOV, AVI or MKV video.";
  }
  if (file.size > 2 * 1024 ** 3) return "This video is larger than 2 GB. Choose a smaller file.";
  return null;
}

export function StartView() {
  const inputRef = useRef<HTMLInputElement>(null);
  const timerRef = useRef<number | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [service, setService] = useState<ServiceState>("checking");
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    let active = true;
    getModel().then(
      () => {
        if (active) setService("ready");
      },
      () => {
        if (active) setService("offline");
      },
    );
    return () => {
      active = false;
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!jobId) return;
    let active = true;
    const poll = async () => {
      try {
        const status = await getStatus(jobId);
        if (!active) return;
        setJob(status);
        if (status.state === "done") {
          if (timerRef.current !== null) window.clearInterval(timerRef.current);
          window.location.hash = `#/inspection/${jobId}`;
        } else if (status.state === "error") {
          if (timerRef.current !== null) window.clearInterval(timerRef.current);
          setPhase("error");
          setError(status.error ? `The video could not be analysed. ${status.error}` : "The video could not be analysed.");
        }
      } catch {
        if (!active) return;
        if (timerRef.current !== null) window.clearInterval(timerRef.current);
        setPhase("error");
        setError("We lost connection to the analysis service. Check that it is running, then try another video.");
      }
    };
    void poll();
    timerRef.current = window.setInterval(() => void poll(), 1000);
    return () => {
      active = false;
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
    };
  }, [jobId]);

  async function choose(file: File | undefined) {
    if (!file) return;
    const problem = videoProblem(file);
    if (problem) {
      setPhase("error");
      setError(problem);
      setJob(null);
      return;
    }
    if (USE_MOCK) {
      setPhase("error");
      setError("Uploads need the backend. Start it and use the standard development mode to analyse a video.");
      return;
    }
    if (service !== "ready") {
      setPhase("error");
      setError("We can't reach the analysis service. Check that it is running, then try again.");
      return;
    }

    setError(null);
    setJob({ state: "queued", progress: 0, stage: "uploading", error: null });
    setPhase("uploading");
    try {
      const { id } = await createInspection(file);
      setJobId(id);
      setPhase("processing");
    } catch (reason) {
      setPhase("error");
      setError(`We couldn't upload this video. ${(reason as Error).message}`);
      setJob(null);
    } finally {
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  function reset() {
    if (timerRef.current !== null) window.clearInterval(timerRef.current);
    timerRef.current = null;
    setPhase("idle");
    setError(null);
    setJob(null);
    setJobId(null);
    if (inputRef.current) inputRef.current.value = "";
  }

  const step = job ? stepFromStatus(job.stage, job.state) : 0;
  const percent = phase === "uploading" ? 0 : Math.round((job?.progress ?? 0) * 100);
  const unavailable = USE_MOCK || service === "offline";

  const busy = phase === "uploading" || phase === "processing";

  return (
    <main className="view-content start-view">
      <div className="start-grid">
        <div className="start-copy">
          <p className="eyebrow">Pipe video review</p>
          <h1>Find cracks in your pipe video</h1>
          <p className="start-intro">Upload a recording to see the videos and detected cracks together.</p>

          {USE_MOCK ? (
            <div className="service-notice" role="status">
              <Icon name="alert" />
              <p>Uploads need the backend. You can still explore results with the demo.</p>
            </div>
          ) : service === "offline" ? (
            <div className="service-notice is-error" role="alert">
              <Icon name="alert" />
              <p>We can't reach the analysis service. Start the backend to upload a video.</p>
            </div>
          ) : null}

          {error && (
            <div className="upload-error" role="alert">
              <Icon name="alert" />
              <span>{error}</span>
            </div>
          )}
          {phase === "error" && (
            <button type="button" className="text-button retry-button" onClick={reset}>Try another video</button>
          )}

          {busy ? (
            <section className="progress-card" aria-label="Video analysis progress">
              <div className="progress-heading">
                <span className="progress-spinner" aria-hidden="true" />
                <div>
                  <h2>{phase === "uploading" ? "Uploading your video" : "Checking your video"}</h2>
                  <p className="muted">This can take a few minutes. You can keep this page open.</p>
                </div>
              </div>
              <ol className="progress-steps">
                {STEPS.map((label, index) => (
                  <li key={label} className={index < step ? "is-complete" : index === step ? "is-current" : ""} aria-current={index === step ? "step" : undefined}>
                    <span className="step-marker">{index < step ? <Icon name="check" /> : index + 1}</span>
                    <span>{label}</span>
                  </li>
                ))}
              </ol>
              {phase === "processing" && stageDetail(job?.stage) && (
                <p className="muted" role="status">{stageDetail(job?.stage)}…</p>
              )}
            </section>
          ) : (
            <a className="demo-link" href="#/inspection/demo">Try the demo</a>
          )}
        </div>

        <div className="start-drop">
          {busy ? (
            <div
              className="drop-mouth is-busy"
              data-flow-target
              role="progressbar"
              aria-label="Analysis progress"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent}
            >
              <svg className="mouth-progress" viewBox="0 0 100 100" aria-hidden="true">
                <circle cx="50" cy="50" r="47" pathLength={100} style={{ strokeDasharray: `${percent} 100` }} />
              </svg>
              <strong className="mouth-percent">{percent}%</strong>
              <span className="mouth-stage">{STEPS[Math.min(step, STEPS.length - 1)]}</span>
            </div>
          ) : (
            <div
              className={`drop-mouth upload-dropzone${dragging ? " is-dragging" : ""}${unavailable ? " is-unavailable" : ""}`}
              data-flow-target
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                void choose(event.dataTransfer.files[0]);
              }}
            >
              <span className="upload-icon"><Icon name="upload" /></span>
              <p className="drop-title">Drop your video here</p>
              <p className="muted">or</p>
              <button
                type="button"
                className="btn btn-primary choose-button"
                onClick={() => inputRef.current?.click()}
                disabled={service === "checking" || unavailable}
              >
                Choose video
              </button>
              <input
                ref={inputRef}
                className="visually-hidden"
                type="file"
                accept={VIDEO_ACCEPT}
                onChange={(event) => void choose(event.target.files?.[0])}
                aria-label="Choose a pipe video"
              />
              <p className="file-hint">MP4, MOV, AVI or MKV · up to 2 GB</p>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}
