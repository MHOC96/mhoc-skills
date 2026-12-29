import React from "react";
import type { PlanGraphic } from "../types";
import { EASE, prog, springAt } from "../motion/motion";
import { beatAt, exitScale, Stage, TONE, wobble } from "./Paper";
import type { GraphicComponent } from "./shared";

/**
 * Optional plan field for this kind. `size` is always the full WIDTH:
 * grid   = 2 x 2, height = size (default)
 * column = 4 stacked, height = 4.27 x size
 * row    = 4 side by side, height = 0.25 x size
 */
export type ChecklistLayout = "grid" | "column" | "row";
export type ChecklistGraphic = PlanGraphic & { layout?: ChecklistLayout };

/** Icons are drawn in a 100-unit tile centred on 0,0. `t` = frames since the tile arrived. */
type IconProps = { t: number; accent: string; accent2: string };
const line = { stroke: TONE.ink, strokeLinejoin: "round" as const, strokeLinecap: "round" as const };

const Plate: React.FC<IconProps> = ({ t, accent }) => {
  const poke = 9 * wobble(t, 5, 4, 0.8);
  return (
    <g>
      <circle cx={-9} cy={2} r={29} fill={TONE.white} strokeWidth={5} {...line} />
      <circle cx={-9} cy={2} r={22} fill={TONE.grey} />
      {/* one small portion: a fried egg */}
      <path d="M-24 -6 C-22 -17 -10 -13 -5 -15 C4 -18 11 -8 6 0 C4 5 12 10 5 16 C-1 21 -6 15 -13 18 C-23 21 -28 11 -23 5 C-21 1 -25 -2 -24 -6 Z" fill={TONE.white} />
      <circle cx={-10} cy={1} r={9.5} fill={accent} />
      <path d="M-1.5 -3 A9.5 9.5 0 0 1 -17 7.5 A12 12 0 0 0 -1.5 -3 Z" fill={TONE.yellowDark} />
      <g transform={`translate(32 ${poke * 0.6}) rotate(${poke})`}>
        <path d="M-9 -31 V-15 Q-9 -6 -4 -4 V29 Q-4 33 0 33 Q4 33 4 29 V-4 Q9 -6 9 -15 V-31 H4.5 V-17 H2.2 V-31 H-2.2 V-17 H-4.5 V-31 Z" fill={TONE.white} strokeWidth={5} paintOrder="stroke" {...line} />
      </g>
    </g>
  );
};

const Dumbbell: React.FC<IconProps> = ({ t, accent }) => {
  const lift = 12 * wobble(t, 5, 4.5, 0.75);
  return (
    <g transform={`translate(0 ${-Math.abs(lift) * 0.5}) rotate(${-28 + lift})`}>
      <rect x={-20} y={-6} width={40} height={12} fill={TONE.mist} strokeWidth={5} {...line} />
      {[-1, 1].map((s) => (
        <g key={s} transform={`scale(${s} 1)`}>
          <rect x={31} y={-13} width={11} height={26} rx={4} fill={TONE.mist} strokeWidth={5} {...line} />
          <rect x={14} y={-25} width={18} height={50} rx={6} fill={TONE.white} strokeWidth={5} {...line} />
          <rect x={16.5} y={7} width={13} height={15.5} rx={3.5} fill={accent} />
        </g>
      ))}
    </g>
  );
};

const Shoe: React.FC<IconProps> = ({ t, accent, accent2 }) => {
  // Two quick steps.
  const s = t > 4 && t < 18 ? Math.sin(((t - 4) / 7) * Math.PI) : 0;
  const hop = Math.abs(s) * 8;
  return (
    <g transform={`translate(1 ${3 - hop}) rotate(${-6 - s * 7})`}>
      <path d="M-35 -23 Q-37 -26 -32 -27 Q-28 -27 -26 -23 Q-21 -15 -12 -17 Q-6 -19 -2 -24 Q2 -27 6 -22 Q14 -10 27 -6 Q41 -2 41 13 H-38 Q-39 -4 -35 -23 Z" fill={accent2} strokeWidth={5} {...line} />
      <path d="M-35.5 -20 Q-26 -8 -22 13 H-37 Q-38 -4 -35.5 -20 Z" fill={TONE.pinkDark} />
      <path d="M25 -6.5 Q40 -3 41 12 H20 Q18 1 25 -6.5 Z" fill={TONE.pinkDark} />
      <path d="M1 -8 L10 -16 M9 -2 L18 -10" strokeWidth={10} {...line} />
      <path d="M1 -8 L10 -16 M9 -2 L18 -10" stroke="#fff" strokeWidth={5} strokeLinecap="round" />
      <path d="M-41 11 H43 Q45 25 35 25 H-33 Q-42 25 -41 11 Z" fill={accent} strokeWidth={5} {...line} />
      <path d="M-39 18.5 H42.5 Q41 23 35 23 H-33 Q-38 23 -39 18.5 Z" fill={TONE.yellowDark} />
    </g>
  );
};

