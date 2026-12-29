/**
 * Splash: a water crown bursts on beats[0]; on beats[1], if given, bubbles with
 * plus and minus signs rise out of the water. Units: percent of the box.
 */
import { clamp01, EASE, noise1, springAt } from "../motion/motion";
import type { GraphicComponent } from "./shared";
import { Drop, EXIT, exitAt, INK, Stage, WATER } from "./Sweat";

/** Water level. */
const FLOOR = 34;
/** Gravity in units per frame squared, the same for crown and drops. */
const G = 1.06;
const LIFT = G * 8;
/** The burst runs at full speed, then slightly slowed so the shape can be read. */
const slow = (t: number): number => (t < 5 ? t : 5 + (t - 5) * 0.62);
const height = (s: number): number => LIFT * s - (G * s * s) / 2;
const open = (s: number): number => 1 - Math.exp(-s / 3.6);

type Pt = { x: number; y: number };
interface Spike { a: number; len: number; bead: number }
const rad = (d: number): number => (d * Math.PI) / 180;
/** Angles run round the crown; 90 is nearest to the viewer. */
const FRONT: Spike[] = [
  { a: 176, len: 17, bead: 4.2 }, { a: 134, len: 10, bead: 3.4 }, { a: 92, len: 15, bead: 4.2 },
  { a: 48, len: 11, bead: 3.5 }, { a: 5, len: 18, bead: 4.4 },
];
const BACK: Spike[] = [
  { a: 222, len: 12, bead: 3.3 }, { a: 268, len: 16, bead: 3.7 }, { a: 316, len: 12, bead: 3.3 },
];

const rim = (deg: number, s: number, out = 0): Pt => {
  const w = 12 + 21 * open(s) + out * 0.5;
  return { x: Math.cos(rad(deg)) * w, y: FLOOR - height(s) + Math.sin(rad(deg)) * w * 0.24 };
};
const tipOf = (q: Spike, s: number): Pt => {
  const grown = q.len * clamp01(s / 6);
  const p = rim(q.a, s, grown);
  return { x: p.x, y: p.y - grown };
};

const spikesPath = (list: Spike[], s: number, from: number, to: number): string => {
  let d = "";
  let v = rim(from, s);
  list.forEach((q, i) => {
    const tip = tipOf(q, s);
    const next = rim(i < list.length - 1 ? (q.a + list[i + 1].a) / 2 : to, s);
    const foot = rim(q.a, s);
    d += `C${v.x + (foot.x - v.x) * 0.75} ${v.y} ${foot.x + (tip.x - foot.x) * 0.4 - 0.8} ${foot.y - 1} ${tip.x - 0.9} ${tip.y}`;
    d += `L${tip.x + 0.9} ${tip.y}`;
    d += `C${foot.x + (tip.x - foot.x) * 0.4 + 0.8} ${foot.y - 1} ${next.x + (foot.x - next.x) * 0.75} ${next.y} ${next.x} ${next.y}`;
    v = next;
  });
  return d;
};

/** Launch angle, speed, start x, radius. */
const DROPS = [
  [-98, 11.8, -7, 5], [-88, 12.8, 1, 4.2], [-80, 11.6, 8, 5.2],
] as const;

interface Bubble { x: number; y: number; r: number; plus: boolean; tone: 0 | 1 | 2; wait: number }
const BUBBLES: Bubble[] = [
  { x: -26, y: -8, r: 18, plus: true, tone: 0, wait: 0 },
  { x: 14, y: -28, r: 19, plus: false, tone: 1, wait: 3 },
  { x: 27, y: 11, r: 15, plus: true, tone: 2, wait: 6 },
];

