import React from "react";
import { AbsoluteFill } from "remotion";
import { clamp01, EASE, prog, springAt } from "../motion/motion";
import { alpha, Dust, Glow, mix, mixHex, rand, Vignette } from "./Research";
import type { SceneComponent } from "./shared";

const INK = "#15101D";
const line = { stroke: INK, strokeWidth: 4, strokeLinejoin: "round" as const, strokeLinecap: "round" as const };
/** Swing that dies out, t frames after a hit. */
const swing = (t: number, at: number, decay: number, speed: number): number =>
  t < at ? 0 : Math.exp(-(t - at) / decay) * Math.sin((t - at) * speed);

type IconProps = { t: number; yellow: string; pink: string };

const Plate: React.FC<IconProps> = ({ t, yellow }) => (
  <g>
    <ellipse cx={-7} cy={8} rx={32} ry={31} fill={INK} opacity={0.25} />
    <circle cx={-9} cy={2} r={31} fill="#fff" {...line} />
    <circle cx={-9} cy={2} r={23.5} fill="#A9AFC2" />
    <path d="M-31 9 A23.5 23.5 0 0 0 12 13 A25 25 0 0 1 -31 9 Z" fill="#8990A8" />
    <path d="M-24 -6 C-22 -17 -10 -13 -5 -15 C4 -18 11 -8 6 0 C4 5 12 10 5 16 C-1 21 -6 15 -13 18 C-23 21 -28 11 -23 5 C-21 1 -25 -2 -24 -6 Z" fill="#fff" />
    <circle cx={-10} cy={1} r={9.5} fill={yellow} />
    <path d="M-1.5 -3 A9.5 9.5 0 0 1 -17 7.5 A12 12 0 0 0 -1.5 -3 Z" fill="var(--accent-dark)" />
    <path d="M-15 -1 A6 6 0 0 1 -11 -5" stroke="#fff" strokeWidth={2.2} strokeLinecap="round" fill="none" />
    <g transform={`translate(34 ${-14 * swing(t, 5, 6, 0.55)}) rotate(${14 * swing(t, 5, 7, 0.55)})`}>
      <path d="M-9 -33 V-15 Q-9 -6 -4 -4 V29 Q-4 34 0 34 Q4 34 4 29 V-4 Q9 -6 9 -15 V-33 H4.5 V-17 H2.2 V-33 H-2.2 V-17 H-4.5 V-33 Z" fill="#fff" {...line} paintOrder="stroke" />
    </g>
  </g>
);

const Dumbbell: React.FC<IconProps> = ({ t, yellow }) => {
  const lift = swing(t, 5, 9, 0.42);
  return (
    <g transform={`translate(0 ${-10 * Math.abs(lift)}) rotate(${-28 + 20 * lift})`}>
      <rect x={-20} y={-6} width={40} height={12} fill="#D5D9E6" {...line} />
      <rect x={-18} y={1} width={36} height={4} fill="#A9AFC2" />
      {[-1, 1].map((s) => (
        <g key={s} transform={`scale(${s} 1)`}>
          <rect x={33} y={-14} width={11} height={28} rx={4} fill="#D5D9E6" {...line} />
          <rect x={14} y={-28} width={20} height={56} rx={6} fill="#fff" {...line} />
          <rect x={16} y={6} width={16} height={20} rx={4} fill={yellow} />
          <rect x={27} y={-25} width={5} height={50} rx={2.5} fill={INK} opacity={0.14} />
        </g>
      ))}
    </g>
  );
};

