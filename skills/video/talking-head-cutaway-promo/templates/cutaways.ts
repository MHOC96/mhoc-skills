export type CutawayId = string;

export interface CutawaySegment {
  id: CutawayId;
  startSec: number;
  endSec: number;
  label: string;
}

/**
 * Single source of truth for full-screen graphic cutaway timing.
 * Drives both <CutawayStage /> rendering and <KineticCaptions /> auto-suppression.
 *
 * Replace these sample segments with timestamps aligned to your retimed transcript
 * and SFX hits. Back-to-back handoffs use matching boundaries (segB.endSec === segC.startSec).
 */
export const CUTAWAY_SEGMENTS: CutawaySegment[] = [
  { id: "c01-hook", startSec: 1.0, endSec: 2.8, label: "Hook Statement" },
  { id: "c02-proof", startSec: 6.5, endSec: 10.2, label: "Proof Reveal" },
  { id: "c03-cta", startSec: 10.2, endSec: 14.0, label: "Site Walkthrough" },
];

export const getCutawayAtFrame = (
  frame: number,
  fps: number,
): CutawaySegment | null => {
  for (const seg of CUTAWAY_SEGMENTS) {
    const startFrame = Math.round(seg.startSec * fps);
    const endFrame = Math.round(seg.endSec * fps);
    if (frame >= startFrame && frame < endFrame) {
      return seg;
    }
  }
  return null;
};

export const getCutawayAtTime = (timeSec: number): CutawaySegment | null => {
  for (const seg of CUTAWAY_SEGMENTS) {
    if (timeSec >= seg.startSec && timeSec < seg.endSec) {
      return seg;
    }
  }
  return null;
};

export const isTimeInCutaway = (timeSec: number): boolean =>
  getCutawayAtTime(timeSec) !== null;
