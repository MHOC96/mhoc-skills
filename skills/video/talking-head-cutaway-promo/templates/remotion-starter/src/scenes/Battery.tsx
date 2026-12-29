import { AbsoluteFill } from "remotion";
import { clamp01, noise1, prog, springAt } from "../motion/motion";
import { alpha, Dust, Glow, mixHex, rand, Vignette } from "./Research";
import type { SceneComponent } from "./shared";

const RED = "#FF2338";
/** Light colour from full to nearly empty. */
const RAMP = ["#FFD60A", "#FFC408", "#FF9A14", "#FF5A1E", RED];
/** The room light starts warmer: dark yellow would look green. */
const ROOM = ["#FFA600", "#FF9400", "#FF7612", "#F2461A", RED];
const ramp = (stops: string[], v: number): string => {
  const i = Math.min(3, Math.floor(v));
  return mixHex(stops[i] as string, stops[i + 1] as string, v - i);
};

/* Cracked mud: a brick lattice with shaken corners gives cells that meet three at a time. */
const CELL_W = 118;
const CELL_H = 150;
const corner = (i: number, j: number): [number, number] => {
  const id = i * 31 + j * 57;
  return [i * CELL_W - 80 + (rand(id, 1) - 0.5) * 96, j * CELL_H - 60 + (rand(id, 2) - 0.5) * 110];
};
const CRACKS = (() => {
  const out: { d: string; w: number; at: number }[] = [];
  const add = (a: [number, number], b: [number, number], id: number) => {
    let d = `M${a[0].toFixed(0)} ${a[1].toFixed(0)}`;
    for (let k = 1; k <= 4; k++) {
      const t = k / 4;
      const j = k < 4 ? 20 : 0;
      d += `L${(a[0] + (b[0] - a[0]) * t + (rand(id + k, 5) - 0.5) * j).toFixed(0)} ${(a[1] + (b[1] - a[1]) * t + (rand(id + k, 6) - 0.5) * j).toFixed(0)}`;
    }
    out.push({ d, w: 3.5 + rand(id, 7) * 6, at: clamp01(1 - (a[1] + b[1]) / 2 / 1500) * 0.55 + rand(id, 8) * 0.25 });
  };
  for (let j = 0; j < 10; j++)
    for (let i = 0; i < 11; i++) {
      add(corner(i, j), corner(i + 1, j), i * 13 + j * 211);
      if ((i + j) % 2 === 0) add(corner(i, j), corner(i, j + 1), i * 17 + j * 307 + 5000);
    }
  return out;
})();

const BARS = 5;
const X = 66;
const W = 908;
const TOP = 78;
const BAR_H = 128;
const GAP = 16;
const BODY_H = 832;
const barY = (i: number) => TOP + 56 + (BARS - 1 - i) * (BAR_H + GAP);

