import React from "react";
import { measureText } from "@remotion/layout-utils";
import { LATIN_FONT, useCaptionFonts } from "../captions/fonts";
import { clamp01, EASE, prog, springAt } from "../motion/motion";
import type { GraphicComponent, GraphicProps } from "./shared";

/* ---- Small helpers, also used by Scale, Battery and Checklist ---- */

/** Flat tones shared by these graphics. Yellow and pink come from the theme. */
export const TONE = {
  ink: "#15101D",
  white: "#FFFFFF",
  mist: "#D5D9E6",
  grey: "#A9AFC2",
  yellowDark: "var(--accent-dark)",
  pinkDark: "var(--accent2-dark)",
};

/** Beat i, or a fallback when the plan gives fewer beats. */
export const beatAt = (g: GraphicProps["g"], i: number, fallback: number): number =>
  g.beats[i] ?? fallback;

/** Decaying wobble after a hit: 1 on the hit frame, then swings around 0. Use it for squash and shake. */
export const wobble = (frame: number, hit: number, decay = 4, speed = 1): number =>
  frame < hit ? 0 : Math.exp(-(frame - hit) / decay) * Math.cos((frame - hit) * speed);

/** Exit scale over the last 6 frames: a small swell, then a fast collapse. 0 at endFrame. */
const EXIT = [1, 1.07, 1.02, 0.74, 0.4, 0.13, 0];
export const exitScale = (frame: number, endFrame: number): number => {
  const t = frame - (endFrame - 6);
  if (t <= 0) return 1;
  return EXIT[Math.min(6, Math.floor(t))] as number;
};

/** SVG group centred on 0,0, drawn in 400-unit coordinates across `size`, with one soft shadow. */
export const Stage: React.FC<{ size: number; exit: number; children: React.ReactNode }> = ({ size, exit, children }) => (
  <g transform={`scale(${size / 400})`} style={{ filter: "drop-shadow(0 9px 10px rgba(0,0,0,0.6))" }}>
    <g transform={`scale(${exit}) rotate(${(1 - Math.min(1, exit)) * -14})`}>{children}</g>
  </g>
);

/* ---- Paper ---- */

const W = 284;
const H = 372;
const PAD = 22;
const HEAD_H = 140;

/** Breaks a heading into the lines that allow the largest type. */
const fitHeading = (label: string): { lines: string[]; font: number } => {
  const words = label.toUpperCase().split(/\s+/).filter(Boolean);
  const em = (s: string) =>
    measureText({ text: s, fontFamily: LATIN_FONT.family, fontWeight: LATIN_FONT.weight, fontSize: 100 }).width / 100;
  let best = { lines: [] as string[], font: 0 };
  for (let mask = 0; mask < 1 << Math.max(0, Math.min(words.length, 9) - 1); mask++) {
    const lines: string[] = [];
    words.forEach((w, i) => {
      if (i === 0 || mask & (1 << (i - 1))) lines.push(w);
      else lines[lines.length - 1] += ` ${w}`;
    });
    const font = Math.min((W - PAD * 2) / Math.max(...lines.map(em)), HEAD_H / (lines.length * 1.14), 104);
    if (font > best.font + 0.01) best = { lines, font };
  }
  return best;
};

const BARS = [0.94, 1, 0.6];
const MARKED = 1;
const HEAD_BAND = HEAD_H + 34;
const barY = (i: number) => -H / 2 + HEAD_BAND + 42 + i * 52;

const Page: React.FC<{
  label: string;
  band: string;
  bandDark: string;
  text: string;
  mark: number;
  yellow: string;
}> = ({ label, band, bandDark, text, mark, yellow }) => {
  const { lines, font } = fitHeading(label);
  const x = -W / 2;
  const y = -H / 2;
  const fold = 46;
  const outline = `M${x + 16} ${y} H${-x - 16} Q${-x} ${y} ${-x} ${y + 16} V${-y - fold} L${-x - fold} ${-y} H${x + 16} Q${x} ${-y} ${x} ${-y - 16} V${y + 16} Q${x} ${y} ${x + 16} ${y} Z`;
  const inner = W - PAD * 2;
  const lh = font * 1.14;
  const first = y + HEAD_BAND / 2 - (lines.length * lh) / 2 + lh / 2;
  return (
    <g>
      <path d={outline} fill={TONE.white} stroke={TONE.ink} strokeWidth={20} strokeLinejoin="round" />
      <path d={outline} fill={TONE.white} />
      {/* masthead */}
      <path d={`M${x} ${y + HEAD_BAND} V${y + 16} Q${x} ${y} ${x + 16} ${y} H${-x - 16} Q${-x} ${y} ${-x} ${y + 16} V${y + HEAD_BAND} Z`} fill={band} />
      <rect x={x} y={y + HEAD_BAND - 10} width={W} height={10} fill={bandDark} />
      {lines.map((l, i) => (
        <text
          key={i}
          x={x + PAD}
          y={first + i * lh + font * 0.37}
          fontFamily={LATIN_FONT.family}
          fontWeight={LATIN_FONT.weight}
          fontSize={font}
          fill={text}
        >
          {l}
        </text>
      ))}
      {lines.length === 0
        ? [0.86, 0.55].map((w, i) => (
            <rect key={i} x={x + PAD} y={y + 34 + i * 60} width={inner * w} height={38} rx={10} fill={text} />
          ))
        : null}
      {/* abstract body lines */}
      {BARS.map((w, i) => (
        <g key={i}>
          {i === MARKED && mark > 0 ? (
            <path
              d={`M${x + PAD - 10} ${barY(i) - 27} L${x + PAD - 10 + (inner + 18) * mark} ${barY(i) - 31} l-6 60 L${x + PAD - 7} ${barY(i) + 28} Z`}
              fill={yellow}
            />
          ) : null}
          <rect
            x={x + PAD}
            y={barY(i) - (i === MARKED && mark > 0.5 ? 9 : 12)}
            width={inner * w}
            height={i === MARKED && mark > 0.5 ? 18 : 24}
            rx={12}
            fill={i === MARKED && mark > 0.5 ? "#4A4458" : "#B9BECD"}
          />
        </g>
      ))}
      {/* folded corner */}
      <path d={`M${-x} ${-y - fold} L${-x - fold} ${-y} V${-y - fold + 10} Q${-x - fold} ${-y - fold} ${-x - fold + 10} ${-y - fold} Z`} fill={TONE.grey} stroke={TONE.ink} strokeWidth={5} strokeLinejoin="round" />
    </g>
  );
};

