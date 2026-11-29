import { useEffect, useState } from "react";
import {
  STATUS_EXPLAIN,
  STATUS_LABEL,
  STATUS_TONE,
  approxLength,
  clock,
  crackSentence,
  metres,
  percent,
  spanPhrase,
} from "../lib/format";
import type { Crack, InspectionData, RatingStatus } from "../types";

interface Props {
  data: InspectionData;
  crack: Crack | null;
  onPickCrack: (c: Crack) => void;
  onBack: () => void;
}

/** Pipe summary group order: urgent first, cracks the app could not rate next, then down the ladder. */
const SEVERITY_ORDER: RatingStatus[] = ["urgent", "escalate", "plan_repair", "monitor", "ok"];

function StatusBlock({ status, reason }: { status: RatingStatus; reason: string }) {
  return (
    <div className={`action action-${STATUS_TONE[status]}`}>
      <div className="action-title">
        <i className={`dot status-${STATUS_TONE[status]}`} /> {STATUS_LABEL[status]}
      </div>
      <p>{STATUS_EXPLAIN[status]}</p>
      <p className="reason">Why: {reason}</p>
    </div>
  );
}

/** Evidence first, plain words first, technical detail in small print (Principles I–II). */
export function CrackCard({ data, crack, onPickCrack, onBack }: Props) {
  const [plain, setPlain] = useState(false);
  useEffect(() => setPlain(false), [crack?.id]);

  if (!crack) {
    // One group per severity, most severe first; cracks in video order inside a group.
    const groups = SEVERITY_ORDER
      .map((status) => ({
        status,
        cracks: data.cracks.filter((c) => c.status === status).sort((a, b) => a.timeSec - b.timeSec || a.id.localeCompare(b.id, undefined, { numeric: true })),
      }))
      .filter((g) => g.cracks.length > 0);
    return (
      <div className="card">
        <h3>Pipe summary</h3>
        <p className="muted">{groups.length > 0 ? "Click a crack to see its details." : "No cracks found."}</p>
        <ul className="section-list severity-list">
          {groups.map((g) => (
            <li key={g.status}>
              <span className="severity-title">
                <i className={`dot status-${STATUS_TONE[g.status]}`} /> {STATUS_LABEL[g.status]}
                <span className="muted"> · {g.cracks.length} {g.cracks.length === 1 ? "crack" : "cracks"}</span>
              </span>
              <span className="severity-cracks">
                {g.cracks.map((c) => (
                  <button key={c.id} type="button" className="link" onClick={() => onPickCrack(c)}>
                    {c.id} at {clock(c.timeSec)}, {metres(c.distanceM)}
                  </button>
                ))}
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className={`card${crack.needsReview ? " card-review" : ""}`}>
      <button className="link back-link" onClick={onBack}>
        ← Back to pipe summary
      </button>
      <h3>
        Crack {crack.id}
        {crack.needsReview && <span className="badge badge-review">needs expert review</span>}
      </h3>
      <figure className="crack-frame">
        <img
          src={plain ? crack.frameUrl : crack.annotatedFrameUrl}
          alt={
            plain
              ? `Video frame at crack ${crack.id}, without markings`
              : `Video frame at crack ${crack.id}, with the crack outlined in its status colour`
          }
        />
        <figcaption>
          <button type="button" className="link" aria-pressed={plain} onClick={() => setPlain((p) => !p)}>
            {plain ? "Show outlined photo" : "Show plain photo"}
          </button>
        </figcaption>
      </figure>
      <p className="plain">{crackSentence(crack)}</p>
      <dl className="facts">
        <dt>From the start</dt>
        <dd>{metres(crack.distanceM)}</dd>
        <dt>Spread</dt>
        <dd>{spanPhrase(crack)}</dd>
        <dt>Seen for</dt>
        <dd>{approxLength(crack.lengthCm)} of pipe</dd>
        <dt>How sure</dt>
        <dd>{percent(crack.confidence)}</dd>
        <dt>First seen</dt>
        <dd>{clock(crack.startSec)}</dd>
        <dt>Clearest view</dt>
        <dd>{clock(crack.timeSec)}</dd>
      </dl>
      {crack.needsReview && (
        <p className="review-note">
          {crack.status === "escalate"
            ? "The app could not rate this crack (for example, the far end of the pipe was not visible). Ask an expert to look at the video before deciding."
            : "The detector is not sure this is a real crack. Ask an expert to look at the video before deciding."}
        </p>
      )}
      <StatusBlock status={crack.status} reason={crack.reason} />
      <p className="small-print">
        Spread is measured on one video frame, assuming the top of the picture is the top of the pipe, so treat it as
        approximate.{crack.positionNote ? ` Position: ${crack.positionNote}.` : ""} "Seen for" is a rough length
        of pipe in which the crack stays visible. Confidence is the detector's average score on the frames that show it.
      </p>
    </div>
  );
}
