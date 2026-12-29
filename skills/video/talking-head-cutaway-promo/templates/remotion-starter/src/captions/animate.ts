/**
 * Motion for every caption style. All functions take a fractional frame so the
 * renderer can sample them between frames for motion blur.
 *
 * Entries are frame-by-frame tracks relative to the word's own start: the value
 * at [0, v] is exactly what is on screen on the frame the word is spoken.
 */
import type { PlanPhrase } from "../types";
import { clamp01, noise1, prog, EASE } from "../motion/motion";
import { HOLD_PUSH, type PhraseLayout, type PlacedWord } from "./layout";
import { REST, type Pose } from "./matrix";

export type Track = readonly (readonly [number, number])[];

/** Linear between keys, held outside them. */
export const track = (t: number, keys: Track): number => {
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) {
    if (t <= keys[i][0]) {
      const [t0, v0] = keys[i - 1];
      const [t1, v1] = keys[i];
      return v0 + ((v1 - v0) * (t - t0)) / (t1 - t0);
    }
  }
  return keys[keys.length - 1][1];
};

export interface PhraseTiming {
  start: number;
  /** First frame with nothing on screen. */
  end: number;
  /** Number of frames that show the exit. 0 = none: the phrase holds to the last frame of the video. */
  exit: number;
  /** Per word: frame of the hit. */
  hit: number[];
  /** Per word: first visible frame (a slam flies in for up to 2 frames before its hit). */
  show: number[];
}

/** Lead-in frames of a slam, used only when the phrase is already on screen or starts early. */
export const SLAM_LEAD = 2;

const EXIT_FRAMES: Record<PlanPhrase["style"], number> = {
  pop: 3,
  slam: 4,
  cascade: 5,
  stack: 4,
  sweep: 5,
  behind: 5,
};

export const timePhrase = (phrase: PlanPhrase, layout: PhraseLayout, videoFrames: number): PhraseTiming => {
  const start = phrase.startFrame;
  const end = Math.min(phrase.endFrame, videoFrames);
  const hit = phrase.words.map((w) =>
    Math.round(Math.max(start, Math.min(w.startFrame, Math.max(start, end - 2)))),
  );
  const show = hit.map((h, i) =>
    phrase.style === "slam" && layout.words[i].isKey ? Math.max(start, h - SLAM_LEAD) : h,
  );
  const last = Math.max(...hit);
  if (phrase.endFrame >= videoFrames) return { start, end, exit: 0, hit, show };
  // The exit gives way to the last word: it stays clear for 10 frames if at all possible.
  const room = end - last - 10;
  const byLength = Math.round((end - start) * 0.25);
  const exit = Math.max(1, Math.min(EXIT_FRAMES[phrase.style], byLength, room));
  return { start, end, exit, hit, show };
};

/** 0 before the exit, 1 on the first empty frame. */
export const exitAt = (tm: PhraseTiming, frame: number): number =>
  tm.exit === 0 ? 0 : clamp01((frame - (tm.end - tm.exit - 1)) / (tm.exit + 1));

/** Exit progress of one item out of n, so items leave one after another. */
const staggered = (q: number, i: number, n: number, spread: number): number =>
  clamp01((q - (n > 1 ? (i / (n - 1)) * spread : 0)) / (1 - spread));

const side = (n: number): number => (n % 2 === 0 ? -1 : 1);

/* ------------------------------------------------------------------ phrase */

/** Whole block: resting tilt, slow push during the hold. */
export const phrasePose = (
  phrase: PlanPhrase,
  layout: PhraseLayout,
  tm: PhraseTiming,
  frame: number,
): Pose => {
  const life = Math.max(30, tm.end - tm.start);
  const push = 1 + HOLD_PUSH * clamp01((frame - tm.start) / life);
  const drift = noise1(`${phrase.id}-tilt`, frame / 24) * 0.22;
  return { ...REST, sx: push, sy: push, rot: layout.tilt + drift };
};

/* ------------------------------------------------------------------- words */

/**
 * Words already on screen make room just before the next one lands. The next
 * word itself does not ride along: it lands on its own place.
 */
export const glideAt = (w: PlacedWord, tm: PhraseTiming, frame: number): { x: number; y: number } => {
  let x = 0;
  let y = 0;
  for (const g of w.glides) {
    const left = track(frame - tm.hit[g.by], [[-4, 1], [-3, 0.9], [-2, 0.6], [-1, 0.24], [0, 0.05], [1, 0]]);
    x += g.dx * left;
    y += g.dy * left;
  }
  return { x, y };
};

