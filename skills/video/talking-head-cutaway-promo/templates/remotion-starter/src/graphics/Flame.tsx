/**
 * Flame: lights on beats[0] and is snuffed out on exit. With beats[1] it starts
 * small and blazes up on that beat. Units: percent of the box.
 */
import { clamp01, EASE, noise1, prog, springAt } from "../motion/motion";
import type { GraphicComponent } from "./shared";
import { dropPath, INK, Stage } from "./Sweat";

type Pt = readonly [number, number];
const BASE = 43;
const TOP = -36;

/** Start point, then cubic segments: control, control, end. Tips and valleys are sharp on purpose. */
const OUTER: Pt[] = [
  [0, 44],
  [-20, 44], [-34, 33], [-34, 14],
  [-34, 2], [-27, -5], [-29, -21],
  [-22, -16], [-17, -9], [-15.5, -1],
  [-9, -9], [-10, -25], [4, -39],
  [3, -26], [15, -18], [17.5, -3],
  [21, -7], [22, -12], [21, -19],
  [30, -10], [34, 1], [34, 14],
  [34, 33], [20, 44], [0, 44],
];
const MIDDLE: Pt[] = [
  [0, 41],
  [-14, 41], [-23.5, 33], [-23.5, 20],
  [-23.5, 11], [-18, 7], [-18.5, -3],
  [-13, 1], [-10.5, 5], [-9, 11],
  [-3, 5], [-5, -8], [4, -19],
  [4, -8], [11, -2], [12, 9],
  [15, 6], [16, 4], [16, 0],
  [21.5, 6], [23.5, 12], [23.5, 20],
  [23.5, 33], [14, 41], [0, 41],
];
const CORE: Pt[] = [
  [0, 38.5],
  [-9, 38.5], [-14, 33], [-14, 26],
  [-14, 17], [-4, 14], [-1, 1],
  [5, 10], [14, 16], [14, 26],
  [14, 33], [9, 38.5], [0, 38.5],
];

/** Moves a point with the flame. The sway starts at the base and travels up to the tips. */
const warp = ([x, y]: Pt, f: number, amp: number, seed: string): Pt => {
  const h = Math.max(0, (BASE - y) / (BASE - TOP));
  const bend = Math.pow(h, 1.35);
  const side = x < -11 ? "l" : x > 13 ? "r" : "c";
  const tip = Math.pow(h, 2.2);
  const dx = bend * (7.5 * noise1(seed, f * 0.17 - h * 1.25) + 3.4 * Math.sin(f * 0.62 - h * 3.6));
  const dy = tip * 9 * noise1(seed + side, f * 0.24 - h * 0.7) + bend * 1.6 * Math.sin(f * 0.9 + x * 0.12);
  return [x + dx * amp, y + dy * amp];
};

const toPath = (pts: Pt[], f: number, amp: number, seed: string): string => {
  const p = pts.map((q) => warp(q, f, amp, seed).map((v) => v.toFixed(2)).join(" "));
  let d = `M${p[0]}`;
  for (let i = 1; i < p.length; i += 3) d += `C${p[i]} ${p[i + 1]} ${p[i + 2]}`;
  return `${d}Z`;
};

const LICK_EVERY = 11;
const SMALL = 0.5;
const PUFFS = [[-13, -16, 12], [12, -21, 14], [-2, -36, 12]] as const;

