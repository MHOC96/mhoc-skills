import React from "react";
import { clamp01, EASE, prog, springAt } from "../motion/motion";
import { beatAt, exitScale, Stage, TONE, wobble } from "./Paper";
import type { GraphicComponent } from "./shared";

const DIAL_Y = -48;
const R = 112;
const HEAVY = 52;
const LIGHT = -52;
const WATER = "#8FE3FF";
const WATER_DARK = "#35AEE8";

const polar = (deg: number, r: number): [number, number] => {
  const a = ((deg - 90) * Math.PI) / 180;
  return [Math.cos(a) * r, Math.sin(a) * r];
};
const arc = (from: number, to: number, r: number): string => {
  const [x1, y1] = polar(from, r);
  const [x2, y2] = polar(to, r);
  return `M${x1} ${y1} A${r} ${r} 0 0 1 ${x2} ${y2}`;
};

/** Block arrow pointing down, centred on 0,0, about 104 x 128. */
const ARROW = "M-24 -62 H24 Q28 -62 28 -58 V-4 H48 Q56 -3 51 5 L6 60 Q0 66 -6 60 L-51 5 Q-56 -3 -48 -4 H-28 V-58 Q-28 -62 -24 -62 Z";

const Arrow: React.FC<{ up: boolean; t: number; frame: number; fill: string; dark: string }> = ({ up, t, frame, fill, dark }) => {
  const dir = up ? -1 : 1;
  const pop = springAt(t + 1, 0, { damping: 11, stiffness: 300, mass: 0.7 });
  const stretch = 0.35 * wobble(t, 0, 3, 0.9);
  // Keeps nudging in its direction so the meaning stays visible.
  const nudge = t > 8 ? Math.max(0, Math.sin((frame - 8) * 0.42)) * 9 : 0;
  return (
    <g transform={`translate(150 ${-140 + dir * (nudge - 60 * (1 - pop))}) scale(${pop * (1 - stretch * 0.6)} ${dir * pop * (1 + stretch)})`}>
      <path d={ARROW} fill={fill} stroke={TONE.ink} strokeWidth={20} strokeLinejoin="round" />
      <path d={ARROW} fill={fill} />
      <path d="M8 -62 H24 Q28 -62 28 -58 V-4 H48 Q56 -3 51 5 L6 60 Q3 63 0 63 Q12 40 8 0 Z" fill={dark} />
    </g>
  );
};

const Drop: React.FC = () => (
  <g>
    <path d="M0 -46 C10 -24 32 -8 32 16 A32 32 0 0 1 -32 16 C-32 -8 -10 -24 0 -46 Z" fill={WATER} stroke={TONE.ink} strokeWidth={18} strokeLinejoin="round" />
    <path d="M0 -46 C10 -24 32 -8 32 16 A32 32 0 0 1 -32 16 C-32 -8 -10 -24 0 -46 Z" fill={WATER} />
    <path d="M4 -38 C12 -20 32 -6 32 16 A32 32 0 0 1 -14 45 C14 42 20 6 4 -38 Z" fill={WATER_DARK} />
    <ellipse cx={-13} cy={16} rx={6} ry={11} fill="#fff" transform="rotate(14 -13 16)" />
  </g>
);

