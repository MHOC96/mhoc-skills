import React from "react";
import { AbsoluteFill } from "remotion";
import { measureText } from "@remotion/layout-utils";
import { LATIN_FONT, useCaptionFonts } from "../captions/fonts";
import { clamp01, EASE, prog, springAt } from "../motion/motion";
import type { SceneComponent } from "./shared";

/* ---- Small helpers, also used by Battery and Habits ---- */

/** Fixed pseudo-random value 0..1 for item i. */
export const rand = (i: number, salt = 0): number => {
  const v = Math.sin(i * 127.1 + salt * 311.7 + 17.3) * 43758.5453;
  return v - Math.floor(v);
};

const channel = (hex: string, i: number): number => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);
/** Mix of two #rrggbb colours. */
export const mix = (a: string, b: string, t: number): string => {
  const k = clamp01(t);
  return `rgb(${[0, 1, 2].map((i) => Math.round(channel(a, i) + (channel(b, i) - channel(a, i)) * k)).join(",")})`;
};
/** #rrggbb with opacity. */
export const alpha = (hex: string, a: number): string =>
  `rgba(${channel(hex, 0)},${channel(hex, 1)},${channel(hex, 2)},${clamp01(a)})`;

/** Soft light drawn as a gradient, so it costs almost nothing. */
export const Glow: React.FC<{ x: number; y: number; r: number; color: string; opacity: number; squash?: number }> = ({
  x, y, r, color, opacity, squash = 1,
}) =>
  opacity <= 0 ? null : (
    <div
      style={{
        position: "absolute", left: x - r, top: y - r * squash, width: r * 2, height: r * 2 * squash,
        background: `radial-gradient(closest-side, ${alpha(color, opacity)}, ${alpha(color, opacity * 0.42)} 42%, ${alpha(color, 0)})`,
      }}
    />
  );

/** Floating specks at different depths. Near ones are larger, softer and faster. */
export const Dust: React.FC<{ frame: number; count: number; color: string; rise: number; opacity?: number; salt?: number }> = ({
  frame, count, color, rise, opacity = 1, salt = 0,
}) => (
  <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0 }}>
    {Array.from({ length: count }, (_, i) => {
      const depth = rand(i, salt + 1) ** 2;
      const y = rand(i, salt + 2) * 1500 - frame * rise * (0.35 + depth * 1.6);
      const yy = ((y % 1500) + 1500) % 1500 - 60;
      const x = rand(i, salt + 3) * 1080 + Math.sin(frame * 0.05 + i) * 22 * (0.4 + depth);
      const blink = 0.6 + 0.4 * Math.sin(frame * 0.15 + i * 2.4);
      return <circle key={i} cx={x} cy={yy} r={1.6 + depth * 9} fill={color} opacity={opacity * blink * (0.75 - depth * 0.5)} />;
    })}
  </svg>
);

export const Vignette: React.FC<{ strength?: number }> = ({ strength = 0.7 }) => (
  <AbsoluteFill style={{ background: `radial-gradient(75% 60% at 50% 32%, rgba(0,0,0,0) 45%, rgba(0,0,0,${strength}) 100%)` }} />
);

/* ---- Research ---- */

const INK = "#15101D";
const CX = 520;
const CY = 540;

