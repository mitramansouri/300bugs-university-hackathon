import type { ReactNode } from "react";

export type IconName =
  | "upload"
  | "results"
  | "detector"
  | "help"
  | "chat"
  | "close"
  | "play"
  | "pause"
  | "alert"
  | "check";

const PATHS: Record<IconName, ReactNode> = {
  upload: <><path d="M12 16V4" /><path d="m7 9 5-5 5 5" /><path d="M5 14v5h14v-5" /></>,
  results: <><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M8 15v-3m4 3V8m4 7v-5" /></>,
  detector: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4 4M8 11l1.8-2 2 3 2.2-2" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.6 9a2.5 2.5 0 1 1 4.2 1.8c-1.1 1-1.8 1.3-1.8 2.7M12 17h.01" /></>,
  chat: <><path d="M20 11.5a7.5 7.5 0 0 1-8 7.5 8.5 8.5 0 0 1-3.5-.8L4 20l1.4-3.6A7.2 7.2 0 0 1 4 11.5 7.5 7.5 0 0 1 12 4a7.5 7.5 0 0 1 8 7.5Z" /><path d="M8.5 12h.01m3.5 0h.01m3.5 0h.01" /></>,
  close: <><path d="m6 6 12 12M18 6 6 18" /></>,
  play: <path d="m8 5 11 7-11 7z" />,
  pause: <><path d="M8 5h3v14H8zM15 5h3v14h-3z" /></>,
  alert: <><path d="m12 3 9 17H3z" /><path d="M12 9v4m0 3h.01" /></>,
  check: <path d="m5 12 4 4L19 6" />,
};

export function Icon({ name, className }: { name: IconName; className?: string }) {
  return (
    <svg
      className={className}
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {PATHS[name]}
    </svg>
  );
}
