import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { CameraSegment, EditPlan } from "../types";
import { EASE, clamp01, noise1, prog } from "./motion";

/**
 * How the picture is placed this frame. In CSS terms:
 *   transform-origin: originX% originY%
 *   transform: translate(dx px, dy px) rotate(rotate deg) scale(scale)
 */
export interface CameraState {
  scale: number;
  originX: number;
  originY: number;
  dx: number;
  dy: number;
  rotate: number;
}

type CameraPlan = Pick<EditPlan, "camera" | "impacts"> & {
  video: { width: number; height: number };
};

const PUNCH_ATTACK = 5;
const PUNCH_SETTLE = 9;
/** Overshoot as a share of the zoom amount, limited so big punches stay calm. */
const PUNCH_OVERSHOOT = 0.22;
const PUNCH_OVERSHOOT_MAX = 0.035;

/** Size of a strength-1 impact on its first frame. */
const SHAKE_X = 13;
const SHAKE_Y = 20;
const SHAKE_DEG = 0.45;

const easeOutCubic = (t: number): number => 1 - Math.pow(1 - t, 3);
const easeInOutSine = (t: number): number => 0.5 - 0.5 * Math.cos(Math.PI * t);

/** Scale of one segment, without shake. */
const segmentScale = (s: CameraSegment, frame: number): number => {
  const { fromScale: a, toScale: b } = s;
  const len = s.endFrame - s.startFrame;
  if (s.type === "hold") return b;
  if (s.type === "push") {
    return a + (b - a) * prog(frame, s.startFrame, len - 1, easeInOutSine);
  }
  // Punch. Zooming in passes toScale, then comes back down to it and never
  // drops below it. Zooming out lands without overshoot, because going past
  // the target would show more picture than planned.
  const squeeze = Math.min(1, len / (PUNCH_ATTACK + PUNCH_SETTLE + 1));
  const attack = PUNCH_ATTACK * squeeze;
  const settle = PUNCH_SETTLE * squeeze;
  if (b <= a) return a + (b - a) * prog(frame, s.startFrame, attack + settle, EASE.keynote);
  const peak = b + Math.min((b - a) * PUNCH_OVERSHOOT, PUNCH_OVERSHOOT_MAX);
  const f = frame - s.startFrame;
  if (f < attack) return a + (peak - a) * easeOutCubic(clamp01(f / attack));
  return peak + (b - peak) * easeInOutSine(clamp01((f - attack) / settle));
};

const shakeAt = (
  impacts: EditPlan["impacts"],
  frame: number,
): { env: number; x: number; y: number; r: number } => {
  let env = 0;
  let x = 0;
  let y = 0;
  let r = 0;
  for (const im of impacts) {
    const strength = clamp01(im.strength);
    const dur = 10 + 6 * strength;
    const f = frame - im.frame;
    if (f < 0 || f >= dur || strength === 0) continue;
    const e = strength * Math.pow(1 - f / dur, 2.4);
    const seed = `impact${im.frame}`;
    // First frame is always a clear downward knock; noise takes over after it.
    const swing = Math.cos(f * 2.05);
    env += e;
    y += e * (0.68 * swing + 0.32 * noise1(`${seed}y`, f * 0.9));
    x += e * (0.45 * Math.sin(f * 2.05 + 0.6) + 0.55 * noise1(`${seed}x`, f * 0.9));
    r += e * (0.5 * Math.sin(f * 1.8 + 0.9) + 0.5 * noise1(`${seed}r`, f * 0.8));
  }
  if (env > 1) {
    x /= env;
    y /= env;
    r /= env;
    env = 1;
  }
  return { env, x, y, r };
};

/**
 * Part of the source picture that may be seen. Normally all of it. An origin
 * on an edge (0 or 100) means "crop everything off the opposite side", so the
 * strip that the zoom removes there is treated as off limits: shake may not
 * bring it back.
 */
const allowedRange = (originPct: number, size: number, scale: number): [number, number] => {
  if (originPct <= 0) return [0, size / scale];
  if (originPct >= 100) return [size - size / scale, size];
  return [0, size];
};

