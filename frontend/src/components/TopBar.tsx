import { getModel } from "../api/client";
import { Icon, type IconName } from "./Icon";
import type { AppRoute } from "../lib/routes";
import { useEffect, useState } from "react";

interface Props {
  route: AppRoute;
  lastInspectionId: string | null;
}

const ITEMS: { label: string; href: string; view: AppRoute["view"]; icon: IconName }[] = [
  { label: "New video", href: "#/", view: "start", icon: "upload" },
  { label: "Results", href: "", view: "results", icon: "results" },
  { label: "Crack detector", href: "#/detector", view: "detector", icon: "detector" },
  { label: "Help", href: "#/help", view: "help", icon: "help" },
];

export function TopBar({ route, lastInspectionId }: Props) {
  const [detectorLoaded, setDetectorLoaded] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    getModel().then(
      (status) => {
        if (active) setDetectorLoaded(status.loaded);
      },
      () => {
        if (active) setDetectorLoaded(false);
      },
    );
    return () => {
      active = false;
    };
  }, []);

  return (
    <header className="topbar">
      <a className="brand" href="#/" aria-label="PipeScout home">
        <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
          <g className="chrome chrome-mini">
            {["c1", "c2", "c3", "c4", "c5"].map((c) => <path key={c} className={c} d="M1 9h13a9 9 0 0 1 9 9v13" />)}
          </g>
          <rect className="brand-nut" x="18" y="22" width="10" height="5" rx="1" />
        </svg>
        <span>PipeScout</span>
      </a>
      <nav className="topnav" aria-label="Main navigation">
        {ITEMS.map((item) => {
          const disabled = item.view === "results" && !lastInspectionId;
          const href = item.view === "results" ? `#/inspection/${lastInspectionId ?? ""}` : item.href;
          const current = item.view === "results" ? route.view === "results" : route.view === item.view;
          return (
            <a
              key={item.label}
              className={`nav-item${current ? " is-active" : ""}${disabled ? " is-disabled" : ""}`}
              href={disabled ? undefined : href}
              aria-current={current ? "page" : undefined}
              aria-disabled={disabled || undefined}
              title={disabled ? "Upload a video first" : undefined}
              tabIndex={disabled ? -1 : undefined}
              onClick={disabled ? (event) => event.preventDefault() : undefined}
            >
              <Icon name={item.icon} />
              <span>{item.label}</span>
            </a>
          );
        })}
      </nav>
      <p className="detector-status">
        <span className={`status-indicator${detectorLoaded ? " is-ready" : ""}`} aria-hidden="true" />
        {detectorLoaded ? "Detector ready" : "Local inspection tool"}
      </p>
    </header>
  );
}
