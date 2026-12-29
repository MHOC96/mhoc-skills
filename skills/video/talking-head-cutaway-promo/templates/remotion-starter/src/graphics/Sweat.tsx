/**
 * Sweat: drops burst out on beats[0], three stick and then run down.
 * Also holds the drop drawing and the frame that Flame and Splash share.
 * All drawing units are percent of the box width: -50..50 on both axes.
 */
import React from "react";
import { clamp01, EASE, noise1, prog, springAt } from "../motion/motion";
import type { PlanGraphic } from "../types";
import type { GraphicComponent } from "./shared";

export const INK = "#08080C";
export const WATER = { deep: "#0F7FCB", mid: "#38BDFF", light: "#B4EEFF", white: "#FFFFFF" };

/** Square drawing area centred on 0,0. Works inside a div and inside another svg. */
export const Stage: React.FC<{ size: number; children: React.ReactNode }> = ({ size, children }) => (
  <svg
    x={-size / 2}
    y={-size / 2}
    width={size}
    height={size}
    viewBox="-50 -50 100 100"
    style={{ position: "absolute", left: -size / 2, top: -size / 2, overflow: "visible" }}
  >
    <g strokeLinejoin="round" strokeLinecap="round" style={{ filter: "drop-shadow(0px 1.8px 1.7px rgba(0,0,0,0.55))" }}>
      {children}
    </g>
  </svg>
);

/** Frames of the exit, and its progress. 1 on the last frame of the range. */
export const EXIT = 6;
export const exitAt = (g: PlanGraphic, frame: number, delay = 0): number =>
  prog(frame, g.endFrame - 1 - EXIT + delay, EXIT - delay);

/** Drop with a round head of radius 1 at 0,0 and a tail pointing up; bend moves the tail tip. */
export const dropPath = (tail: number, bend = 0): string =>
  `M${bend} ${-tail}C${bend * 0.7 + 0.16} ${-tail * 0.66} 1 ${-0.66} 1 ${0.04}` +
  `C1 0.6 0.56 1 0 1C-0.56 1 -1 0.6 -1 0.04C-1 -0.66 ${bend * 0.7 - 0.16} ${-tail * 0.66} ${bend} ${-tail}Z`;

export interface DropProps {
  x: number;
  y: number;
  r: number;
  /** Degrees; 0 = tail up, head down. */
  rot?: number;
  sx?: number;
  sy?: number;
  tail?: number;
  bend?: number;
  outline?: number;
}

export const Drop: React.FC<DropProps> = ({ x, y, r, rot = 0, sx = 1, sy = 1, tail = 1.9, bend = 0, outline: line = 2.8 }) => {
  const outline = line * Math.min(1, r / 3);
  if (r * Math.min(sx, sy) < 0.25) return null;
  const d = dropPath(tail, bend);
  const big = r > 5;
  return (
    <g transform={`translate(${x} ${y}) rotate(${rot}) scale(${r * sx} ${r * sy})`}>
      <path d={d} fill={INK} stroke={INK} strokeWidth={(outline * 2) / r} />
      <path d={d} fill={WATER.deep} />
      <path d={dropPath(tail * 1.08, bend)} fill={WATER.mid} transform="translate(-0.1 -0.08) scale(0.86)" />
      {big ? (
        <>
          {/* Light coming back through the far side, then the window highlight. */}
          <path d="M0.72 0.1C0.74 0.5 0.42 0.8 0.04 0.8C0.32 0.64 0.52 0.42 0.72 0.1Z" fill={WATER.light} />
          <path d="M-0.36 -0.62C-0.66 -0.34 -0.78 0 -0.68 0.26C-0.6 0.44 -0.4 0.38 -0.42 0.18C-0.45 -0.1 -0.34 -0.3 -0.2 -0.5C-0.12 -0.64 -0.24 -0.74 -0.36 -0.62Z" fill={WATER.white} />
          <circle cx={-0.42} cy={0.56} r={0.11} fill={WATER.white} />
        </>
      ) : (
        <ellipse cx={-0.34} cy={-0.08} rx={0.2} ry={0.36} fill={WATER.white} />
      )}
    </g>
  );
};

const smooth = (t: number): number => t * t * (3 - 2 * t);
/** Clings, slips, clings, then lets go: share of the way run. */
const slip = (t: number): number => 0.3 * smooth(clamp01(t / 0.3)) + 0.7 * smooth(clamp01((t - 0.42) / 0.58));

interface Runner { x: number; y: number; r: number; run: number; wait: number; from: number }
const RUNNERS: Runner[] = [
  { x: -33, y: -20, r: 10, run: 50, wait: 6, from: 62 },
  { x: 33, y: -26, r: 11, run: 46, wait: 10, from: -70 },
  { x: -1, y: -11, r: 18, run: 34, wait: 8, from: 0 },
];

/** Direction in degrees (0 = right, -90 = up), speed in units per frame, radius. */
const FLYERS = [
  [-121, 9.6, 5.4], [-101, 11.4, 4.4], [-82, 11.6, 5.6], [-62, 9.4, 4.6], [150, 4.6, 4.6], [32, 4.2, 4.6],
] as const;
const G = 0.95;
/** The first visible frame is already well under way, so the hit lands on the beat. */
const HEAD_START = 1.7;

