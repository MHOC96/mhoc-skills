import { clamp01, noise1, prog, springAt } from "../motion/motion";
import { beatAt, exitScale, Stage, TONE, wobble } from "./Paper";
import type { GraphicComponent } from "./shared";

const BARS = 4;
const BAR_H = 62;
const GAP = 11;
const RED = "#FF2D3F";
const RED_DARK = "#B80F2A";
const BOTTOM = 172;
const barTop = (i: number) => BOTTOM - 22 - BAR_H - i * (BAR_H + GAP);

export const Battery: GraphicComponent = ({ g, frame, theme }) => {
  const b0 = beatAt(g, 0, g.startFrame);
  const b1 = beatAt(g, 1, b0 + 18);
  if (frame < b0) return null;
  // Three bars drain one after another between b1 and b2; only the red one is left at b2.
  const empty = beatAt(g, 2, b1 + 24);
  const step = (empty - b1) / 3;
  const drops = [b1 + step, b1 + step * 2, empty].map(Math.round);
  const level = BARS - drops.filter((d) => frame >= d).length;

  const pop = springAt(frame + 1, b0, { damping: 15, stiffness: 260, mass: 0.8 });
  const entry = 0.13 * wobble(frame, b0 + 3, 3.2, 0.9);
  const jolt = drops.reduce((s, d, i) => s + (0.05 + i * 0.02) * wobble(frame, d, 2.6, 1.1), 0);
  const squash = entry + jolt;

  // Low: the last bar pulses, the body sags a little, and it shivers before leaving.
  const low = prog(frame, empty, 6);
  const pulse = frame >= empty ? 0.5 + 0.5 * Math.cos((frame - empty) * 0.52) : 0;
  const shakeFrom = Math.max(empty + 4, g.endFrame - 20);
  const shake = prog(frame, shakeFrom, 4) * (1 - prog(frame, g.endFrame - 7, 3));
  const sx = noise1("battery-x", frame * 0.9) * 11 * shake;
  const sr = noise1("battery-r", frame * 0.8) * 4.5 * shake;
  const tilt = 7 - 11 * low + 16 * (1 - pop);

  const tone = level === 4 || level === 3 ? theme.accent : level === 2 ? "#FF9A1F" : RED;
  const toneDark = level === 4 || level === 3 ? TONE.yellowDark : level === 2 ? "#D45F00" : RED_DARK;

  return (
    <Stage size={g.size} exit={exitScale(frame, g.endFrame)}>
      <g transform={`translate(${sx} ${8 * low}) rotate(${tilt + sr}) scale(1.08 1.04)`}>
        <g transform={`translate(0 190) scale(${pop * (1 + squash * 0.7)} ${pop * (1 - squash)}) translate(0 -190)`}>
          {/* red alarm glow, drawn flat */}
          {low > 0 ? <rect x={-138} y={-182} width={276} height={396} rx={72} fill={RED} opacity={low * (0.35 + 0.5 * pulse)} /> : null}
          {/* cap */}
          <rect x={-46} y={-190} width={92} height={60} rx={16} fill={TONE.mist} stroke={TONE.ink} strokeWidth={20} paintOrder="stroke" />
          {/* casing */}
          <rect x={-108} y={-152} width={216} height={BOTTOM + 152 + 12} rx={42} fill={TONE.white} stroke={TONE.ink} strokeWidth={20} paintOrder="stroke" />
          <path d={`M60 -152 H66 A42 42 0 0 1 108 -110 V${BOTTOM - 30} A42 42 0 0 1 66 ${BOTTOM + 12} H-66 A42 42 0 0 1 -100 ${BOTTOM - 6} H40 A42 42 0 0 0 82 ${BOTTOM - 48} V-110 A42 42 0 0 0 60 -152 Z`} fill={TONE.mist} />
          <rect x={-88} y={-132} width={176} height={BOTTOM + 132 - 8} rx={26} fill={TONE.ink} />
          {Array.from({ length: BARS }, (_, i) => {
            const top = barTop(i);
            const out = i > 0 ? (drops[BARS - 1 - i] as number) : Infinity;
            const fill = Math.min(1.04, springAt(frame, b0 + i, { damping: 14, stiffness: 420, mass: 0.7 }));
            const gone = frame - out;
            if (gone >= 6 || fill <= 0) return null;
            const w = 152;
            // Going out: white flash, then the bar collapses down into the next one.
            const drained = clamp01((frame - (out - step)) / step);
            const k = gone < 0 ? 1 - 0.6 * (i > 0 ? drained : 0) : 0.4 * (1 - clamp01((gone - 1) / 4) ** 2);
            const flash = gone >= 0 && gone < 2;
            const swell = i === 0 && frame >= empty ? 1 + 0.06 * pulse : 1;
            const h = BAR_H * k;
            return (
              <g key={i} transform={`translate(0 ${top + BAR_H}) scale(${fill * swell * (flash ? 1.08 : 1)} ${fill * swell})`}>
                <rect x={-w / 2} y={-h} width={w} height={h} rx={Math.min(13, h / 2)} fill={flash ? TONE.white : tone} />
                {flash || h < 24 ? null : (
                  <path d={`M${-w / 2} -16 H${w / 2} V-13 A13 13 0 0 1 ${w / 2 - 13} 0 H${-w / 2 + 13} A13 13 0 0 1 ${-w / 2} -13 Z`} fill={toneDark} />
                )}
                {i === 0 && frame >= empty ? <rect x={-w / 2} y={-h} width={w} height={h} rx={13} fill="#fff" opacity={0.45 * pulse} /> : null}
              </g>
            );
          })}
        </g>
      </g>
    </Stage>
  );
};