const Shoe: React.FC<IconProps> = ({ t, yellow, pink }) => {
  const s = t > 5 && t < 25 ? Math.sin(((t - 5) / 10) * Math.PI) : 0;
  return (
    <g>
      <ellipse cx={1} cy={31} rx={36 - 8 * Math.abs(s)} ry={4} fill={INK} opacity={0.18} />
      {[0, 1, 2].map((i) => (
        <rect key={i} x={-52 - i * 3} y={-6 + i * 11} width={13 * Math.abs(s)} height={4} rx={2} fill={pink} />
      ))}
      <g transform={`translate(1 ${3 - Math.abs(s) * 12}) rotate(${-6 - s * 10})`}>
        <path d="M-35 -23 Q-37 -26 -32 -27 Q-28 -27 -26 -23 Q-21 -15 -12 -17 Q-6 -19 -2 -24 Q2 -27 6 -22 Q14 -10 27 -6 Q41 -2 41 13 H-38 Q-39 -4 -35 -23 Z" fill={pink} {...line} />
        <path d="M-35.5 -20 Q-26 -8 -22 13 H-37 Q-38 -4 -35.5 -20 Z M25 -6.5 Q40 -3 41 12 H20 Q18 1 25 -6.5 Z" fill="var(--accent2-dark)" />
        <path d="M-1 -9 L9 -17 M7 -3 L17 -11 M15 3 L24 -5" stroke={INK} strokeWidth={8.5} strokeLinecap="round" />
        <path d="M-1 -9 L9 -17 M7 -3 L17 -11 M15 3 L24 -5" stroke="#fff" strokeWidth={4.5} strokeLinecap="round" />
        <path d="M-41 11 H43 Q45 25 35 25 H-33 Q-42 25 -41 11 Z" fill={yellow} {...line} />
        <path d="M-39 18.5 H42.5 Q41 23 35 23 H-33 Q-38 23 -39 18.5 Z" fill="var(--accent-dark)" />
      </g>
    </g>
  );
};

const STAR = "M0 -10 Q1.6 -1.6 10 0 Q1.6 1.6 0 10 Q-1.6 1.6 -10 0 Q-1.6 -1.6 0 -10 Z";
const Moon: React.FC<IconProps> = ({ t, yellow }) => {
  const star = (at: number) => clamp01(springAt(t, at, { damping: 9, stiffness: 220, mass: 0.7 }) * 0.9) * (1 + 0.15 * Math.sin(t * 0.3 + at));
  return (
    <g>
      <g transform={`rotate(${16 * swing(t, 4, 10, 0.35)})`}>
        <path d="M8 -35 A36 36 0 1 0 34 13 A28 28 0 0 1 8 -35 Z" fill={yellow} {...line} />
        <path d="M-25 -14 A32 32 0 0 0 29 18.5 A35 35 0 0 1 -31 8 A35 35 0 0 1 -25 -14 Z" fill="var(--accent-dark)" />
        <circle cx={-14} cy={4} r={4} fill="#E9AE00" />
        <circle cx={-3} cy={15} r={3} fill="#E9AE00" />
      </g>
      <path d={STAR} fill="#fff" transform={`translate(27 -22) scale(${1.25 * star(7)})`} />
      <path d={STAR} fill="#fff" transform={`translate(11 -3) scale(${0.7 * star(11)})`} />
    </g>
  );
};

const RING_R = 452;
const RC = { x: 520, y: 520 };

/** Darker side of a tile. The default colours have hand-picked shades. */
const shade = (color: string, known: string, dark: string): string =>
  color.toUpperCase() === known ? dark : mixHex(color, "#000000", 0.32);

/** Panel centre, turn, tile colours and light. The first two follow the brand colours. */
const panels = (accent: string, accent2: string) => [
  { x: 170, y: 262, ry: 20, rz: -4, fill: accent, dark: shade(accent, "#FFD60A", "#D98E00"), light: shade(accent, "#FFD60A", "#FFAE00"), Icon: Plate },
  { x: 890, y: 246, ry: -20, rz: 4, fill: accent2, dark: shade(accent2, "#FF2BD6", "#A30C82"), light: accent2, Icon: Dumbbell },
  { x: 166, y: 574, ry: 22, rz: 3, fill: "#FFFFFF", dark: "#A9AFC2", light: "#FF5A1F", Icon: Shoe },
  { x: 894, y: 560, ry: -22, rz: -3, fill: "#4C3BB0", dark: "#271B66", light: "#4F8DFF", Icon: Moon },
];
const SIZE = 252;