const STAR = "M0 -10 Q1.6 -1.6 10 0 Q1.6 1.6 0 10 Q-1.6 1.6 -10 0 Q-1.6 -1.6 0 -10 Z";
const Moon: React.FC<IconProps> = ({ t, accent }) => {
  const rock = 14 * wobble(t, 4, 7, 0.45);
  const star = (d: number) => springAt(t, d, { damping: 9, stiffness: 260, mass: 0.7 }) * (1 + 0.14 * Math.sin((t + d * 3) * 0.3));
  return (
    <g>
      <g transform={`rotate(${rock})`}>
        <path d="M8 -33 A34 34 0 1 0 32 13 A27 27 0 0 1 8 -33 Z" fill={accent} strokeWidth={5} {...line} />
        <path d="M-24 -14 A31 31 0 0 0 27 17.5 A34 34 0 0 1 -30 8 A34 34 0 0 1 -24 -14 Z" fill={TONE.yellowDark} />
      </g>
      <path d={STAR} fill="#fff" transform={`translate(26 -20) scale(${1.15 * star(6)})`} />
      <path d={STAR} fill="#fff" transform={`translate(12 -2) scale(${0.65 * star(10)})`} />
    </g>
  );
};

const ICONS = [Plate, Dumbbell, Shoe, Moon];

/** Tile centres in 400-unit coordinates, and the scale of a 100-unit tile. */
const PLACE: Record<ChecklistLayout, { at: [number, number][]; k: number }> = {
  grid: { at: [[-101, -101], [101, -101], [-101, 101], [101, 101]], k: 1.76 },
  column: { at: [-654, -218, 218, 654].map((y) => [0, y]), k: 3.7 },
  row: { at: [-150.5, -50.2, 50.2, 150.5].map((x) => [x, 0]), k: 0.87 },
};

export const Checklist: GraphicComponent = ({ g, frame, theme }) => {
  const layout = (g as ChecklistGraphic).layout ?? "grid";
  const { at, k } = PLACE[layout] ?? PLACE.grid;
  const b0 = beatAt(g, 0, g.startFrame);
  const tiles = [
    { fill: theme.accent, dark: TONE.yellowDark },
    { fill: theme.accent2, dark: TONE.pinkDark },
    { fill: TONE.white, dark: TONE.grey },
    { fill: "#4B3A9E", dark: "#2C2068" },
  ];

  return (
    <Stage size={g.size} exit={1}>
      {ICONS.map((Icon, i) => {
        const beat = beatAt(g, i, b0 + i * 12);
        const t = frame - beat;
        if (t < 0) return null;
        const [x, y] = at[i] as [number, number];
        const pop = springAt(t + 1, 0, { damping: 11, stiffness: 270, mass: 0.75 });
        const squash = 0.2 * wobble(t, 3, 3.2, 0.95);
        // The other tiles duck a little when a new one lands.
        const nudge = [1, 2, 3].reduce((s, j) => {
          const other = beatAt(g, j, b0 + j * 12);
          return j > i ? s + 0.045 * wobble(frame, other + 3, 3, 0.95) : s;
        }, 0);
        const tickT = t - 9;
        const badge = springAt(tickT + 1, 0, { damping: 10, stiffness: 330, mass: 0.65 });
        const tick = prog(tickT, 1, 5, EASE.snap);
        const exit = exitScale(frame, g.endFrame);
        const s = k * pop * exit * (1 - nudge);
        const { fill, dark } = tiles[i] as { fill: string; dark: string };
        return (
          <g key={i} transform={`translate(${x} ${y}) rotate(${(i % 2 ? 1 : -1) * (14 * (1 - pop) + 2) + (1 - Math.min(1, exit)) * 16}) scale(${s * (1 + squash * 0.7)} ${s * (1 - squash)})`}>
            <rect x={-50} y={-50} width={100} height={100} rx={25} fill={dark} stroke={TONE.ink} strokeWidth={9} paintOrder="stroke" />
            <rect x={-50} y={-50} width={100} height={92} rx={25} fill={fill} />
            <g transform="translate(-1 -5) scale(0.98)">
              <Icon t={t} accent={theme.accent} accent2={theme.accent2} />
            </g>
            {badge > 0 ? (
              <g transform={`translate(37 36) scale(${badge}) rotate(${-30 * (1 - badge)})`}>
                <circle r={18} fill={TONE.ink} stroke="#fff" strokeWidth={4.5} />
                <path d="M-8.5 0.5 L-2.5 6.5 L9 -6" pathLength={1} strokeDasharray="1 1" strokeDashoffset={1 - tick} opacity={tick > 0 ? 1 : 0} fill="none" stroke={theme.accent} strokeWidth={6.5} strokeLinecap="round" strokeLinejoin="round" />
              </g>
            ) : null}
          </g>
        );
      })}
    </Stage>
  );
};