/** Highlighter pen; its tip is at 0,0 and the body leans up to the right. */
const Pen: React.FC<{ yellow: string }> = ({ yellow }) => (
  <g transform="rotate(32)" stroke={TONE.ink} strokeWidth={9} strokeLinejoin="round">
    <path d="M-10 0 L10 -8 V-28 H-10 Z" fill={yellow} />
    <path d="M-10 -26 H10 L22 -52 H-22 Z" fill={TONE.mist} />
    <rect x={-22} y={-150} width={44} height={100} rx={9} fill={yellow} />
    <rect x={5} y={-145} width={13} height={90} fill={TONE.yellowDark} stroke="none" />
    <rect x={-22} y={-168} width={44} height={30} rx={8} fill={TONE.ink} />
  </g>
);

const SWEEP = 9;

export const Paper: GraphicComponent = ({ g, frame, theme }) => {
  const fontsReady = useCaptionFonts();
  const b0 = beatAt(g, 0, g.startFrame);
  const b1 = beatAt(g, 1, b0 + 20);
  const b2 = beatAt(g, 2, Infinity);
  const b3 = beatAt(g, 3, Infinity);
  if (!fontsReady || frame < b0) return null;

  const side = g.x < 540 ? -1 : 1;
  const land = b2 + 4;

  // Page 1: slides in fast from the nearer edge, tilts past its rest angle, settles.
  const enter = springAt(frame + 1, b0, { damping: 17, stiffness: 230, mass: 0.9 });
  const lean = springAt(frame + 1, b0, { damping: 9, stiffness: 150, mass: 0.9 });
  // Pressed down when page 2 hits, then stays pushed aside.
  const hit = frame >= land ? wobble(frame, land, 3.5, 0.9) : 0;
  const aside = springAt(frame, land - 1, { damping: 14, stiffness: 220, mass: 0.9 });
  const float = Math.sin((frame - b0) * 0.09) * 2.5;

  const p1x = side * 460 * (1 - enter) - 20 * aside;
  const p1r = -5 + side * 26 * (1 - lean) - 6 * aside - 2 * hit;

  // Page 2: falls towards the picture, stamps, squashes.
  const fall = prog(frame + 1, b2, 5, (t) => t * t);
  const p2s = (1.4 - 0.4 * fall) * Math.min(1, 0.55 + 0.25 * (frame - b2 + 1)) * (1 - 0.05 * hit);
  const p2r = 13 - 9 * fall + 3 * (frame > land ? Math.exp(-(frame - land) / 5) * Math.sin((frame - land) * 0.8) : 0);

  const mark1 = prog(frame, b1, SWEEP, EASE.keynote);
  const mark2 = prog(frame, b3, SWEEP, EASE.keynote);

  const pen = (start: number) => {
    if (frame < start - 5 || frame > start + SWEEP + 7) return null;
    const inn = prog(frame, start - 5, 5, EASE.snap);
    const m = prog(frame, start, SWEEP, EASE.keynote);
    const out = prog(frame, start + SWEEP, 7, EASE.anticipate);
    const x = -W / 2 + PAD - 8 + (W - PAD * 2 + 14) * m + 150 * (1 - inn) + 130 * out;
    const y = barY(MARKED) + 12 - 170 * (1 - inn) - 190 * out;
    return (
      <g transform={`translate(${x} ${y}) rotate(${14 * (1 - inn) + 10 * Math.sin(m * Math.PI) + 16 * out}) scale(${clamp01(inn * 2) * (1 - 0.9 * clamp01(out))})`}>
        <Pen yellow={theme.accent} />
      </g>
    );
  };

  return (
    <Stage size={g.size} exit={exitScale(frame, g.endFrame)}>
      <g transform="scale(1.12)">
      <g transform={`translate(${p1x} ${float}) rotate(${p1r}) scale(${1 - 0.03 * hit})`}>
        <Page label={g.labels?.[0] ?? ""} band={theme.accent2} bandDark={TONE.pinkDark} text={TONE.white} mark={mark1} yellow={theme.accent} />
        {pen(b1)}
      </g>
      {frame >= b2 ? (
        <g transform={`translate(${16 + 40 * (1 - fall)} ${8 - 130 * (1 - fall) + float * 0.6}) rotate(${p2r}) scale(${p2s})`}>
          <rect x={-W / 2 - 4} y={-H / 2 + 8} width={W + 2} height={H} rx={18} fill="#000" opacity={0.28} transform={`translate(${-10 - 40 * (1 - fall)} ${6 + 60 * (1 - fall)})`} />
          <Page label={g.labels?.[1] ?? ""} band="#2B2140" bandDark={theme.accent} text={theme.accent} mark={mark2} yellow={theme.accent} />
          {b3 < Infinity ? pen(b3) : null}
        </g>
      ) : null}
      </g>
    </Stage>
  );
};