const popIn = (t: number, w: PlacedWord): Pose => {
  const big = w.isKey ? 1 : 0;
  return {
    ...REST,
    sx: track(t, [[-1, 0.45], [0, 0.88], [1, big ? 1.09 : 1.07], [2, 1.02], [3, 0.99], [4, 1]]),
    sy: track(t, [[-1, 0.3], [0, 0.82], [1, big ? 1.15 : 1.12], [2, 1.03], [3, 0.985], [4, 1]]),
    y: w.size * track(t, [[-1, 0.42], [0, 0.11], [1, -0.05], [2, -0.015], [3, 0.005], [4, 0]]),
    rot: side(w.index) * track(t, [[-1, 6], [0, 2.6], [1, -1.2], [2, -0.3], [3, 0]]),
  };
};

const slamIn = (t: number, w: PlacedWord): Pose => {
  // Falls from the camera, hits at t = 0, flattens, rebounds, locks.
  const s = track(t, [[-3, 2.7], [-2, 2.05], [-1, 1.48], [0, 1]]);
  return {
    ...REST,
    sx: s * track(t, [[-0.4, 1], [0, 1.045], [1, 1.07], [2, 0.985], [3, 1.012], [4, 1]]),
    sy: s * track(t, [[-0.4, 1], [0, 0.93], [1, 0.86], [2, 1.07], [3, 0.985], [4, 1.004], [5, 1]]),
    y: w.size * track(t, [[-3, -0.5], [-1, -0.16], [0, 0.03], [1, 0.05], [2, -0.03], [3, 0.008], [4, 0]]),
    rot: track(t, [[-3, 9], [-1, 4], [0, 0], [1, -0.8], [2, 0.5], [3, 0]]),
    opacity: track(t, [[-2.6, 0], [-2, 0.55], [-1, 0.9], [0, 1]]),
  };
};

const stackIn = (t: number, w: PlacedWord): Pose => {
  const dir = side(w.line);
  return {
    ...REST,
    x: dir * w.size * track(t, [[-2, 5], [-1, 2.6], [0, 0.5], [1, -0.08], [2, -0.03], [3, 0.01], [4, 0]]),
    skew: dir * track(t, [[-1, 24], [0, 14], [1, -7], [2, -2.5], [3, 1], [4, 0]]),
    sx: track(t, [[-1, 1.3], [0, 1.08], [1, 0.965], [2, 1.01], [3, 1]]),
    sy: track(t, [[-1, 0.85], [0, 0.95], [1, 1.04], [2, 0.995], [3, 1]]),
  };
};

const sweepTextIn = (t: number, w: PlacedWord): Pose => ({
  ...REST,
  x: w.size * track(t, [[-1, -1.5], [0, -0.42], [1, -0.05], [2, 0.03], [3, 0.01], [4, 0]]),
  skew: track(t, [[-1, 16], [0, 10], [1, -4], [2, -1.5], [3, 0]]),
});

/** Kick the settled words get when a neighbour lands. */
const recoil = (w: PlacedWord, layout: PhraseLayout, tm: PhraseTiming, frame: number, power: number): Pose => {
  let x = 0;
  let y = 0;
  let rot = 0;
  for (const other of layout.words) {
    if (other.index === w.index || !other.isKey) continue;
    const t = frame - tm.hit[other.index];
    if (t <= -0.5 || t > 6 || tm.hit[w.index] >= tm.hit[other.index]) continue;
    const k = track(t, [[-0.5, 0], [0, 0.7], [1, 1], [2, -0.35], [3, 0.12], [5, 0]]) * power;
    if (other.line === w.line) x += Math.sign(w.x - other.x) * k * 16;
    else y += Math.sign(w.line - other.line) * k * 15;
    rot += side(w.index) * k * 1.4;
  }
  return { ...REST, x, y, rot };
};

