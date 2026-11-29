import { useLayoutEffect, useState, type ReactNode } from "react";

/**
 * "Chrome & Light": one glossy safety-orange pipe draws the app. It runs under the top bar with a ball
 * valve beneath every tab (the lever opens on the active tab), turns down the right margin with
 * an S-bend, and on the start page branches into the upload ring. Coloured light beams shine in
 * from small spheres at the page corners, in tones of the pipe's orange.
 * Ornamental only — never route, crack or measurement data.
 */

const LINE_GAP = 16; // pipe centre sits this far below the top bar
const D = 20; // pipe diameter
const CORNER = 46;
const KINK = 22;
const RIGHT_INSET = 64;

interface Geo {
  y: number;
  w: number;
  h: number;
  tabs: { x: number; active: boolean }[];
  tabsRight: number;
  branch: { x: number; top: number } | null;
}

function measure(): Geo | null {
  const shell = document.querySelector<HTMLElement>(".app-shell");
  if (!shell) return null;
  const sr = shell.getBoundingClientRect();
  const bar = document.querySelector<HTMLElement>(".topbar");
  const target = document.querySelector("[data-flow-target]")?.getBoundingClientRect();
  const w = shell.clientWidth;
  const tabs = Array.from(document.querySelectorAll(".nav-item")).map((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.left - sr.left + r.width / 2, active: el.classList.contains("is-active"), right: r.right - sr.left };
  });
  return {
    y: bar ? bar.offsetTop + bar.offsetHeight + LINE_GAP : 76,
    w,
    h: shell.offsetHeight,
    tabs: tabs.map(({ x, active }) => ({ x, active })),
    tabsRight: tabs.length ? Math.max(...tabs.map((t) => t.right)) : 400,
    // Only branch when the ring sits beside the copy (wide layouts), so the pipe never crosses text.
    branch: target && w >= 960 ? { x: target.left - sr.left + target.width / 2, top: target.top - sr.top } : null,
  };
}

/** Cylindrical shading that follows bends: the same path stroked at shrinking widths. */
function Chrome({ d, className = "" }: { d: string; className?: string }) {
  return (
    <g className={`chrome ${className}`}>
      <path className="c1" d={d} />
      <path className="c2" d={d} />
      <path className="c3" d={d} />
      <path className="c4" d={d} />
      <path className="c5" d={d} />
    </g>
  );
}

/** A press-fit coupling (ridged sleeve) or a dark hex nut, across a horizontal or vertical run. */
function Fitting({ x, y, vertical, nut }: { x: number; y: number; vertical?: boolean; nut?: boolean }) {
  const len = nut ? 20 : 16;
  const wide = D + (nut ? 12 : 6);
  const [w, h] = vertical ? [wide, len] : [len, wide];
  const fill = nut ? (vertical ? "url(#nut-v)" : "url(#nut-h)") : vertical ? "url(#chrome-v)" : "url(#chrome-h)";
  return (
    <g className={nut ? "fitting nut" : "fitting"}>
      <rect x={x - w / 2} y={y - h / 2} width={w} height={h} rx={1.5} fill={fill} />
      {!nut &&
        (vertical ? (
          <path d={`M${x - w / 2} ${y - 3}h${w}M${x - w / 2} ${y + 3}h${w}`} />
        ) : (
          <path d={`M${x - 3} ${y - h / 2}v${h}M${x + 3} ${y - h / 2}v${h}`} />
        ))}
    </g>
  );
}

/** Ball valve: chrome body on the pipe, black lever hanging below; parallel to the pipe = open. */
function Valve({ x, y, open }: { x: number; y: number; open: boolean }) {
  return (
    <g className={`valve${open ? " is-open" : ""}`}>
      <rect x={x - 13} y={y - D / 2 - 4} width={26} height={D + 8} rx={3} fill="url(#chrome-v)" />
      <circle cx={x} cy={y} r={5} fill="url(#ball)" />
      <g transform={`translate(${x} ${y + D / 2 + 6})`}>
        <rect className="valve-lever" x={-3} y={-3} width={24} height={6} rx={3} />
        <circle r={4.5} className="valve-stem" />
      </g>
    </g>
  );
}

type Pt = [number, number];
type Slot = "tl" | "tr" | "br" | "bl";

/** A light beam from a glossy sphere at `apex`; `slot` (its corner) picks the colour, --beam-1..4. */
interface Beam {
  slot: Slot;
  apex: Pt;
  a: Pt;
  b: Pt;
}

function Light({ slot, apex, a, b }: Beam) {
  const id = slot;
  const mid: Pt = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  return (
    <g className={`light light-${slot}`}>
      <defs>
        <linearGradient id={`beam-${id}`} gradientUnits="userSpaceOnUse" x1={apex[0]} y1={apex[1]} x2={mid[0]} y2={mid[1]}>
          <stop offset="0" className="beam-start" />
          <stop offset="1" className="beam-end" />
        </linearGradient>
        <radialGradient id={`sphere-${id}`} cx="0.35" cy="0.35" r="0.7">
          <stop offset="0" className="sphere-hi" />
          <stop offset="1" className="sphere-color" />
        </radialGradient>
      </defs>
      <polygon points={`${apex.join(",")} ${a.join(",")} ${b.join(",")}`} fill={`url(#beam-${id})`} />
      <circle cx={apex[0]} cy={apex[1]} r={8} fill={`url(#sphere-${id})`} />
    </g>
  );
}

