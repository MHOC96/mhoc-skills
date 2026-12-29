import type { EditPlan, SfxCue } from "../types";
import manifest from "../../public/sfx/manifest.json";

/**
 * Pure mixing rules for sound effects. `cue.frame` is the frame where the hit is
 * HEARD; the file starts `hitFrames` earlier. The voice is never touched.
 */
interface SfxInfo {
  hitFrames: number;
  durationMs: number;
  peakDb: number;
  loudnessDb: number;
  duckDb: number;
}

export interface ResolvedCue extends SfxInfo {
  key: string;
  file: string;
  hitFrame: number;
  /** First frame of the file. Can be negative for a cue near frame 0. */
  from: number;
  durationInFrames: number;
  /** Gain after stacking and peak rules, before per-frame ducking. */
  gainDb: number;
}

const FILES = manifest.files as Record<string, SfxInfo>;

/** Hits this close together are heard as one event. */
const STACK_FRAMES = 3;
/** Second and third hit of a stack are lowered; any further ones are dropped. */
const STACK_DB = [0, -3, -6];
/** No single effect may peak above this, so voice + effects stay below full scale. */
const MAX_PEAK_DB = -8;
/** The tail of an effect drops by this much once a later one hits. */
const TAIL_DB = 6;
/** Frames before and after the hit that keep full level, so it still lands. */
const HIT_PRE = 1;
const HIT_POST = 2;
/** Outside that window the speech ducking fades in over this many frames. */
const HIT_RAMP = 3;

export const getSfxInfo = (file: string): SfxInfo => {
  const info = FILES[file];
  if (!info) {
    throw new Error(
      `Unknown sound effect "${file}". Known: ${Object.keys(FILES).join(", ")}`,
    );
  }
  return info;
};

const loudness = (c: SfxCue) => c.gainDb + getSfxInfo(c.file).loudnessDb;

/** Applies duplicate, stacking and peak rules. Order of the input does not matter. */
export const resolveCues = (cues: SfxCue[]): ResolvedCue[] => {
  const byLoudness = [...cues].sort(
    (a, b) =>
      loudness(b) - loudness(a) || a.frame - b.frame || (a.file < b.file ? -1 : 1),
  );
  const kept: SfxCue[] = [];
  const out: ResolvedCue[] = [];
  for (const cue of byLoudness) {
    const near = kept.filter((k) => Math.abs(k.frame - cue.frame) <= STACK_FRAMES);
    if (near.length >= STACK_DB.length || near.some((k) => k.file === cue.file)) {
      continue;
    }
    kept.push(cue);
    const info = getSfxInfo(cue.file);
    out.push({
      ...info,
      key: `${cue.frame}-${cue.file}`,
      file: cue.file,
      hitFrame: cue.frame,
      from: cue.frame - info.hitFrames,
      durationInFrames: Math.ceil((info.durationMs / 1000) * manifest.fps),
      gainDb: Math.min(cue.gainDb + STACK_DB[near.length], MAX_PEAK_DB - info.peakDb),
    });
  }
  return out.sort((a, b) => a.from - b.from || (a.key < b.key ? -1 : 1));
};

/** Frames on which a word is being spoken. */
export const speechFrames = (plan: EditPlan): Set<number> => {
  const frames = new Set<number>();
  for (const phrase of plan.phrases) {
    for (const word of phrase.words) {
      for (let f = word.startFrame; f < word.endFrame; f++) frames.add(f);
    }
  }
  return frames;
};

/** Average over 5 frames, so gain moves in small steps and does not click. */
const smooth = (at: (f: number) => number, frame: number): number =>
  (at(frame - 2) + at(frame - 1) + at(frame) + at(frame + 1) + at(frame + 2)) / 5;

/** Linear volume of a cue on an absolute frame. */
export const cueVolume = (
  cue: ResolvedCue,
  all: ResolvedCue[],
  speech: Set<number>,
  frame: number,
): number => {
  const fromHit = Math.max(
    cue.hitFrame - HIT_PRE - frame,
    frame - (cue.hitFrame + HIT_POST),
    0,
  );
  const duckAmount = Math.min(fromHit / HIT_RAMP, 1);
  const underSpeech =
    -cue.duckDb * duckAmount * smooth((f) => (speech.has(f) ? 1 : 0), frame);
  const nextHit = Math.min(
    ...all
      .filter((c) => c.hitFrame > cue.hitFrame + STACK_FRAMES)
      .map((c) => c.hitFrame),
  );
  const tail = -TAIL_DB * smooth((f) => (f >= nextHit ? 1 : 0), frame);
  return 10 ** ((cue.gainDb + underSpeech + tail) / 20);
};