const wordOut = (phrase: PlanPhrase, w: PlacedWord, layout: PhraseLayout, q: number): Pose => {
  if (q <= 0) return REST;
  const n = layout.words.length;
  switch (phrase.style) {
    case "pop": {
      const p = staggered(q, w.index, n, 0.2);
      return {
        ...REST,
        sx: track(p, [[0, 1], [0.25, 1.05], [1, 0.45]]),
        sy: track(p, [[0, 1], [0.25, 1.08], [1, 0.3]]),
        y: w.size * track(p, [[0, 0], [0.25, -0.06], [1, 0.34]]),
        opacity: track(p, [[0.35, 1], [1, 0]]),
      };
    }
    case "slam":
      // Stretches up for a frame, then is crushed flat.
      return {
        ...REST,
        sx: track(q, [[0, 1], [0.2, 0.97], [0.6, 1.02], [1, 1.04]]),
        sy: track(q, [[0, 1], [0.2, 1.1], [0.4, 0.82], [0.6, 0.36], [0.8, 0.07], [1, 0]]),
        opacity: track(q, [[0.8, 1], [1, 0]]),
      };
    case "stack": {
      const p = staggered(q, w.line, layout.lines, 0.25);
      const dir = -side(w.line);
      return {
        ...REST,
        x: dir * w.size * track(p, [[0, 0], [0.25, -0.12], [0.5, 0.55], [0.75, 2.4], [1, 5]]),
        skew: dir * track(p, [[0, 0], [0.25, -5], [0.6, 16], [1, 24]]),
        opacity: track(p, [[0.5, 1], [1, 0]]),
      };
    }
    case "sweep": {
      if (w.isKey) return { ...REST, x: w.size * 0.5 * EASE.anticipate(q) };
      const p = staggered(q, w.index, n, 0.25);
      return {
        ...REST,
        x: w.size * 0.9 * p * p,
        skew: 14 * p,
        opacity: track(p, [[0.3, 1], [1, 0]]),
      };
    }
    default:
      return REST;
  }
};

const compose = (...poses: Pose[]): Pose =>
  poses.reduce((a, b) => ({
    x: a.x + b.x,
    y: a.y + b.y,
    rot: a.rot + b.rot,
    skew: a.skew + b.skew,
    sx: a.sx * b.sx,
    sy: a.sy * b.sy,
    opacity: a.opacity * b.opacity,
  }));

export const wordPose = (
  phrase: PlanPhrase,
  layout: PhraseLayout,
  tm: PhraseTiming,
  w: PlacedWord,
  frame: number,
): Pose => {
  const t = frame - tm.hit[w.index];
  const out = wordOut(phrase, w, layout, exitAt(tm, frame));
  switch (phrase.style) {
    case "pop":
      return compose(popIn(t, w), out);
    case "slam":
      return compose(w.isKey ? slamIn(t, w) : popIn(t, w), recoil(w, layout, tm, frame, 1), out);
    case "stack":
      return compose(stackIn(t, w), recoil(w, layout, tm, frame, 0.5), out);
    case "sweep":
      return compose(w.isKey ? sweepTextIn(t, w) : popIn(t, w), recoil(w, layout, tm, frame, 0.45), out);
    case "cascade":
    case "behind":
      return out;
  }
};

/** Pivot of the word pose. */
export const wordOrigin = (w: PlacedWord, style: PlanPhrase["style"]): [number, number] => [
  w.x + w.width / 2,
  style === "pop" || style === "stack" ? w.baseline : (w.top + w.bottom) / 2,
];

/* ----------------------------------------------------------------- letters */

/** Letters move on their own only in these styles. */
export const isSplit = (style: PlanPhrase["style"]): boolean => style === "cascade" || style === "behind";

/** Frames between two letters. A word is complete soon after it starts, however long it is. */
const letterStep = (n: number, spoken: number, fastest: number, slowest: number): number =>
  n < 2 ? 0 : Math.min(slowest, Math.max(fastest, (spoken * 0.55) / (n - 1)));