const placeAxis = (
  centre: number,
  half: number,
  [lo, hi]: [number, number],
  room: number,
  offset: number,
): number => {
  const min = lo + half;
  const max = hi - half;
  if (min >= max) return (lo + hi) / 2;
  // Keep `room` free on both sides so the shake is not cut off on one side.
  const inset = Math.min(room, (max - min) / 2);
  const base = Math.min(max - inset, Math.max(min + inset, centre));
  return Math.min(max, Math.max(min, base - offset));
};

/**
 * Pure camera position for any frame. Guarantees that the output frame is
 * fully covered by picture, and that rows or columns cropped by a segment
 * with its origin on an edge stay cropped during overshoot and shake.
 */
export const cameraAt = (plan: CameraPlan, frame: number): CameraState => {
  const { width: W, height: H } = plan.video;
  const seg = plan.camera.find((s) => frame >= s.startFrame && frame < s.endFrame);
  const base = Math.max(1, seg ? segmentScale(seg, frame) : 1);
  const originX = seg ? Math.min(100, Math.max(0, seg.originX)) : 50;
  const originY = seg ? Math.min(100, Math.max(0, seg.originY)) : 50;
  const shake = shakeAt(plan.impacts, frame);
  if (shake.env <= 0) return { scale: base, originX, originY, dx: 0, dy: 0, rotate: 0 };

  const ox = (originX / 100) * W;
  const oy = (originY / 100) * H;
  const cropScale = seg ? Math.min(base, Math.max(1, seg.toScale)) : 1;
  const rangeX = allowedRange(originX, W, cropScale);
  const rangeY = allowedRange(originY, H, cropScale);

  // Extra scale follows the smooth envelope, not the noise, so it reads as one
  // soft kick instead of a flicker. It is zero when the zoom already has room.
  const maxRad = (SHAKE_DEG * shake.env * Math.PI) / 180;
  const roomX = SHAKE_X * shake.env;
  const roomY = SHAKE_Y * shake.env;
  const needX = (W + H * Math.sin(maxRad) + 2 * roomX) / (rangeX[1] - rangeX[0]);
  const needY = (H + W * Math.sin(maxRad) + 2 * roomY) / (rangeY[1] - rangeY[0]);
  const scale = Math.max(base, needX, needY);

  const rotate = SHAKE_DEG * shake.r;
  const rad = (rotate * Math.PI) / 180;
  const cos = Math.cos(rad);
  const sin = Math.sin(rad);
  // Half size of the source area this frame looks at.
  const halfW = (W * cos + H * Math.abs(sin)) / (2 * scale);
  const halfH = (H * cos + W * Math.abs(sin)) / (2 * scale);
  // Source point at the middle of the frame, first without shake.
  const midX = ox + (W / 2 - ox) / base;
  const midY = oy + (H / 2 - oy) / base;
  const cx = placeAxis(midX, halfW, rangeX, roomX / scale, (SHAKE_X * shake.x) / scale);
  const cy = placeAxis(midY, halfH, rangeY, roomY / scale, (SHAKE_Y * shake.y) / scale);
  // Turn "source point (cx, cy) is centred" back into a CSS translate.
  const rx = (cx - ox) * scale;
  const ry = (cy - oy) * scale;
  return {
    scale,
    originX,
    originY,
    dx: W / 2 - ox - (rx * cos - ry * sin),
    dy: H / 2 - oy - (rx * sin + ry * cos),
    rotate,
  };
};

/** CSS for a camera state. Empty when the camera is at rest. */
export const cameraStyle = (c: CameraState): React.CSSProperties => {
  if (c.scale === 1 && c.dx === 0 && c.dy === 0 && c.rotate === 0) return {};
  const move = c.dx !== 0 || c.dy !== 0 ? `translate(${c.dx.toFixed(3)}px, ${c.dy.toFixed(3)}px) ` : "";
  const turn = c.rotate !== 0 ? `rotate(${c.rotate.toFixed(5)}deg) ` : "";
  return {
    transform: `${move}${turn}scale(${c.scale.toFixed(6)})`,
    transformOrigin: `${c.originX}% ${c.originY}%`,
  };
};

export const CameraRig: React.FC<{ plan: EditPlan; children: React.ReactNode }> = ({
  plan,
  children,
}) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <AbsoluteFill style={cameraStyle(cameraAt(plan, frame))}>{children}</AbsoluteFill>
    </AbsoluteFill>
  );
};