export const Habits: SceneComponent = ({ scene, frame, theme }) => {
  const PANELS = panels(theme.accent, theme.accent2);
  const s0 = scene.startFrame;
  const t = frame - s0;
  const b0 = scene.beats[0] ?? s0 + 8;
  const beats = PANELS.map((_, i) => scene.beats[i] ?? b0 + i * 24);
  const since = beats.map((b) => frame - b);
  const night = prog(frame, (beats[3] as number) - 4, 9, EASE.keynote);
  // The background takes the colour of the newest panel.
  let room = "#8E2BFF";
  PANELS.forEach((p, i) => { room = mixHex(room, p.light, prog(frame, beats[i] as number, 7) * (i === 3 ? 0.9 : 0.75)); });
  const hit = since.reduce((s, d) => s + (d >= 3 ? Math.exp(-(d - 3) / 4) : 0), 0);
  const c = 2 * Math.PI * RING_R;

  return (
    <AbsoluteFill style={{ background: mix("#0E0818", "#050A20", night), overflow: "hidden" }}>
      <AbsoluteFill style={{ background: `radial-gradient(80% 55% at 48% 28%, ${alpha(room, 0.62)}, ${alpha(room, 0.2)} 58%, ${alpha(room, 0)} 100%)` }} />
      {/* stage rays, turning slowly; they fade out at night */}
      <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0 }}>
        <g transform={`translate(${RC.x} ${RC.y}) rotate(${t * 0.22})`} opacity={0.13 * (1 - night)}>
          {Array.from({ length: 14 }, (_, i) => (
            <path key={i} d="M0 0 L-150 -1500 H150 Z" fill={room} transform={`rotate(${(i * 360) / 14})`} />
          ))}
        </g>
        {/* night sky */}
        {night > 0
          ? Array.from({ length: 70 }, (_, i) => {
              const y = rand(i, 12) * 980;
              const on = clamp01((night * 1.6 - rand(i, 13) * 0.6));
              const big = rand(i, 14) > 0.86;
              const tw = 0.65 + 0.35 * Math.sin(frame * 0.22 + i * 1.7);
              const x = rand(i, 11) * 1080;
              return big ? (
                <path key={i} d={STAR} fill="#fff" opacity={on * tw} transform={`translate(${x} ${y - 30 * (1 - night)}) scale(${(1.1 + rand(i, 15) * 1.2) * on})`} />
              ) : (
                <circle key={i} cx={x} cy={y - 30 * (1 - night)} r={1.6 + rand(i, 15) * 2.6} fill="#DCE6FF" opacity={on * tw} />
              );
            })
          : null}
        {(() => {
          const p = prog(frame, (beats[3] as number) + 2, 9, EASE.snap);
          return p > 0 && p < 1 ? (
            <path d={`M${700 - 520 * p} ${40 + 150 * p} l${190 * (1 - p) + 20} ${-55 * (1 - p) - 6}`} stroke="#fff" strokeWidth={6 * (1 - p * 0.6)} strokeLinecap="round" opacity={1 - p * 0.7} />
          ) : null;
        })()}
      </svg>
      {/* light behind his head keeps dark hair readable */}
      <Glow x={RC.x} y={RC.y - 30} r={600 + 50 * hit} color={mixHex(room, "#FFFFFF", 0.08)} opacity={0.72 + 0.2 * Math.min(1, hit)} />
      {/* ring around him: one quarter per habit */}
      <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0 }}>
        <g transform={`translate(${RC.x} ${RC.y}) scale(${prog(t, 0, 12, EASE.overshoot) * (1 + 0.025 * hit)}) rotate(-88)`} fill="none" strokeLinecap="round">
          <circle r={RING_R} stroke="#07040E" strokeWidth={34} opacity={0.55} />
          <circle r={RING_R} stroke="#fff" strokeWidth={5} opacity={0.2} />
          {PANELS.map((p, i) => {
            const k = prog(frame, (beats[i] as number) + 1, 13, EASE.keynote);
            return k > 0 ? (
              <g key={i} transform={`rotate(${i * 90})`}>
                <circle r={RING_R} stroke={p.light} strokeWidth={50} opacity={0.22} strokeDasharray={`${(c / 4 - 58) * k} ${c}`} />
                <circle r={RING_R} stroke={p.light} strokeWidth={22} strokeDasharray={`${(c / 4 - 58) * k} ${c}`} />
              </g>
            ) : null;
          })}
        </g>
        {/* shock ring where a panel lands */}
        {PANELS.map((p, i) => {
          const k = prog(since[i] as number, 3, 13, EASE.snap);
          return k > 0 && k < 1 ? (
            <circle key={i} cx={p.x} cy={p.y} r={110 + 270 * k} fill="none" stroke={mixHex(p.light, "#FFFFFF", 0.4)} strokeWidth={26 * (1 - k)} opacity={1 - k} />
          ) : null;
        })}
      </svg>
      {PANELS.map((p, i) => {
        const d = since[i] as number;
        return <Glow key={i} x={p.x} y={p.y} r={330} color={p.light} opacity={d < 0 ? 0 : 0.5 * prog(d, 0, 6) + 0.45 * Math.exp(-Math.max(0, d - 3) / 5)} />;
      })}
      <Vignette strength={0.7} />
      <div style={{ position: "absolute", inset: 0, perspective: 1100, perspectiveOrigin: `${RC.x}px ${RC.y}px` }}>
        {PANELS.map((p, i) => {
          const d = since[i] as number;
          if (d < 0) return null;
          // Little overshoot in depth: more would throw the panel out of the frame.
          const e = Math.min(1.035, springAt(d + 2, 0, { damping: 20, stiffness: 270, mass: 0.9 }));
          const r = springAt(d + 1, 0, { damping: 9, stiffness: 120, mass: 0.9 });
          const side = Math.sign(p.x - RC.x);
          const bob = Math.sin(d * 0.08 + i) * 7 * clamp01(d / 15);
          // A panel that has little time left gets its tick sooner.
          const tickAt = Math.min(10, Math.max(3, scene.endFrame - (beats[i] as number) - 12));
          const badge = springAt(d - tickAt, 0, { damping: 9, stiffness: 300, mass: 0.7 });
          const tick = prog(d, tickAt + 1, 5, EASE.snap);
          const shine = prog(d, 7, 14);
          const S = SIZE / 2;
          return (
            <div
              key={i}
              style={{
                position: "absolute", left: p.x - S, top: p.y - S, width: SIZE, height: SIZE,
                transform: `translate3d(${-side * 330 * (1 - e)}px, ${90 * (1 - e) + bob}px, ${-1700 * (1 - e)}px) rotateY(${p.ry + Math.sin(d * 0.06 + i) * 4 - side * 130 * (1 - r)}deg) rotateZ(${p.rz + side * 22 * (1 - r)}deg)`,
              }}
            >
              <svg width={SIZE} height={SIZE} viewBox="-50 -50 100 100" style={{ overflow: "visible", display: "block" }}>
                <defs>
                  <clipPath id={`hab-${i}`}><rect x={-50} y={-50} width={100} height={100} rx={22} /></clipPath>
                </defs>
                {/* thickness towards the centre of the frame */}
                {[4, 3, 2, 1].map((k) => (
                  <rect key={k} x={-50 - side * k * 1.6} y={-50 + k * 1.7} width={100} height={100} rx={22} fill={p.dark} stroke={INK} strokeWidth={k === 4 ? 6 : 0} paintOrder="stroke" />
                ))}
                <rect x={-50} y={-50} width={100} height={100} rx={22} fill={p.fill} stroke={INK} strokeWidth={5} paintOrder="stroke" />
                <g clipPath={`url(#hab-${i})`}>
                  <path d="M-50 -50 H34 L-50 34 Z" fill="#fff" opacity={i === 2 ? 0 : 0.14} />
                  <path d="M-50 40 H50 V50 H-50 Z" fill={p.dark} opacity={0.55} />
                </g>
                <rect x={-47.5} y={-47.5} width={95} height={95} rx={19.5} fill="none" stroke="#fff" strokeWidth={1.6} opacity={0.55} />
                <g transform="translate(0 -3) scale(0.97)">
                  <p.Icon t={d} yellow={theme.accent} pink={theme.accent2} />
                </g>
                <g clipPath={`url(#hab-${i})`}>
                  {shine > 0 && shine < 1 ? <path d="M-14 -70 H6 L-24 70 H-44 Z" fill="#fff" opacity={0.6} transform={`translate(${-60 + 150 * shine} 0)`} /> : null}
                </g>
                {badge > 0 ? (
                  <g transform={`translate(${side * 37} 38) scale(${badge}) rotate(${-40 * (1 - badge)})`}>
                    <circle r={16.5} fill={INK} stroke="#fff" strokeWidth={4} />
                    <path d="M-7.8 0.5 L-2.3 6 L8.2 -5.5" pathLength={1} strokeDasharray="1 1" strokeDashoffset={1 - tick} opacity={tick > 0 ? 1 : 0} fill="none" stroke={theme.accent} strokeWidth={5.6} strokeLinecap="round" strokeLinejoin="round" />
                  </g>
                ) : null}
              </svg>
            </div>
          );
        })}
      </div>
      <Dust frame={t} count={34} color={mixHex(room, "#FFFFFF", 0.6)} rise={1.8} opacity={0.8} salt={9} />
    </AbsoluteFill>
  );
};
