/**
 * Where a caption may stand. Captions are drawn on top of the camera move, so
 * the face and the plan's `avoid` boxes (a shirt logo, say) are first projected through cameraAt for every frame
 * of the phrase; the caption then gets one position that is clear of all of them.
 */
import type { Box, EditPlan, PlanPhrase } from "../types";
import { cameraAt } from "../motion/CameraRig";

export interface Extent {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

const EXIT_MARGIN = 4;

/** Screen area a footage box takes on one frame. */
export const projectBox = (plan: EditPlan, box: Box, frame: number): Extent => {
  const { width, height } = plan.video;
  const c = cameraAt(plan, frame);
  const ox = (c.originX / 100) * width;
  const oy = (c.originY / 100) * height;
  const r = (c.rotate * Math.PI) / 180;
  const cos = Math.cos(r) * c.scale;
  const sin = Math.sin(r) * c.scale;
  const pts = [
    [box.x, box.y],
    [box.x + box.w, box.y],
    [box.x, box.y + box.h],
    [box.x + box.w, box.y + box.h],
  ].map(([x, y]) => [
    ox + c.dx + (x - ox) * cos - (y - oy) * sin,
    oy + c.dy + (x - ox) * sin + (y - oy) * cos,
  ]);
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  return { left: Math.min(...xs), right: Math.max(...xs), top: Math.min(...ys), bottom: Math.max(...ys) };
};

/**
 * Everything the box touches while the phrase is readable. The last frames are
 * the exit and often already show the next shot, so they do not count; neither
 * do the frames before the first word lands.
 */
export const sweptBox = (plan: EditPlan, box: Box, phrase: PlanPhrase): Extent => {
  const all: Extent = { left: Infinity, right: -Infinity, top: Infinity, bottom: -Infinity };
  const from = Math.min(Math.min(...phrase.words.map((w) => w.startFrame)), phrase.endFrame - 1);
  const end = Math.min(phrase.endFrame, plan.video.durationInFrames);
  const holds = phrase.endFrame >= plan.video.durationInFrames;
  const to = Math.max(from + 1, holds ? end : end - EXIT_MARGIN);
  for (let f = from; f < to; f++) {
    const e = projectBox(plan, box, f);
    all.left = Math.min(all.left, e.left);
    all.right = Math.max(all.right, e.right);
    all.top = Math.min(all.top, e.top);
    all.bottom = Math.max(all.bottom, e.bottom);
  }
  return all;
};

/** A free strip of the screen, top to bottom. */
export interface Band {
  top: number;
  bottom: number;
  where: "below" | "above";
}

const FACE_GAP = 18;
const AVOID_GAP = 12;
/** Highest a caption goes when there is nothing to avoid on the chest. */
const CHEST_TOP = 1150;

/** Free strips under the face, split by the avoided boxes. The lowest one is "below". */
export const bandsFor = (plan: EditPlan, phrase: PlanPhrase, avoid: Extent[], floor: number): Band[] => {
  const face = sweptBox(plan, plan.faceBox, phrase);
  const under = face.bottom + FACE_GAP;
  const blocks = avoid
    .filter((a) => a.bottom > under && a.top < floor)
    .sort((a, b) => a.top - b.top);
  if (blocks.length === 0) {
    return [{ top: Math.max(under, Math.min(CHEST_TOP, floor - 330)), bottom: floor, where: "below" }];
  }
  const bands: Band[] = [];
  let top = under;
  for (const b of blocks) {
    bands.push({ top, bottom: b.top - AVOID_GAP, where: "above" });
    top = Math.max(top, b.bottom + AVOID_GAP);
  }
  bands.push({ top, bottom: floor, where: "below" });
  // Always keep one, even when everything is blocked.
  const usable = bands.filter((b) => b.bottom - b.top > 90);
  return usable.length ? usable : [{ top: Math.max(under, floor - 330), bottom: floor, where: "below" }];
};