export const Splash: GraphicComponent = ({ g, frame, theme }) => {
  const beat = g.beats[0] ?? g.startFrame;
  const second = g.beats[1];
  if (frame < g.startFrame || frame >= g.endFrame) return null;
  const t = frame - beat + (frame >= beat ? 1.7 : 1);
  if (t <= 0) {
    // A drop falls in and hits the water on the beat.
    const k = -t;
    return k < 4 ? <Stage size={g.size}><Drop x={0} y={FLOOR - 6 - k * 13} r={5.5} tail={2.3} /></Stage> : null;
  }
  const s = slow(t);
  const e = exitAt(g, frame);
  const h = height(s);
  const crown = s < 15.4 && h > 0;
  const left = rim(180, s);
  const right = rim(0, s);
  const foot = 12 + 12 * open(s);
  const body = 1 - EASE.anticipate(e);

  const poolW = (15 + 25 * springAt(t, 0, { damping: 15, stiffness: 170, mass: 1 })) * body * (1 + 0.015 * Math.sin(frame * 0.35));
  const poolH = poolW * 0.2;

  const frontWall = crown
    ? `M${left.x} ${left.y}${spikesPath(FRONT, s, 180, 0)}` +
      `C${right.x - 2} ${right.y + h * 0.5} ${foot + 1} ${FLOOR - h * 0.22} ${foot + 2} ${FLOOR + 1}` +
      `C${foot * 0.6} ${FLOOR + 7} ${-foot * 0.6} ${FLOOR + 7} ${-foot - 2} ${FLOOR + 1}` +
      `C${-foot - 1} ${FLOOR - h * 0.22} ${left.x + 2} ${left.y + h * 0.5} ${left.x} ${left.y}Z`
    : "";
  const backWall = crown
    ? `M${left.x} ${left.y}${spikesPath(BACK, s, 180, 360)}L${foot} ${FLOOR}L${-foot} ${FLOOR}Z`
    : "";

  // Beads leave the tips one after another and keep the speed they had.
  const beads = [...BACK, ...FRONT].map((q, i) => {
    const free = 7.4 + ((i * 5) % 7) * 0.45;
    if (s <= free) return { ...tipOf(q, s), r: q.bead * clamp01(s / 3), vx: 0, vy: 0, loose: false };
    const p = tipOf(q, free);
    const b = tipOf(q, free - 0.5);
    const vx = (p.x - b.x) * 2;
    const vy0 = (p.y - b.y) * 2 - 1.6;
    const d = s - free;
    return { x: p.x + vx * d, y: p.y + vy0 * d + (G * d * d) / 2, r: q.bead, vx, vy: vy0 + G * d, loose: true };
  });
  const thrown = DROPS.map(([deg, v, x0, r]) => {
    const vx = Math.cos(rad(deg)) * v;
    const vy = Math.sin(rad(deg)) * v;
    return { x: x0 + vx * s, y: FLOOR - 4 + vy * s + (G * s * s) / 2, r, vx, vy: vy + G * s, loose: true };
  });
  const sunk = (y: number): number => 1 - clamp01((y - FLOOR + 5) / 6);
  const flying = [...thrown, ...beads.filter((b) => b.loose)].filter((d) => sunk(d.y) > 0);

  // Rebound jet once the crown has dropped, unless the bubbles take over.
  const jetU = (t - 21) / 15;
  const jet = jetU > 0 && jetU < 1 && (second === undefined || second > beat + 34) ? 25 * Math.sin(Math.PI * Math.pow(jetU, 0.8)) * body : 0;
  const jetPath = `M-13 ${FLOOR + 1}C-5 ${FLOOR} -3.4 ${FLOOR - jet * 0.4} -2.6 ${FLOOR - jet}L2.6 ${FLOOR - jet}C3.4 ${FLOOR - jet * 0.4} 5 ${FLOOR} 13 ${FLOOR + 1}Z`;

  return (
    <Stage size={g.size}>
      {/* Water surface */}
      {poolW > 0.5 ? (
        <>
          <ellipse cx={0} cy={FLOOR + 1.4} rx={poolW + 3.1} ry={poolH + 4.1} fill={INK} />
          <ellipse cx={0} cy={FLOOR + 1.8} rx={poolW} ry={poolH + 0.8} fill={WATER.deep} />
          <ellipse cx={0} cy={FLOOR} rx={poolW} ry={poolH} fill={WATER.mid} />
          {[0, 1].map((i) => {
            const u = ((t + i * 9) % 18) / 18;
            const w = poolW * (0.25 + 0.68 * u);
            return <ellipse key={i} cx={0} cy={FLOOR} rx={w} ry={w * 0.19} fill="none" stroke={WATER.light} strokeWidth={1.7 * (1 - u)} />;
          })}
        </>
      ) : null}
      {crown ? (
        <g transform={`translate(0 ${FLOOR}) scale(${body}) translate(0 ${-FLOOR})`}>
          <path d={backWall} fill={INK} stroke={INK} strokeWidth={6} />
          <path d={frontWall} fill={INK} stroke={INK} strokeWidth={6.4} />
          {beads.map((b, i) => (b.loose ? null : <circle key={i} cx={b.x} cy={b.y} r={b.r + 3} fill={INK} />))}
          <path d={backWall} fill={WATER.deep} />
          {beads.slice(0, BACK.length).map((b, i) => (b.loose ? null : <circle key={i} cx={b.x} cy={b.y} r={b.r} fill={WATER.deep} />))}
          <path d={frontWall} fill={WATER.mid} />
          {/* Shaded foot, then light running up into the spikes */}
          <path
            d={`M${-foot - 1} ${FLOOR - h * 0.1}C${-foot * 0.5} ${FLOOR + 3 - h * 0.1} ${foot * 0.5} ${FLOOR + 3 - h * 0.1} ${foot + 1} ${FLOOR - h * 0.1}L${foot + 1.5} ${FLOOR + 1}C${foot * 0.6} ${FLOOR + 6.4} ${-foot * 0.6} ${FLOOR + 6.4} ${-foot - 1.5} ${FLOOR + 1}Z`}
            fill={WATER.deep}
          />
          {FRONT.map((q, i) => {
            const tip = tipOf(q, s);
            const low = { x: Math.cos(rad(q.a)) * foot * 0.86, y: FLOOR - h * 0.24 };
            const mid = rim(q.a, s);
            const w = i % 2 ? 1 : 1.9;
            const cx = mid.x * 0.94;
            return (
              <path
                key={i}
                d={`M${tip.x} ${tip.y}Q${cx + w} ${mid.y + 1} ${low.x} ${low.y}Q${cx - w} ${mid.y + 1} ${tip.x} ${tip.y}Z`}
                fill={i % 2 ? WATER.light : WATER.white}
              />
            );
          })}
          {beads.slice(BACK.length).map((b, i) =>
            b.loose ? null : (
              <g key={i}>
                <circle cx={b.x} cy={b.y} r={b.r} fill={WATER.mid} />
                <circle cx={b.x - b.r * 0.25} cy={b.y - b.r * 0.28} r={b.r * 0.42} fill={WATER.white} />
              </g>
            ),
          )}
        </g>
      ) : null}
      {jet > 1 ? (
        <>
          <path d={jetPath} fill={INK} stroke={INK} strokeWidth={4.6} />
          <circle cx={0} cy={FLOOR - jet * 1.18 - 2} r={7.2} fill={INK} />
          <path d={jetPath} fill={WATER.mid} />
          <circle cx={0} cy={FLOOR - jet * 1.18 - 2} r={4.8} fill={WATER.mid} />
          <circle cx={-1.4} cy={FLOOR - jet * 1.18 - 3.4} r={1.7} fill={WATER.white} />
        </>
      ) : null}
      {flying.map((d, i) => {
        const v = Math.hypot(d.vx, d.vy);
        return (
          <Drop
            key={i}
            x={d.x} y={d.y}
            r={d.r * Math.min(1, t / 2) * sunk(d.y) * (1 - e)}
            rot={(Math.atan2(d.vy, d.vx) * 180) / Math.PI - 90}
            tail={1.15 + Math.min(1.5, v * 0.13)}
            outline={2.6}
          />
        );
      })}
      {second !== undefined && frame >= second
        ? BUBBLES.map((b, i) => {
            const n = frame - second + 1.7 - b.wait;
            if (n <= 0) return null;
            const move = (f: number): number => springAt(f, 0, { damping: 13, stiffness: 150, mass: 0.9 });
            const k = move(n);
            const speed = (move(n + 0.5) - move(n - 0.5)) * 1.5;
            const size = springAt(n, 0, { damping: 11, stiffness: 260, mass: 0.8 });
            const popAt = g.endFrame - 1 - EXIT + (i % 3);
            const pop = frame - popAt;
            const x = b.x * (0.35 + 0.65 * k) + 1.6 * noise1(`bx${i}`, frame * 0.07);
            const y = FLOOR + (b.y - FLOOR) * k + 1.7 * Math.sin(frame * 0.17 + i * 1.9);
            if (pop >= 2) {
              // Popped: a ring of short strokes flies apart.
              const u = clamp01((pop - 1) / 4);
              return u < 1 ? (
                <g key={i}>
                  {Array.from({ length: 7 }, (_, j) => {
                    const a = (j / 7) * Math.PI * 2 + i;
                    const r0 = b.r * (0.75 + 0.62 * u);
                    const r1 = b.r * (1.12 + 0.35 * u);
                    if (r1 - r0 < 0.4) return null;
                    const p = { x1: x + Math.cos(a) * r0, y1: y + Math.sin(a) * r0, x2: x + Math.cos(a) * r1, y2: y + Math.sin(a) * r1 };
                    return (
                      <g key={j}>
                        <line {...p} stroke={INK} strokeWidth={7} />
                        <line {...p} stroke={[theme.accent, theme.accent2, theme.base][b.tone]} strokeWidth={3.2} />
                      </g>
                    );
                  })}
                </g>
              ) : null;
            }
            const swell = pop >= 0 ? 1.08 + 0.08 * pop : 1;
            const face = [theme.accent, theme.accent2, theme.base][b.tone];
            const shade = ["#D99A00", "#B3139A", "#9CCBE6"][b.tone];
            const sign = b.tone === 1 ? theme.base : INK;
            const arm = 0.48;
            const sy = 1 + speed;
            return (
              <g key={i} transform={`translate(${x} ${y}) scale(${(b.r * size * swell) / Math.sqrt(sy)} ${b.r * size * swell * Math.sqrt(sy)})`}>
                <circle r={1 + 3.1 / b.r} fill={INK} />
                <circle r={1} fill={shade} />
                <circle cx={-0.07} cy={-0.09} r={0.88} fill={face} />
                <g transform={`rotate(${9 * Math.sin(frame * 0.13 + i)}) translate(0 0.03)`} stroke={sign} strokeWidth={0.36} strokeLinecap="round">
                  <line x1={-arm} x2={arm} y1={0} y2={0} />
                  {b.plus ? <line y1={-arm} y2={arm} x1={0} x2={0} /> : null}
                </g>
                <path d="M-0.74 -0.12C-0.72 -0.5 -0.46 -0.76 -0.12 -0.8" fill="none" stroke="#FFFFFF" strokeWidth={b.tone === 2 ? 0 : 0.15} />
              </g>
            );
          })
        : null}
    </Stage>
  );
};