/** Bookshelf walls on both sides, projected by hand so depth can fade to dark. */
const BOOKS = [-1, 1].flatMap((side) =>
  Array.from({ length: 7 }, (_, shelf) => {
    const out: { side: number; y: number; h: number; z0: number; z1: number; tone: string }[] = [];
    let z = -300;
    for (let i = 0; z < 4200; i++) {
      const id = i + shelf * 60 + (side + 1) * 900;
      const w = 95 + rand(id, 1) * 120;
      const r = rand(id, 3);
      const tone = r > 0.93 ? "#A87A12" : r > 0.86 ? "#A3208A" : r > 0.6 ? "#4A3A78" : r > 0.3 ? "#352A5A" : "#2A2148";
      out.push({ side, y: 1250 - shelf * 370, h: 225 + rand(id, 2) * 100, z0: z, z1: z + w - 9, tone });
      z += w;
    }
    return out;
  }).flat(),
);
const project = (x: number, y: number, z: number): string => {
  const s = 1000 / (1000 + z);
  return `${(CX + x * s).toFixed(1)},${(CY + y * s).toFixed(1)}`;
};
const Library: React.FC<{ dolly: number }> = ({ dolly }) => {
  const near = -520;
  return (
    <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0 }}>
      {[-1, 1].flatMap((side) =>
        Array.from({ length: 7 }, (_, s) => {
          const y = 1250 - s * 370;
          const x = side * 640;
          return (
            <polygon
              key={`${side}${s}`}
              points={[project(x, y, near), project(x, y, 4200), project(x, y + 26, 4200), project(x, y + 26, near)].join(" ")}
              fill="#5B4694"
              opacity={0.55}
            />
          );
        }),
      )}
      {BOOKS.map((b, i) => {
        const z0 = Math.max(near, b.z0 - dolly);
        const z1 = b.z1 - dolly;
        if (z1 <= near) return null;
        const x = b.side * 640;
        const fog = clamp01((z0 - 100) / 3300);
        return (
          <polygon
            key={i}
            points={[project(x, b.y - b.h, z0), project(x, b.y - b.h, z1), project(x, b.y, z1), project(x, b.y, z0)].join(" ")}
            fill={mix(b.tone, "#1B1233", fog)}
          />
        );
      })}
    </svg>
  );
};

type SheetProps = { w: number; label?: string; band: string; bandDark: string; text: string; mark?: number; yellow: string; shade: number };
const SH = 1.34;
const LINES = [1, 0.96, 1, 0.9, 0.98, 0.7, 1, 0.94, 0.6];
/** Drawn on a 600-unit wide page. The marked line is LINES[1]. */
const lineY = (i: number) => 300 + i * 56;

const Sheet: React.FC<SheetProps> = ({ w, label, band, bandDark, text, mark = 0, yellow, shade }) => {
  let font = 0;
  const t = label?.toUpperCase();
  if (t) {
    const m = measureText({ text: t, fontFamily: LATIN_FONT.family, fontWeight: LATIN_FONT.weight, fontSize: 100 });
    font = Math.min((516 / m.width) * 100, 190);
  }
  const H = 600 * SH;
  return (
    <svg width={w} height={w * SH} viewBox={`0 0 600 ${H}`} style={{ display: "block", overflow: "visible" }}>
      <rect x={14} y={20} width={600} height={H} rx={14} fill="#05030A" opacity={0.5} />
      <rect width={600} height={H} rx={14} fill="#F6F4FB" />
      <path d="M0 218 V14 Q0 0 14 0 H586 Q600 0 600 14 V218 Z" fill={band} />
      <rect y={210} width={600} height={12} fill={bandDark} />
      {t ? (
        <text x={42} y={106 + font * 0.37} fontFamily={LATIN_FONT.family} fontWeight={LATIN_FONT.weight} fontSize={font} fill={text}>{t}</text>
      ) : (
        <g fill={text}>
          <rect x={42} y={52} width={430} height={46} rx={10} />
          <rect x={42} y={122} width={260} height={46} rx={10} />
        </g>
      )}
      {LINES.map((k, i) => (
        <g key={i}>
          {i === 1 && mark > 0 ? (
            <path d={`M24 ${lineY(i) - 27} L${24 + 552 * mark} ${lineY(i) - 32} l-10 66 L28 ${lineY(i) + 29} Z`} fill={yellow} />
          ) : null}
          <rect x={42} y={lineY(i) - 12} width={516 * k} height={24} rx={12} fill={i === 1 && mark > 0.5 ? "#3B3350" : "#BDB9CE"} />
        </g>
      ))}
      {/* light falls off away from the lamp */}
      <rect width={600} height={H} rx={14} fill="#160C2C" opacity={shade} />
    </svg>
  );
};