/** Four small spotlights kept in the margins, so they never sit under long text. */
function cornerBeams(w: number, h: number, y: number): Beam[] {
  const s = Math.min(1, w / 1280);
  const gy = Math.max(h * 0.66, y + 900 * s);
  return [
    { slot: "tl", apex: [22, y + 130 * s], a: [300 * s, y + 60 * s], b: [190 * s, y + 380 * s] },
    { slot: "tr", apex: [w - 22, y + 120 * s], a: [w - 460 * s, y + 60 * s], b: [w - 220 * s, y + 560 * s] },
    { slot: "br", apex: [w - 22, gy], a: [w - 340 * s, gy - 170 * s], b: [w - 280 * s, gy + 140 * s] },
    { slot: "bl", apex: [22, h - 34], a: [320 * s, h - 200 * s], b: [130 * s, h - 360 * s] },
  ];
}

export function FlowLine({ view }: { view: string }) {
  const [geo, setGeo] = useState<Geo | null>(null);

  useLayoutEffect(() => {
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => setGeo(measure()));
    };
    setGeo(measure());
    const shell = document.querySelector(".app-shell");
    const nav = document.querySelector(".topnav");
    const ro = new ResizeObserver(update);
    if (shell) ro.observe(shell);
    document.querySelectorAll(".topbar, .app-main, [data-flow-target]").forEach((el) => ro.observe(el));
    window.addEventListener("resize", update);
    nav?.addEventListener("scroll", update, { passive: true });
    void document.fonts?.ready.then(update);
    return () => {
      cancelAnimationFrame(frame);
      ro.disconnect();
      window.removeEventListener("resize", update);
      nav?.removeEventListener("scroll", update);
    };
  }, [view]);

  if (!geo) return null;
  const { w, h, y, branch } = geo;
  const wide = w >= 1024;
  const xr = wide ? w - RIGHT_INSET : w + 80; // right drop leaves the screen on narrow layouts
  const k = Math.max(480, Math.round(h * 0.42));
  const main =
    `M-30 ${y} H${xr - CORNER} A${CORNER} ${CORNER} 0 0 1 ${xr} ${y + CORNER} V${k} ` +
    `A${KINK} ${KINK} 0 0 0 ${xr + KINK} ${k + KINK} A${KINK} ${KINK} 0 0 1 ${xr + 2 * KINK} ${k + 2 * KINK} V${h + 30}`;
  const branchPath = branch ? `M${branch.x} ${y} V${branch.top + 6}` : null;

  const fittings: ReactNode[] = [];
  const topCoupling = Math.round((geo.tabsRight + (wide ? xr - CORNER : w)) / 2);
  if (!branch || Math.abs(topCoupling - branch.x) > 60) fittings.push(<Fitting key="t1" x={topCoupling} y={y} />);
  if (wide) {
    fittings.push(<Fitting key="r1" x={xr} y={y + CORNER + 70} vertical />);
    fittings.push(<Fitting key="r2" x={xr} y={k - 30} vertical nut />);
    fittings.push(<Fitting key="r3" x={xr + 2 * KINK} y={k + 2 * KINK + 40} vertical />);
  }
  if (branch) {
    fittings.push(<Fitting key="b1" x={branch.x} y={y} nut />);
    fittings.push(<Fitting key="b2" x={branch.x} y={branch.top - 18} vertical nut />);
  }

  const beams = cornerBeams(w, h, y);

  return (
    <svg className="flowline" width={w} height={h} aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id="chrome-h" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" className="pipe-edge" />
          <stop offset="0.2" className="pipe-mid" />
          <stop offset="0.42" className="pipe-shine" />
          <stop offset="0.55" className="pipe-hi" />
          <stop offset="0.7" className="pipe-light" />
          <stop offset="1" className="pipe-edge" />
        </linearGradient>
        <linearGradient id="chrome-v" href="#chrome-h" x1="0" y1="0" x2="1" y2="0" />
        <linearGradient id="nut-h" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" className="nut-dark" />
          <stop offset="0.45" className="nut-mid" />
          <stop offset="0.6" className="nut-dark" />
          <stop offset="1" className="nut-dark" />
        </linearGradient>
        <linearGradient id="nut-v" href="#nut-h" x1="0" y1="0" x2="1" y2="0" />
        <radialGradient id="ball" cx="0.35" cy="0.35" r="0.75">
          <stop offset="0" className="pipe-hi" />
          <stop offset="1" className="pipe-mid" />
        </radialGradient>
      </defs>

      {beams.map((beam) => <Light key={beam.slot} {...beam} />)}

      {branchPath && <Chrome d={branchPath} className="fl-branch" />}
      <Chrome d={main} />
      {fittings}
      {geo.tabs.map((t, i) => <Valve key={i} x={t.x} y={y} open={t.active} />)}
    </svg>
  );
}