export const Scale: GraphicComponent = ({ g, frame, theme }) => {
  const b0 = beatAt(g, 0, g.startFrame);
  const b1 = beatAt(g, 1, b0 + 20);
  const b2 = beatAt(g, 2, Infinity);
  // Beats before startFrame are states already reached: it still drops in, but nothing replays.
  const enter = Math.max(b0, g.startFrame);
  if (frame < enter) return null;

  // Drop in: accelerating fall, contact 5 frames later, squash and small bounce.
  const land = enter + 5;
  const fall = prog(frame + 1, enter, 6, (t) => t * t);
  const bounceT = clamp01((frame - land - 1) / 6);
  const bounce = Math.sin(bounceT * Math.PI) * 13;
  // The returning water drop hits the platform 5 frames after its beat... the needle follows it.
  const plop = b2 + 5;
  const squash = 0.15 * wobble(frame, land, 3.4, 0.95) + 0.08 * wobble(frame, plop, 3, 0.95) + 0.035 * wobble(frame, b1 + 2, 3, 0.9);
  const airStretch = frame < land ? 0.12 * fall : 0;
  const sy = 1 - squash + airStretch;
  const sx = 1 + squash * 0.7 - airStretch * 0.6;

  // Needle: jolts from light to heavy on landing, leans the wrong way before each swing.
  const needleSpring = { damping: 8.5, stiffness: 150, mass: 1 };
  const start = springAt(frame, b0 + 4, needleSpring);
  const down = springAt(frame, b1, needleSpring);
  const up = springAt(frame, plop, needleSpring);
  const windUp = 9 * Math.sin(prog(frame, b1 - 4, 5) * Math.PI) - 7 * Math.sin(prog(frame, plop - 4, 5) * Math.PI);
  const tremble = Math.sin(frame * 0.8) * 0.7;
  const angle = Math.max(-74, Math.min(74, LIGHT + (HEAVY - LIGHT) * (start - down + up) + windUp + tremble));

  const goingUp = frame >= plop;
  const showArrow = frame >= b1 + 2 && (goingUp || (frame < b2 && b1 >= enter));
  // The first drop leaves with the down swing; one comes back on b2.
  const leave = prog(frame, b1, 13);
  const back = prog(frame + 1, b2, 6, (t) => t * t);
  const arrowOut = frame >= b2 - 4 && frame < b2 ? 1 - prog(frame, b2 - 4, 4, EASE.anticipate) : 1;

  return (
    <Stage size={g.size} exit={exitScale(frame, g.endFrame)}>
      {/* the leaving drop starts behind the scale */}
      {frame >= b1 && leave < 1 ? (
        <g transform={`translate(${-70 - 70 * leave} ${-130 - 150 * leave * (1.7 - leave)}) rotate(${-20 * leave}) scale(${0.95 * Math.min(1, leave * 5) * (1 - clamp01((leave - 0.65) / 0.35))})`}>
          <Drop />
        </g>
      ) : null}
      <g transform={`translate(-14 ${190 - 340 * (1 - fall) - bounce}) scale(${sx} ${sy}) rotate(${frame < land ? -7 * (1 - fall) : 0}) translate(0 -190) scale(${Math.min(1, 0.4 + 0.3 * (frame - enter))}) translate(0 190)`}>
        <g transform="translate(0 -152)">
          {/* platform: dark side face, light top */}
          <rect x={-164} y={-206} width={328} height={358} rx={52} fill={TONE.ink} stroke={TONE.ink} strokeWidth={20} />
          <rect x={-164} y={-190} width={328} height={342} rx={52} fill={TONE.grey} />
          <rect x={-164} y={-206} width={328} height={338} rx={52} fill={TONE.white} />
          <path d="M-112 132 H112 A52 52 0 0 0 164 80 V62 A52 52 0 0 1 112 114 H-112 A52 52 0 0 1 -164 62 V80 A52 52 0 0 0 -112 132 Z" fill={TONE.mist} />
          {/* dial window */}
          <g transform={`translate(0 ${DIAL_Y - 24})`}>
            <path d={`M${-R - 14} 6 A${R + 14} ${R + 14} 0 0 1 ${R + 14} 6 Q${R + 14} 26 ${R - 6} 26 H${-R + 6} Q${-R - 14} 26 ${-R - 14} 6 Z`} fill={TONE.ink} />
            <path d={arc(-80, -28, R - 16)} stroke={theme.accent} strokeWidth={26} fill="none" />
            <path d={arc(-25, 25, R - 16)} stroke={TONE.white} strokeWidth={26} fill="none" />
            <path d={arc(28, 80, R - 16)} stroke={theme.accent2} strokeWidth={26} fill="none" />
            <g transform={`rotate(${angle})`}>
              <path d="M-11 4 L-4 -94 Q0 -102 4 -94 L11 4 Z" fill={TONE.white} stroke={TONE.ink} strokeWidth={12} strokeLinejoin="round" paintOrder="stroke" />
            </g>
            <circle cy={4} r={20} fill={TONE.white} />
            <circle cy={4} r={9} fill={TONE.ink} />
          </g>
          {/* where the feet go: this is what makes it a bathroom scale, not a gauge */}
          {[-1, 1].map((side) => (
            <g key={side} transform={`translate(${side * 56} 40) scale(${side} 1) rotate(7)`} fill="#6A6580">
              <path d="M-24 -26 C-26 -44 24 -48 28 -22 C31 -2 18 10 18 30 C18 66 -18 66 -18 32 C-18 12 -22 0 -24 -26 Z" />
              <circle cx={-17} cy={-53} r={11} />
              <circle cx={4} cy={-57} r={8} />
              <circle cx={20} cy={-51} r={6.5} />
              <circle cx={32} cy={-41} r={5.5} />
            </g>
          ))}
        </g>
      </g>
      {frame >= b2 && frame < plop ? (
        <g transform={`translate(-70 ${-330 + 150 * back}) scale(${Math.min(1, 0.5 + 0.25 * (frame - b2))}) scale(${1 - 0.12 * back} ${1 + 0.2 * back})`}>
          <Drop />
        </g>
      ) : null}
      {/* splash beads when it lands */}
      {frame >= plop && frame < plop + 9
        ? [-1.5, -0.7, 0.7, 1.5].map((d, i) => {
            const t = (frame - plop + 1) / 9;
            const h = i === 1 || i === 2 ? 78 : 46;
            return (
              <circle key={i} cx={-70 + d * 62 * t} cy={-172 - h * 4 * t * (1 - t) + 20 * t} r={14 * (1 - t * t)} fill={WATER} stroke={TONE.ink} strokeWidth={6} paintOrder="stroke" />
            );
          })
        : null}
      {showArrow && arrowOut > 0 ? (
        <g transform={`translate(150 -140) scale(${Math.max(0, arrowOut)}) translate(-150 140)`}>
          <Arrow
            up={goingUp}
            t={frame - (goingUp ? plop : b1 + 2)}
            frame={frame - (goingUp ? plop : b1 + 2)}
            fill={goingUp ? theme.accent2 : theme.accent}
            dark={goingUp ? TONE.pinkDark : TONE.yellowDark}
          />
        </g>
      ) : null}
    </Stage>
  );
};
