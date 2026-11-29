export type AppRoute =
  | { view: "start" }
  | { view: "results"; id: string; crackId: string | null }
  | { view: "detector" }
  | { view: "help" };

const INSPECTION_PATH = /^#\/inspection\/([A-Za-z0-9_-]+)(?:\/([A-Za-z0-9_-]+))?$/;

export function parseRoute(hash: string): AppRoute {
  if (hash === "#/detector") return { view: "detector" };
  if (hash === "#/help") return { view: "help" };
  const inspection = hash.match(INSPECTION_PATH);
  if (inspection) {
    return { view: "results", id: inspection[1], crackId: inspection[2] ?? null };
  }
  return { view: "start" };
}