/** Highlighter with its tip at 0,0. */
const Highlighter: React.FC<{ yellow: string }> = ({ yellow }) => (
  <g stroke={INK} strokeWidth={9} strokeLinejoin="round">
    <path d="M-10 0 L10 -8 V-28 H-10 Z" fill={yellow} />
    <path d="M-10 -26 H10 L22 -52 H-22 Z" fill="#D5D9E6" />
    <rect x={-22} y={-168} width={44} height={118} rx={9} fill={yellow} />
    <rect x={5} y={-163} width={13} height={108} fill="var(--accent-dark)" stroke="none" />
    <rect x={-15} y={-150} width={6} height={80} rx={3} fill="#FFF3B0" stroke="none" />
    <rect x={-22} y={-196} width={44} height={46} rx={8} fill={INK} />
  </g>
);

/** Settled place of each side page: centre, depth, width, turn. `at` = frames after beat 0. */
const SIDES = [
  { x: -40, y: 330, z: -260, w: 430, ry: 34, rz: -7, at: 0, c: 1 },
  { x: 1090, y: 270, z: -260, w: 430, ry: -34, rz: 6, at: 2, c: 2 },
];
const FRONT = [
  { x: 92, y: 860, z: 60, w: 330, ry: 30, rz: 8, at: 7, c: 2 },
  { x: 985, y: 810, z: 60, w: 330, ry: -32, rz: -7, at: 10, c: 1 },
];
/** Loose sheets that rush past the camera during the entry. */
const LOOSE = [
  { x: -420, y: -260, at: 0 }, { x: 470, y: -120, at: 2 }, { x: -500, y: 180, at: 5 },
  { x: 430, y: 300, at: 8 }, { x: -380, y: -420, at: 12 }, { x: 520, y: -380, at: 15 },
  { x: -470, y: -330, at: 52 }, { x: 500, y: 60, at: 64 },
];