export const Sweat: GraphicComponent = ({ g, frame }) => {
  const beat = g.beats[0] ?? g.startFrame;
  const t = frame - beat + (frame >= beat ? HEAD_START : 1);
  if (frame < g.startFrame || frame >= g.endFrame) return null;
  if (t <= 0) {
    // The drop swells before it bursts.
    const k = clamp01((t + 4) / 4);
    return k > 0 ? <Stage size={g.size}><Drop x={0} y={2} r={5 * k} tail={1.2} sx={1 + 0.2 * k} /></Stage> : null;
  }
  const room = Math.min(44, Math.max(12, g.endFrame - EXIT - beat - 10));

  return (
    <Stage size={g.size}>
      {/* Burst lines */}
      {t < 7
        ? Array.from({ length: 8 }, (_, i) => {
            const a = (i / 8) * Math.PI * 2 + 0.3;
            const r1 = 20 + 22 * prog(t, 0, 6, EASE.snap);
            const r0 = 16 + 27 * prog(t, 1, 6, EASE.snap);
            if (r1 - r0 < 0.6) return null;
            const p = { x1: Math.cos(a) * r0, y1: Math.sin(a) * r0, x2: Math.cos(a) * r1, y2: Math.sin(a) * r1 };
            return (
              <g key={i}>
                <line {...p} stroke={INK} strokeWidth={8} />
                <line {...p} stroke={WATER.white} strokeWidth={3.6} />
              </g>
            );
          })
        : null}
      {FLYERS.map(([deg, v, r], i) => {
        const a = (deg * Math.PI) / 180;
        const life = 14 + (i % 3) * 2;
        const vx = Math.cos(a) * v * 0.8;
        const vy = Math.sin(a) * v + G * t;
        const sp = Math.hypot(vx, vy);
        const k = Math.min(1, t / 2) * (1 - prog(t, life - 5, 5)) * (1 - exitAt(g, frame));
        return (
          <Drop
            key={i}
            x={vx * t}
            y={2 + Math.sin(a) * v * t + (G * t * t) / 2}
            r={r * k}
            rot={(Math.atan2(vy, vx) * 180) / Math.PI - 90}
            tail={1.5 + sp * 0.12}
            outline={2.4}
          />
        );
      })}
      {RUNNERS.map((q, i) => {
        const begin = beat + q.wait;
        const pathY = (f: number): number => q.y + q.run * slip(clamp01((f - begin) / room));
        const pathX = (f: number): number => q.x + 1.5 * noise1(`run${i}`, pathY(f) * 0.11);
        const out = springAt(t, 0, { damping: 15, stiffness: 300, mass: 0.9 });
        const e = exitAt(g, frame, i % 2);
        const fall = 16 * e * e;
        const x = pathX(frame) * out;
        const y = pathY(frame) * out + fall;
        const v = pathY(frame + 0.5) - pathY(frame - 0.5);
        // Jelly wobble: after landing and again whenever the speed changes.
        const land = Math.exp(-Math.max(0, t - 3) / 6) * Math.sin((t - 3) * 0.95) * 0.17;
        const jerk = (pathY(frame + 1.5) - 2 * pathY(frame) + pathY(frame - 1.5)) * 0.09;
        const live = 0.025 * Math.sin(frame * 0.42 + i * 2);
        const sy = Math.max(0.8, 1 + land + live + v * 0.085 + jerk);
        const grow = springAt(t, 0, { damping: 13, stiffness: 330, mass: 0.8 });
        const r = q.r * grow * (1 - EASE.anticipate(e));
        const sx = 1 / Math.sqrt(sy);
        const lag = pathY(frame) - pathY(frame - 12);
        // Long enough to show above the tail, otherwise not drawn.
        const topY = y - q.r * 1.5 - lag * 1.25;
        const hw = q.r * 0.42 * (1 - e) * clamp01((lag - 6) / 6);
        const tx = pathX(frame - 12) * out;
        return (
          <g key={i}>
            {/* Wet trail and the beads it leaves behind */}
            {[0.22, 0.58].map((s, j) => {
              const by = q.y - q.r + q.run * s;
              const passed = frame - begin;
              let since = 0;
              for (let n = 0; n <= passed && since === 0; n++) {
                if (pathY(begin + n) - q.r * 2.2 > by) since = passed - n + 1;
              }
              const br = (2.1 + 0.5 * ((i + j) % 3)) * prog(since, 0, 3, EASE.overshoot) * (1 - prog(since, 12, 9)) * (1 - e);
              return br > 0.2 ? (
                <g key={j}>
                  <circle cx={q.x + (j % 2 ? 0.9 : -0.8)} cy={by} r={br + 2} fill={INK} />
                  <circle cx={q.x + (j % 2 ? 0.9 : -0.8)} cy={by} r={br} fill={WATER.light} />
                </g>
              ) : null;
            })}
            {lag > 6 && hw > 0.2 ? (
              <>
                <path d={`M${tx} ${topY}Q${x + hw} ${(topY + y) / 2} ${x + hw} ${y}L${x - hw} ${y}Q${x - hw} ${(topY + y) / 2} ${tx} ${topY}Z`} fill={INK} stroke={INK} strokeWidth={4.8} />
                <path d={`M${tx} ${topY}Q${x + hw} ${(topY + y) / 2} ${x + hw} ${y}L${x - hw} ${y}Q${x - hw} ${(topY + y) / 2} ${tx} ${topY}Z`} fill={WATER.light} />
              </>
            ) : null}
            <Drop
              x={x} y={y} r={r} sx={sx} sy={sy}
              rot={q.from * (1 - prog(t, 3, 8, EASE.keynote))}
              tail={1.85 + v * 0.1}
              bend={0.35 * noise1(`tail${i}`, frame * 0.16) + (tx - x) * 0.05}
              outline={i === 2 ? 3.1 : 2.8}
            />
          </g>
        );
      })}
    </Stage>
  );
};
