import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getInspection, USE_MOCK } from "../api/client";
import { ChatDrawer } from "../components/ChatDrawer";
import { CrackCard } from "../components/CrackCard";
import { Icon } from "../components/Icon";
import { Timeline } from "../components/Timeline";
import { VideoPair } from "../components/VideoPair";
import { STATUS_LABEL, STATUS_TONE, isCurrentFormat, metres } from "../lib/format";
import { PlaybackClock } from "../playback/PlaybackClock";
import { useView } from "../store";
import type { Crack } from "../types";

export function ResultsView({ id, initialCrackId }: { id: string; initialCrackId: string | null }) {
  const data = useView((s) => s.data);
  const setData = useView((s) => s.setData);
  const setLastInspectionId = useView((s) => s.setLastInspectionId);
  const setTime = useView((s) => s.setTime);
  const setPlaying = useView((s) => s.setPlaying);
  const select = useView((s) => s.select);
  const setChatOpen = useView((s) => s.setChatOpen);
  const chatOpen = useView((s) => s.chatOpen);
  const selectedId = useView((s) => s.selectedCrackId);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const [error, setError] = useState<string | null>(null);
  const clock = useMemo(() => new PlaybackClock(), []);

  useEffect(() => {
    let active = true;
    setData(null);
    setLastInspectionId(id);
    setError(null);
    getInspection(id).then(
      (inspection) => {
        if (active) setData(inspection);
      },
      (reason: Error) => {
        if (active) setError(reason.message);
      },
    );
    return () => {
      active = false;
      setChatOpen(false);
    };
  }, [id, setData, setLastInspectionId, setChatOpen]);

  useEffect(() => {
    const unsubscribe = clock.subscribe((t, playing) => {
      setTime(t);
      setPlaying(playing);
    });
    return unsubscribe;
  }, [clock, setTime, setPlaying]);

  useEffect(() => {
    const crack = data?.cracks.find((item) => item.id === initialCrackId);
    if (crack) {
      select(crack.id);
      void clock.seek(crack.timeSec);
    }
  }, [data, initialCrackId, select, clock]);

  const closeChat = useCallback(() => setChatOpen(false), [setChatOpen]);

  if (error) {
    return (
      <main className="view-content">
        <div className="page-message">
          <div className="service-notice is-error" role="alert">
            <Icon name="alert" />
            <p>Could not open these results. {error}</p>
          </div>
          <a className="text-button" href="#/">Back to New video</a>
        </div>
      </main>
    );
  }
  if (!data || data.inspection.id !== (USE_MOCK ? "demo" : id)) {
    return <main className="view-content loading-view" aria-live="polite">Loading results…</main>;
  }

  if (!isCurrentFormat(data)) {
    return (
      <main className="view-content">
        <div className="page-message">
          <div className="service-notice" role="status">
            <Icon name="alert" />
            <p>These results were made with an older version of PipeScout. Please run this video again to see the new crack ratings.</p>
          </div>
          <a className="text-button" href="#/">Back to New video</a>
        </div>
      </main>
    );
  }

  const { inspection, cracks, pipe } = data;
  const selected = cracks.find((crack) => crack.id === selectedId) ?? null;
  const needsReview = cracks.filter((crack) => crack.needsReview).length;
  const pick = (crack: Crack) => {
    select(crack.id);
    void clock.seek(crack.timeSec);
  };
  /** A first-seen label goes to the moment it names, not to the crack's clearest frame (011 FR-007). */
  const pickFirstSeen = (crack: Crack) => {
    select(crack.id);
    void clock.seek(crack.startSec);
  };

  return (
    <main className="view-content results-view">
      <header className="results-header">
        <div className="results-heading">
          <h1>Inspection results</h1>
          <ul className="results-summary" aria-label="Inspection summary">
            <li><strong>{cracks.length}</strong> {cracks.length === 1 ? "crack" : "cracks"} found</li>
            <li><strong>{metres(inspection.routeLengthM)}</strong> of pipe (estimated)</li>
            <li className={needsReview > 0 ? "is-review" : undefined}>
              <strong>{needsReview}</strong> {needsReview === 1 ? "needs" : "need"} expert review
            </li>
            <li className="results-source">
              Inspection {inspection.id} <span aria-hidden="true">·</span> {inspection.source === "imported" ? "Imported results" : `${inspection.model} detector`}
            </li>
          </ul>
          <div className={`verdict verdict-${STATUS_TONE[pipe.status]}`} role="status" aria-label="Pipe verdict">
            <p className="verdict-title">
              <i className={`dot status-${STATUS_TONE[pipe.status]}`} /> Pipe verdict: <strong>{STATUS_LABEL[pipe.status]}</strong>
            </p>
            <p className="verdict-reason">{pipe.reason}</p>
          </div>
        </div>
      </header>

      <section className="workbench" aria-label="Video review">
        <VideoPair clock={clock} originalUrl={inspection.originalVideoUrl} processedUrl={inspection.processedVideoUrl} />
        <div className="workbench-timeline">
          <Timeline
            clock={clock}
            duration={inspection.durationSec}
            cracks={cracks}
            onPickCrack={pick}
            onPickFirstSeen={pickFirstSeen}
          />
          <p className="workbench-hint">
            Select a mark on the timeline to open that crack. The times under the timeline show when each crack is first seen in
            the video.
          </p>
        </div>
      </section>

      {inspection.warnings.length > 0 && (
        <aside className="notice-block" aria-label="Inspection notices">
          <Icon name="alert" />
          <div>
            <strong>About these results</strong>
            {inspection.warnings.map((warning) => <p key={warning}>{warning}</p>)}
          </div>
        </aside>
      )}

      <section className="content-card details-card" aria-labelledby="crack-details-title">
        <div className="section-heading">
          <div>
            <h2 id="crack-details-title">Crack details</h2>
            <p>{selected ? `Selected: ${selected.id}` : `${cracks.length} ${cracks.length === 1 ? "crack" : "cracks"} by severity`}</p>
          </div>
          <button
            ref={triggerRef}
            type="button"
            className="btn btn-ask"
            onClick={() => setChatOpen(true)}
            aria-expanded={chatOpen}
            aria-controls="chat-drawer"
          >
            <Icon name="chat" /> Ask AI
          </button>
        </div>
        <CrackCard data={data} crack={selected} onPickCrack={pick} onBack={() => select(null)} />
      </section>

      <ChatDrawer
        inspectionId={inspection.id}
        crack={selected}
        open={chatOpen}
        onClose={closeChat}
        triggerRef={triggerRef}
        closeButtonRef={closeButtonRef}
      />
    </main>
  );
}