export const Research: SceneComponent = ({ scene, frame, theme }) => {
  const fontsReady = useCaptionFonts();
  const b0 = scene.beats[0] ?? scene.startFrame;
  const b1 = scene.beats[1] ?? b0 + 36;
  if (!fontsReady) return <AbsoluteFill style={{ background: "#0B0716" }} />;
  const t = frame - b0;

  const colours = [
    { band: theme.accent2, bandDark: "var(--accent2-dark)", text: "#FFFFFF" },
    { band: "#2B2140", bandDark: theme.accent, text: theme.accent },
    { band: theme.accent, bandDark: "var(--accent-dark)", text: INK },
  ];

  // Fast flight through the library that brakes and keeps drifting.
  const dolly = 1500 * prog(frame, b0 - 4, 30, EASE.keynote) + t * 5;
  const SWEEP = 12;
  const mark = prog(frame, b1, SWEEP, (v) => v * v * (3 - 2 * v));
  const lit = prog(frame, b1 + 1, 10);
  const flash = frame >= b1 ? Math.exp(-((frame - b1 - 6) ** 2) / 40) : 0;

  const enter = springAt(t + 1, 2, { damping: 17, stiffness: 130, mass: 1 });
  const turn = springAt(t + 1, 2, { damping: 11, stiffness: 95, mass: 1 });
  const press = frame >= b1 ? 1.5 * Math.sin(prog(frame, b1, SWEEP + 4) * Math.PI) : 0;

  const penIn = prog(frame, b1 - 7, 7, EASE.keynote);
  const penOut = prog(frame, b1 + SWEEP, 9, EASE.anticipate);

  const flying = (p: (typeof SIDES)[number], i: number) => {
    const e = springAt(t + 1, p.at, { damping: 18, stiffness: 120, mass: 1 });
    const s = springAt(t + 1, p.at, { damping: 10, stiffness: 80, mass: 1 });
    if (e <= 0) return null;
    const out = Math.sign(p.x - CX);
    const drift = t * 0.35 * out;
    return (
      <div
        key={`${p.x}${p.y}`}
        style={{
          position: "absolute", left: p.x - p.w / 2, top: p.y - (p.w * SH) / 2,
          transform: `translate3d(${out * -260 * (1 - e) + drift}px, ${-120 * (1 - e) + Math.sin(t * 0.06 + i * 2) * 9}px, ${p.z - 3600 * (1 - e) + t * 1.2}px) rotateY(${p.ry + out * 150 * (1 - s) + Math.sin(t * 0.05 + i) * 4}deg) rotateZ(${p.rz + out * 40 * (1 - s)}deg)`,
        }}
      >
        <Sheet w={p.w} {...(colours[p.c] as (typeof colours)[number])} yellow={theme.accent} shade={0.75 - 0.5 * clamp01(e)} />
      </div>
    );
  };

  const W = 830;
  return (
    <AbsoluteFill style={{ background: "#0B0716", overflow: "hidden" }}>
      <Glow x={CX} y={CY - 60} r={900} color="#7A3FE0" opacity={0.6} />
      <Library dolly={dolly} />
      <Glow x={CX} y={CY - 40} r={620} color={mixHex("#FF9FE9", theme.accent, lit)} opacity={0.55 + 0.25 * lit} />
      {/* lamp cone from above */}
      <div style={{ position: "absolute", inset: 0, clipPath: "polygon(38% 0, 62% 0, 118% 62%, -18% 62%)", background: `linear-gradient(${alpha(theme.accent, 0.3)}, ${alpha(theme.accent, 0)} 60%)` }} />
      <div style={{ position: "absolute", inset: 0, perspective: 1200, perspectiveOrigin: `${CX}px ${CY}px` }}>
        {LOOSE.map((l, i) => {
          const p = prog(t, l.at, 17, (v) => v ** 1.7);
          if (p <= 0 || p >= 1) return null;
          return (
            <div key={i} style={{ position: "absolute", left: CX + l.x - 130, top: CY + l.y - 170, opacity: clamp01(p * 5), transform: `translate3d(0,0,${-4200 + 5000 * p}px) rotateY(${i * 50 + p * 190}deg) rotateX(${20 - p * 60}deg) rotateZ(${i * 37}deg)` }}>
              <Sheet w={260} {...(colours[i % 3] as (typeof colours)[number])} yellow={theme.accent} shade={0.35} />
            </div>
          );
        })}
        {SIDES.map(flying)}
        {enter > 0 ? (
          <div
            style={{
              position: "absolute", left: CX - W / 2, top: 62,
              transform: `translate3d(0, ${420 * (1 - enter)}px, ${-4200 * (1 - enter) + t * 1.1 + 26 * press}px) rotateX(${-38 * (1 - turn)}deg) rotateY(${68 * (1 - turn) + 7 - t * 0.17}deg) rotateZ(${-2.5 - 16 * (1 - turn) + press * 0.5}deg)`,
            }}
          >
            <Sheet w={W} label={scene.labels?.[0]} {...(colours[0] as (typeof colours)[number])} mark={mark} yellow={theme.accent} shade={0.6 * (1 - clamp01(enter)) + 0.1 * (1 - lit)} />
            {penIn > 0 && penOut < 1 ? (
              <svg width={W} height={W * SH} viewBox={`0 0 600 ${600 * SH}`} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>
                <g transform={`translate(${28 + 548 * mark - 160 * (1 - penIn) + 190 * clamp01(penOut)} ${lineY(1) + 24 - 330 * (1 - penIn) - 420 * penOut}) rotate(${30 + 30 * (1 - penIn) + 8 * Math.sin(mark * Math.PI) + 25 * penOut}) scale(${1.35 * (1 + 0.5 * (1 - penIn))})`}>
                  <Highlighter yellow={theme.accent} />
                </g>
              </svg>
            ) : null}
          </div>
        ) : null}
        {FRONT.map(flying)}
      </div>
      <Glow x={150 + 780 * mark} y={470} r={420} color={theme.accent} opacity={0.6 * flash} />
      <Dust frame={t} count={46} color="#FFE9A8" rise={1.6} />
      <Vignette strength={0.75} />
    </AbsoluteFill>
  );
};

/** Like mix, but returns #rrggbb so that it can go through alpha(). */
export function mixHex(a: string, b: string, t: number): string {
  const k = clamp01(t);
  return `#${[0, 1, 2].map((i) => Math.round(channel(a, i) + (channel(b, i) - channel(a, i)) * k).toString(16).padStart(2, "0")).join("")}`;
}