export const Flame: GraphicComponent = ({ g, frame, theme }) => {
  const beat = g.beats[0] ?? g.startFrame;
  if (frame < g.startFrame || frame >= g.endFrame) return null;
  const blaze = g.beats[1] ?? beat;
  const t = frame - beat + (frame >= beat ? 1.7 : 1);
  /** Frames since the full flame. */
  const b = frame - blaze + (frame >= blaze ? 1.7 : 1);
  if (t <= 0) {
    const k = clamp01((t + 4) / 4);
    return k > 0 ? (
      <Stage size={g.size}>
        <circle cx={0} cy={BASE - 5} r={3 + 2.5 * k} fill={INK} />
        <circle cx={0} cy={BASE - 5} r={1 + 2.5 * k} fill={theme.base} />
      </Stage>
    ) : null;
  }
  // Out: the flame is pressed down in five frames, smoke covers the last ones.
  const last = g.endFrame - 1;
  const out = prog(frame, last - 6, 5);
  const press = EASE.anticipate(out);
  const smoke = prog(frame, last - 4, 4.6);

  const tall = { damping: 12, stiffness: 270, mass: 0.85 };
  const broad = { damping: 14, stiffness: 250, mass: 0.9 };
  const staged = blaze > beat;
  // The small flame ducks for three frames before it blazes up.
  const duck = staged ? Math.sin((Math.PI / 2) * clamp01((b + 2.5) / 3)) * (1 - prog(b, 0.5, 2)) : 0;
  const low = staged ? SMALL : 0;
  const up = low * springAt(t, 0, tall) * (1 - 0.32 * duck) + (1 - low) * springAt(b, 0, tall);
  const wide = low * springAt(t, 0.4, broad) * (1 + 0.16 * duck) + (1 - low) * springAt(b, 0.4, broad);
  const breathe = 0.045 * noise1("breathe", frame * 0.21);
  const sy = Math.max(0, up * (1 + breathe) * (1 - press));
  const sx = Math.max(0, wide * (1 - breathe * 0.7) * (1 - 0.72 * out * out) * (1 + 0.22 * Math.sin(Math.PI * clamp01(out * 1.6))));
  const amp = (0.9 + 0.55 * (1 - prog(b, 3, 12))) * (b > 0 ? 1 : 0.5);
  const f = frame;

  const outer = toPath(OUTER, f, amp, "fl");
  const alive = sy > 0.04;
  const licks = [0, 1].map((n) => {
    const at = b - 4 - (n * LICK_EVERY) / 2;
    const cycle = Math.floor(at / LICK_EVERY);
    const u = (at - cycle * LICK_EVERY) / LICK_EVERY;
    if (at < 0) return null;
    const side = noise1("lick", cycle * 2 + n);
    return {
      x: (n ? 24 : -25) + 4 * side + 3 * Math.sin(u * 5 + cycle),
      y: (n ? -20 : -24) - 26 * u,
      r: 5.6 * Math.sin(Math.PI * Math.min(1, 0.22 + u * 0.78)) * (1 - out),
    };
  });

  const puffs = PUFFS.map(([x, y, r], i) => {
    const u = clamp01(smoke * 1.15 - i * 0.05);
    return { x: x * (0.7 + 0.5 * u), y: BASE - 9 + y * u, r: smoke > 0 ? r * Math.sin(Math.PI * Math.min(1, 0.3 + u * 0.62)) : 0 };
  }).filter((p) => p.r > 0.3);

  return (
    <Stage size={g.size}>
      {/* Ignition flash and sparks */}
      {b > 0 && b < 13
        ? Array.from({ length: 6 }, (_, i) => {
            const a = -Math.PI * (0.22 + (0.56 * i) / 5);
            const v = 9.6 + 1.6 * noise1("spark", i * 1.7);
            const x = Math.cos(a) * v * b * 0.8;
            const y = BASE - 8 + Math.sin(a) * v * b + 0.4 * b * b;
            const r = 3.8 * (1 - prog(b, 6, 7));
            return r > 0.3 ? (
              <g key={i}>
                <circle cx={x} cy={y} r={r + 2.2 * Math.min(1, r / 2)} fill={INK} />
                <circle cx={x} cy={y} r={r} fill={i % 2 ? theme.accent : theme.base} />
              </g>
            ) : null;
          })
        : null}
      {licks.map((l, i) =>
        l && l.r > 0.4 ? (
          <g key={i} transform={`translate(${l.x} ${l.y}) scale(${l.r})`}>
            <path d={dropPath(2, 0.3)} fill={INK} stroke={INK} strokeWidth={5.4 / l.r} />
            <path d={dropPath(2, 0.3)} fill={theme.accent2} />
          </g>
        ) : null,
      )}
      {alive ? (
        <g transform={`translate(0 ${BASE}) scale(${sx} ${sy}) translate(0 ${-BASE})`}>
          <path d={outer} fill={INK} stroke={INK} strokeWidth={6.4 / Math.sqrt(Math.max(0.3, sx * sy))} />
          <path d={outer} fill={theme.accent2} />
          <path d={toPath(MIDDLE, f - 1.5, amp, "fl")} fill={theme.accent} />
          <path d={toPath(CORE, f - 3, amp, "fl")} fill={theme.base} />
        </g>
      ) : null}
      {/* One cloud of smoke: outline first, so the puffs melt together */}
      {puffs.map((p, i) => <circle key={`o${i}`} cx={p.x} cy={p.y} r={p.r + 3 * clamp01(p.r / 3)} fill={INK} />)}
      {puffs.map((p, i) => <circle key={`s${i}`} cx={p.x} cy={p.y} r={p.r} fill="#B9BACB" />)}
      {puffs.map((p, i) => <circle key={`w${i}`} cx={p.x - p.r * 0.14} cy={p.y - p.r * 0.2} r={p.r * 0.8} fill={theme.base} />)}
    </Stage>
  );
};