export const glyphPose = (
  phrase: PlanPhrase,
  tm: PhraseTiming,
  w: PlacedWord,
  gi: number,
  frame: number,
): Pose => {
  const n = w.shape.glyphs.length;
  const word = phrase.words[w.index];
  const spoken = Math.min(word.endFrame, tm.end) - tm.hit[w.index];
  const q = exitAt(tm, frame);

  if (phrase.style === "cascade") {
    // In a very short phrase the letters hurry, so the whole word is seen before it leaves.
    const calm = Math.max(0, tm.end - tm.exit - tm.hit[w.index] - 2);
    const step = Math.min(letterStep(n, spoken, 0.35, 1), Math.min(6.5, calm * 0.5) / Math.max(1, n - 1));
    const t = frame - tm.hit[w.index] - gi * step;
    const inn: Pose = {
      ...REST,
      y: w.size * track(t, [[-1, 1.1], [0, 0.42], [1, -0.17], [2, -0.07], [3, 0.03], [4, 0]]),
      sx: track(t, [[-1, 0.5], [0, 0.78], [1, 0.94], [2, 1.05], [3, 0.99], [4, 1]]),
      sy: track(t, [[-1, 1.5], [0, 1.28], [1, 1.12], [2, 0.93], [3, 1.02], [4, 1]]),
      rot: side(gi) * track(t, [[-1, 26], [0, 15], [1, -6], [2, -2], [3, 1], [4, 0]]),
      opacity: track(t, [[-0.55, 0], [-0.05, 1]]),
    };
    if (q <= 0) return inn;
    const p = staggered(q, gi, n, 0.45);
    return compose(inn, {
      ...REST,
      y: w.size * track(p, [[0, 0], [0.25, 0.07], [0.6, -0.4], [1, -1.1]]),
      sy: track(p, [[0, 1], [0.25, 0.9], [0.6, 1.2], [1, 1.4]]),
      sx: track(p, [[0, 1], [0.6, 0.85], [1, 0.5]]),
      rot: side(gi) * track(p, [[0.2, 0], [1, 18]]),
      opacity: track(p, [[0.45, 1], [1, 0]]),
    });
  }

  if (phrase.style === "behind") {
    // Shoots up from the baseline, middle letters first, so it seems to grow from the head.
    const fromMid = Math.abs(gi - (n - 1) / 2);
    const t = frame - tm.hit[w.index] - fromMid * Math.min(0.7, 4 / Math.max(1, n / 2));
    const spread = Math.sign(gi - (n - 1) / 2) * fromMid;
    const life = clamp01((frame - tm.hit[w.index]) / Math.max(30, tm.end - tm.hit[w.index]));
    const inn: Pose = {
      ...REST,
      sy: track(t, [[-1.5, 0], [-1, 0.12], [0, 0.62], [1, 1.06], [2, 1.1], [3, 0.985], [4, 0.97], [6, 1.004], [7, 1]]),
      sx: track(t, [[-1, 0.8], [0, 0.88], [1, 0.95], [2, 0.97], [3, 1.02], [5, 1]]),
      // Letters keep easing apart during the hold.
      x: w.isKey ? spread * w.size * 0.012 * (life - 1) : 0,
      opacity: track(t, [[-1.4, 0], [-0.8, 1]]),
    };
    if (q <= 0) return inn;
    const p = q; // all letters leave together, so the word stays readable to the end
    return compose(inn, {
      ...REST,
      sy: track(p, [[0, 1], [0.22, 1.05], [0.5, 0.7], [0.8, 0.2], [1, 0]]),
      opacity: track(p, [[0.75, 1], [1, 0]]),
    });
  }
  return REST;
};

/* ------------------------------------------------------------- accessories */

/** Left and right edge of the accent box, 0..1 of its width, plus height. */
export const sweepBox = (
  tm: PhraseTiming,
  w: PlacedWord,
  frame: number,
  delay: number,
): { l: number; r: number; h: number } => {
  const t = frame - tm.hit[w.index] - delay;
  const q = clamp01(exitAt(tm, frame - delay * 0.6));
  return {
    l: track(q, [[0, 0], [0.2, -0.015], [0.45, 0.22], [0.7, 0.72], [1, 1]]),
    r: track(t, [[-1, 0], [0, 0.56], [1, 0.93], [2, 1.012], [3, 1.004], [4, 1]]),
    h: track(t, [[-1, 0.5], [0, 0.8], [1, 1.05], [2, 0.985], [3, 1]]),
  };
};

/** 1 on the hit frame, gone after 3 frames. Turns the letters white for a moment. */
export const hitFlash = (t: number): number =>
  t < -0.01 ? 1 : track(t, [[0, 1], [1, 0.55], [2, 0.16], [3, 0]]);

/** Position of the light band that crosses a key word once after it settles. -0.3 .. 1.3 */
export const sheenAt = (t: number): number | null => {
  const p = prog(t, 7, 13, EASE.keynote);
  return p <= 0 || p >= 1 ? null : -0.3 + 1.6 * p;
};
