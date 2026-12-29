/**
 * Pure, frame-driven motion maths. No state, no Math.random, no Date.
 * Everything here returns the same value for the same arguments, so any frame
 * can be rendered on its own.
 */
import { Easing } from "remotion";

export type EaseFn = (t: number) => number;

export interface SpringConfig {
  damping: number;
  stiffness: number;
  mass: number;
}

export const clamp01 = (v: number): number => (v > 0 ? (v < 1 ? v : 1) : 0);

/** Every ease maps 0 -> 0 and 1 -> 1 exactly. */
export const EASE = {
  /** Leaves at full speed, lands softly. Default for entries. */
  snap: Easing.bezier(0.16, 1, 0.3, 1) as EaseFn,
  /** Softer version of snap, for bigger or slower moves. */
  keynote: Easing.bezier(0.22, 1, 0.36, 1) as EaseFn,
  /** Dips about 10% below 0 first, then accelerates into 1. Good for exits. */
  anticipate: ((t: number): number => {
    const c = 1.70158;
    return t * t * ((c + 1) * t - c);
  }) as EaseFn,
  /** Passes 1 by about 10%, then settles back. */
  overshoot: ((t: number): number => {
    const c = 1.70158;
    const u = t - 1;
    return t <= 0 ? 0 : 1 + (c + 1) * u * u * u + c * u * u;
  }) as EaseFn,
};

/** Firm and quick, tiny overshoot. */
export const SPRING_TACTILE: SpringConfig = { damping: 16, stiffness: 260, mass: 0.85 };
/** Heavier, for big words and camera punches. */
export const SPRING_HEAVY: SpringConfig = { damping: 20, stiffness: 210, mass: 1 };

/**
 * Progress of a move that begins at `start` and lasts `dur` frames.
 * Exactly 0 up to `start` and exactly 1 from `start + dur`. Time is clamped,
 * not the eased value: with EASE.anticipate or EASE.overshoot the result goes
 * outside 0..1 on purpose. Wrap it in clamp01 for opacity or clip values.
 */
export const prog = (
  frame: number,
  start: number,
  dur: number,
  ease?: EaseFn,
): number => {
  if (dur <= 0) return frame >= start ? 1 : 0;
  const t = (frame - start) / dur;
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  return ease ? ease(t) : t;
};

/**
 * Closed-form damped spring from 0 to 1. Returns 0 up to and including
 * startFrame. Overshoots when damping < 2 * sqrt(stiffness * mass).
 * Accepts fractional frames, so it can be sampled for motion blur.
 */
export const springAt = (
  frame: number,
  startFrame: number,
  { damping, stiffness, mass }: SpringConfig,
  fps = 30,
): number => {
  const t = (frame - startFrame) / fps;
  if (t <= 0) return 0;
  const w0 = Math.sqrt(stiffness / mass);
  const zeta = damping / (2 * Math.sqrt(stiffness * mass));
  if (Math.abs(zeta - 1) < 1e-4) return 1 - Math.exp(-w0 * t) * (1 + w0 * t);
  if (zeta < 1) {
    const wd = w0 * Math.sqrt(1 - zeta * zeta);
    const e = Math.exp(-zeta * w0 * t);
    return 1 - e * (Math.cos(wd * t) + ((zeta * w0) / wd) * Math.sin(wd * t));
  }
  const s = w0 * Math.sqrt(zeta * zeta - 1);
  const r1 = -zeta * w0 + s;
  const r2 = -zeta * w0 - s;
  return 1 + (r2 * Math.exp(r1 * t) - r1 * Math.exp(r2 * t)) / (r1 - r2);
};

/**
 * How far a value moves during this frame, always >= 0. Centred on the frame,
 * so blur driven by it peaks where the motion is fastest.
 */
export const speedAt = (fn: (f: number) => number, frame: number): number =>
  Math.abs(fn(frame + 0.5) - fn(frame - 0.5));

const hash32 = (seed: string, n: number): number => {
  let h = 2166136261 ^ n;
  for (let i = 0; i < seed.length; i++) {
    h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  }
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  h = Math.imul(h ^ (h >>> 13), 3266489909);
  return (h ^ (h >>> 16)) >>> 0;
};

/**
 * Smooth deterministic noise in -1..1. One new random value per unit of `t`,
 * joined smoothly: noise1("shake", frame * 0.5) changes direction about every
 * 2 frames.
 */
export const noise1 = (seed: string, t: number): number => {
  const i = Math.floor(t);
  const f = t - i;
  const a = (hash32(seed, i) / 4294967295) * 2 - 1;
  const b = (hash32(seed, i + 1) / 4294967295) * 2 - 1;
  return a + (b - a) * f * f * (3 - 2 * f);
};
