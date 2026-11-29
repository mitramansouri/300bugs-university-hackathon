// Backend calls (contracts/rest-api.md). With VITE_USE_MOCK=1 (`npm run dev:mock`) everything is
// served from src/mocks + public/mock so the UI works without the backend (constitution III).
import mockInspection from "../mocks/inspection.json";
import type { ChatMessage, InspectionData, InspectionListItem, JobStatus, ModelStatus } from "../types";

export const USE_MOCK = import.meta.env.VITE_USE_MOCK === "1";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function listInspections(): Promise<InspectionListItem[]> {
  if (USE_MOCK) return [{ id: "demo", createdAt: mockInspection.inspection.createdAt, state: "done", source: "processed" }];
  return json(await fetch("/api/inspections"));
}

export async function getInspection(id: string): Promise<InspectionData> {
  if (USE_MOCK) return mockInspection as unknown as InspectionData;
  return json(await fetch(`/api/inspections/${encodeURIComponent(id)}`));
}

export async function getStatus(id: string): Promise<JobStatus> {
  if (USE_MOCK) return { state: "done", progress: 1, stage: "done", error: null };
  return json(await fetch(`/api/inspections/${encodeURIComponent(id)}/status`));
}

const MOCK_ONLY = "Uploads need the backend. Start it and run `npm run dev` instead of `npm run dev:mock`.";

export async function createInspection(video: File, route?: File, speedMps?: number): Promise<{ id: string }> {
  if (USE_MOCK) throw new Error(MOCK_ONLY);
  const form = new FormData();
  form.append("video", video);
  if (route) form.append("route", route);
  if (speedMps !== undefined) form.append("speedMps", String(speedMps));
  return json(await fetch("/api/inspections", { method: "POST", body: form }));
}

export async function importInspection(files: {
  originalVideo: File;
  processedVideo: File;
  scores: File;
  route: File;
  speedMps: number;
}): Promise<{ id: string }> {
  if (USE_MOCK) throw new Error(MOCK_ONLY);
  const form = new FormData();
  form.append("originalVideo", files.originalVideo);
  form.append("processedVideo", files.processedVideo);
  form.append("scores", files.scores);
  form.append("route", files.route);
  form.append("speedMps", String(files.speedMps));
  return json(await fetch("/api/inspections/import", { method: "POST", body: form }));
}

export async function getModel(): Promise<ModelStatus> {
  if (USE_MOCK) return { name: "mock (offline UI mode)", loaded: false, error: "Backend not running in mock mode.", msPerFrame: null, cloud: false };
  return json(await fetch("/api/model"));
}

export async function testModel(frame?: File): Promise<{ imageUrl: string; msPerFrame: number; score: number }> {
  if (USE_MOCK) throw new Error(MOCK_ONLY);
  const form = new FormData();
  if (frame) form.append("frame", frame);
  const res = await fetch("/api/model/test", { method: "POST", body: form });
  if (!res.ok) await json(res);
  return {
    imageUrl: URL.createObjectURL(await res.blob()),
    msPerFrame: Number(res.headers.get("X-Ms-Per-Frame") ?? 0),
    score: Number(res.headers.get("X-Score") ?? 0),
  };
}

export async function chat(
  inspectionId: string,
  crackId: string | null,
  messages: ChatMessage[],
): Promise<{ reply: string; fallback: boolean }> {
  if (USE_MOCK) {
    return {
      reply: "The assistant needs the backend (mock UI mode).",
      fallback: true,
    };
  }
  return json(
    await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        inspectionId,
        crackId,
        messages: messages.map(({ role, content }) => ({ role, content })),
      }),
    }),
  );
}
