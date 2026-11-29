// Mirrors specs/009-pipe-analysis-engine/contracts/inspection.schema.json (v2; constitution Principle III).

/** Route x,y in metres. Still part of the result contract, but not drawn anywhere. */
export type Point = [number, number];

/** Rating engine status (data-model.md RatingStatus). `escalate` = needs expert review. */
export type RatingStatus = "ok" | "monitor" | "plan_repair" | "urgent" | "escalate";
export type Orientation = "circumferential" | "longitudinal" | "mixed";

export interface InspectionInfo {
  schemaVersion: 2;
  id: string;
  createdAt: string;
  originalVideoUrl: string;
  processedVideoUrl: string;
  durationSec: number;
  fps: number;
  speedMps: number;
  route: { units: "m"; points: Point[] };
  routeLengthM: number;
  warnings: string[];
  source: "processed" | "imported";
  model: string;
}

export interface UnverifiedStretch {
  fromM: number;
  toM: number;
  lengthM: number;
  cause: "too_dark" | "blurred" | "pipe_center_not_found" | "quality_unknown" | "no_frames" | "no_distance";
  causeText: string;
}

/** The engine's verdict for the whole pipe (data-model.md Pipe). */
export interface Pipe {
  status: RatingStatus;
  reason: string;
  verifiedLengthM: number | null;
  unverifiedLengthM: number | null;
  unverifiedShare: number | null;
  unverifiedStretches: UnverifiedStretch[];
  limitations: string[];
  engine: string;
}

export interface Section {
  id: string;
  fromM: number;
  toM: number;
  status: RatingStatus;
  reason: string;
  crackIds: string[];
}

export interface FiredRule {
  ruleId: string;
  level: RatingStatus;
  text: string;
}

export interface Crack {
  id: string;
  defectId: string;
  sectionId: string;
  timeSec: number;
  startSec: number;
  endSec: number;
  distanceM: number;
  point: Point;
  lengthCm: number;
  confidence: number;
  needsReview: boolean;
  status: RatingStatus;
  reason: string;
  firedRules: FiredRule[];
  /** Clock position on the pipe wall in hours (0–12), approximate; null when unknown. */
  clock: number | null;
  clockFrom: number | null;
  clockTo: number | null;
  spanDeg: number | null;
  orientation: Orientation | null;
  positionNote: string | null;
  frameUrl: string;
  annotatedFrameUrl: string;
}

export interface InspectionData {
  inspection: InspectionInfo;
  pipe: Pipe;
  sections: Section[];
  cracks: Crack[];
}

export type JobState = "queued" | "processing" | "done" | "error";

export interface JobStatus {
  state: JobState;
  progress: number;
  stage: string;
  error: string | null;
}

export interface InspectionListItem {
  id: string;
  createdAt: string;
  state: JobState;
  source: "processed" | "imported" | null;
}

export interface ModelStatus {
  name: string;
  loaded: boolean;
  error: string | null;
  msPerFrame: number | null;
  /** true when inspection videos are sent to a cloud model (SAM 3.1, feature 010) */
  cloud: boolean;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  fallback?: boolean;
}