export const Battery: SceneComponent = ({ scene, frame }) => {
  const b0 = scene.beats[0] ?? scene.startFrame;
  const b1 = scene.beats[1] ?? b0 + 48;
  const t = frame - b0;
  // Four of five bars go at equal steps; the last goes exactly on beat 1.
  const step = (b1 - b0) / (BARS - 1);
  const drops = Array.from({ length: BARS - 1 }, (_, i) => Math.round(b0 + step * (i + 1)));
  // Light follows each step quickly instead of fading evenly.
  const drain = drops.reduce((s, d) => s + prog(frame, d - 1, 5), 0);
  const light = ramp(RAMP, drain);
  const room = ramp(ROOM, drain);
  const hit = drops.reduce((s, d, i) => s + (frame >= d ? Math.exp(-(frame - d) / 2.8) * (0.6 + i * 0.25) : 0), 0);
  const dead = prog(frame, b1, 5);
  const pulse = dead > 0 ? 0.5 + 0.5 * Math.cos((frame - b1) * 0.7) : 0;
  const power = (1 - drain * 0.13) * (1 - 0.35 * dead * (1 - pulse));

  const enter = springAt(t + 1, 0, { damping: 15, stiffness: 150, mass: 1 });
  const shake = (seed: string) => noise1(seed, frame * 0.95) * (hit * 15 + dead * 5);

  return (
    <AbsoluteFill style={{ background: "#0A0609", overflow: "hidden" }}>
      <AbsoluteFill style={{ background: `radial-gradient(85% 62% at 48% 30%, ${mixHex("#000000", room, 0.72 * power)}, ${mixHex("#0A0609", room, 0.24 * power)} 60%, #0A0609 100%)` }} />
      {/* dry earth, spreading up from the ground while the charge falls */}
      <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0, transform: `scale(${1.06 + t * 0.0009})`, transformOrigin: "50% 60%" }} fill="none" strokeLinecap="round">
        {CRACKS.map((c, i) => {
          const g = clamp01((0.35 + (drain / 4) * 1.1 - c.at) * 4);
          return g <= 0 ? null : (
            <g key={i} strokeDasharray="1 1" strokeDashoffset={1 - g}>
              <path d={c.d} pathLength={1} stroke={room} strokeWidth={c.w} opacity={0.45} transform="translate(3 5)" />
              <path d={c.d} pathLength={1} stroke="#0B0508" strokeWidth={c.w} opacity={0.85} />
            </g>
          );
        })}
      </svg>
      <Glow x={520} y={520} r={860} color={room} opacity={0.55 * power + 0.3 * Math.min(1, hit)} squash={1.1} />
      <Vignette strength={0.72} />
      <div style={{ position: "absolute", inset: 0, perspective: 1500, perspectiveOrigin: "520px 480px" }}>
        <div
          style={{
            position: "absolute", inset: 0, transformOrigin: "520px 620px",
            transform: `translate3d(${shake("sx")}px, ${shake("sy") + 260 * (1 - enter)}px, ${-900 * (1 - enter) + t * 0.7}px) rotateY(${-26 * (1 - enter) + 7 - t * 0.17}deg) rotateZ(${-1.5 + shake("sr") * 0.07}deg)`,
          }}
        >
          <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0, overflow: "visible" }}>
            <defs>
              <linearGradient id="bat-case" x1="0" x2="1" y1="0" y2="0">
                <stop offset="0" stopColor="#FFFFFF" />
                <stop offset="0.72" stopColor="#F0EEF7" />
                <stop offset="1" stopColor="#9C97B4" />
              </linearGradient>
              <linearGradient id="bat-well" x1="0" x2="0" y1="0" y2="1">
                <stop offset="0" stopColor="#1C1220" />
                <stop offset="1" stopColor={mixHex("#1C1220", light, 0.4)} />
              </linearGradient>
              <linearGradient id="bat-bar" x1="0" x2="0" y1="0" y2="1">
                <stop offset="0" stopColor={mixHex(light, "#FFFFFF", 0.35)} />
                <stop offset="0.3" stopColor={light} />
                <stop offset="1" stopColor={mixHex(light, "#4A0010", 0.28)} />
              </linearGradient>
            </defs>
            {/* cap, side face, casing, well */}
            <rect x={330} y={TOP - 62} width={380} height={110} rx={30} fill="#CFCBDD" stroke="#120B14" strokeWidth={14} />
            <rect x={X + 14} y={TOP + 14} width={W} height={BODY_H} rx={92} fill="#5D5675" stroke="#120B14" strokeWidth={16} />
            <rect x={X} y={TOP} width={W} height={BODY_H} rx={92} fill="url(#bat-case)" stroke="#120B14" strokeWidth={14} />
            <rect x={X + 34} y={TOP + 34} width={W - 68} height={BODY_H - 68} rx={62} fill="url(#bat-well)" />
            {Array.from({ length: BARS }, (_, i) => {
              const out = i > 0 ? (drops[BARS - 1 - i] as number) : Infinity;
              const gone = frame - out;
              const y = barY(i);
              const fill = clamp01(springAt(t + 7, i * 1.5, { damping: 17, stiffness: 260, mass: 0.8 }));
              const bw = W - 112;
              if (gone >= 0) {
                // White flash for two frames, then the bar breaks into falling pieces.
                if (gone < 2) return <rect key={i} x={X + 50} y={y - 5} width={bw + 12} height={BAR_H + 10} rx={34} fill="#FFFFFF" />;
                if (gone > 16) return null;
                return (
                  <g key={i}>
                    {Array.from({ length: 12 }, (_, k) => {
                      const g = gone - 1;
                      const px = X + 56 + (k + 0.5) * (bw / 12);
                      const vx = (rand(k + i * 20, 3) - 0.5) * 16;
                      const size = (30 + rand(k + i * 20, 4) * 42) * (1 - gone / 17);
                      return (
                        <rect
                          key={k} x={-size / 2} y={-size / 2} width={size} height={size} rx={size * 0.2} fill={light}
                          transform={`translate(${px + vx * g} ${y + BAR_H / 2 - (4 + rand(k, 5 + i) * 13) * g + 1.7 * g * g}) rotate(${(rand(k, 6) - 0.5) * 40 * g})`}
                        />
                      );
                    })}
                  </g>
                );
              }
              // The bar that goes next runs down first, so the loss is visible all the time.
              const next = i > 0 ? prog(frame, out - step, step) : 0;
              const h = BAR_H * (1 - 0.62 * next);
              const last = i === 0 ? dead * pulse : 0;
              return (
                <g key={i} transform={`translate(${X + W / 2} ${y + BAR_H}) scale(${fill})`}>
                  <rect x={-bw / 2} y={-h} width={bw} height={h} rx={Math.min(30, h / 2)} fill="url(#bat-bar)" />
                  <rect x={-bw / 2 + 26} y={-h + 12} width={bw - 52} height={9} rx={4.5} fill="#fff" opacity={0.55} />
                  {last > 0 ? <rect x={-bw / 2} y={-h} width={bw} height={h} rx={30} fill="#fff" opacity={0.4 * last} /> : null}
                </g>
              );
            })}
            {/* glass reflections */}
            <path d={`M${X + 34} ${TOP + 470} V${TOP + 96} A62 62 0 0 1 ${X + 96} ${TOP + 34} H${X + 330} Z`} fill="#fff" opacity={0.09} />
            <path d={`M${X + W - 34} ${TOP + 300} V${TOP + 420} L${X + W - 330} ${TOP + 760} V${TOP + 620} Z`} fill="#fff" opacity={0.06} />
          </svg>
        </div>
      </div>
      {/* alarm light from both edges */}
      {dead > 0 ? <AbsoluteFill style={{ background: `linear-gradient(90deg, ${alpha(RED, 0.55 * dead * (0.4 + 0.6 * pulse))}, ${alpha(RED, 0)} 26%, ${alpha(RED, 0)} 74%, ${alpha(RED, 0.55 * dead * (0.4 + 0.6 * pulse))})` }} /> : null}
      <Dust frame={t} count={40} color={mixHex(light, "#FFFFFF", 0.35)} rise={4.5} salt={4} />
    </AbsoluteFill>
  );
};
