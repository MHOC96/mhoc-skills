import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { cameraAt } from "../motion/CameraRig";
import { clamp01 } from "../motion/motion";
import type { EditPlan, PlanScene, SceneKind } from "../types";
import { Battery } from "./Battery";
import { Fire } from "./Fire";
import { Habits } from "./Habits";
import { HeatIce } from "./HeatIce";
import { Research } from "./Research";
import type { SceneComponent } from "./shared";
import { Water } from "./Water";

/** One backdrop per kind. */
const SCENES: Record<SceneKind, SceneComponent> = {
  fire: Fire,
  heatice: HeatIce,
  water: Water,
  research: Research,
  battery: Battery,
  habits: Habits,
};

/** Light that each scene throws on the speaker's outline, and on the edge of the wipe. */
const glowOf = (kind: SceneKind, theme: EditPlan["theme"]): string => ({
  fire: "#FF8A1F",
  heatice: "#7FE3FF",
  water: "#38BDFF",
  research: theme.accent2,
  battery: "#FFD60A",
  habits: theme.accent2,
})[kind];

const REVEAL = 6;
const RETURN = 5;
/** Share of the camera zoom that the backdrop follows: less than the speaker, so it reads as further away. */
const PARALLAX = 0.25;
/** Extra size, so that shake and parallax never show the backdrop's edge. */
const OVERSCAN = 1.025;

export interface SceneState {
  scene: PlanScene;
  /** 0..1: how far the wipe has crossed, for the reveal and the return. */
  enter: number;
  leave: number;
}

/** The scene on this frame. Without a return when it ends on a cut that has its own transition. */
export const sceneAt = (plan: EditPlan, frame: number): SceneState | null => {
  const scene = (plan.scenes ?? []).find((s) => frame >= s.startFrame && frame < s.endFrame);
  if (!scene) return null;
  const onCut = plan.transitions.some((t) => t.frame === scene.endFrame);
  return {
    scene,
    enter: clamp01((frame - scene.startFrame + 1) / (REVEAL + 1)),
    leave: onCut ? 0 : clamp01((frame - (scene.endFrame - RETURN) + 1) / (RETURN + 1)),
  };
};

const ease = (t: number): number => (t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t));

const SLANT = 300;
const BAND = 150;

/** Left and right edge of the scene at the top of the frame; both are SLANT further left at the bottom. */
const wipe = ({ enter, leave }: SceneState, w: number) => {
  const edge = (t: number) => -BAND + ease(t) * (w + SLANT + 2 * BAND);
  return {
    right: enter < 1 ? edge(enter) : w + SLANT,
    left: leave > 0 ? edge(leave) : -SLANT,
    moving: enter < 1 ? edge(enter) : leave > 0 ? edge(leave) : null,
  };
};

/**
 * Part of the frame that the scene covers right now, or null without a scene.
 * `withBand` adds the coloured edge of the wipe, so that it passes behind the speaker.
 */
export const sceneClip = (plan: EditPlan, frame: number, withBand = false): string | null => {
  const state = sceneAt(plan, frame);
  if (!state) return null;
  const { width: w, height: h } = plan.video;
  const edge = wipe(state, w);
  const left = edge.left - (withBand && state.leave > 0 ? 0.9 * BAND : 0);
  const right = edge.right + (withBand && state.enter < 1 ? 0.47 * BAND : 0);
  return `polygon(${left}px 0, ${right}px 0, ${right - SLANT}px ${h}px, ${left - SLANT}px ${h}px)`;
};

/** Slanted wipe from left to right. The scene follows the first edge and, at the end, leaves behind the second. */
export const SceneLayer: React.FC<{ plan: EditPlan }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const state = sceneAt(plan, frame);
  if (!state) return null;
  const { scene } = state;
  const { width: w, height: h } = plan.video;
  const slant = SLANT;
  const band = BAND;
  const { moving } = wipe(state, w);

  const c = cameraAt(plan, frame);
  const follow = ((1 + (c.scale - 1) * PARALLAX) / c.scale) * OVERSCAN;
  const Backdrop = SCENES[scene.kind];
  const glow = glowOf(scene.kind, plan.theme);
  const strip = (from: number, size: number, fill: string, opacity = 1) => (
    <polygon points={`${from},0 ${from + size},0 ${from + size - slant},${h} ${from - slant},${h}`} fill={fill} opacity={opacity} />
  );
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ clipPath: sceneClip(plan, frame) ?? undefined }}>
        <AbsoluteFill style={{ transform: `scale(${follow})`, transformOrigin: `${c.originX}% ${c.originY}%` }}>
          <Backdrop scene={scene} frame={frame} theme={plan.theme} />
        </AbsoluteFill>
      </AbsoluteFill>
      {moving !== null ? (
        <svg width={w} height={h} style={{ position: "absolute", inset: 0 }}>
          {strip(moving - band * 0.9, band * 0.5, glow, 0.55)}
          {strip(moving - band * 0.4, band * 0.62, glow)}
          {strip(moving + band * 0.22, band * 0.2, "#FFFFFF")}
        </svg>
      ) : null}
    </AbsoluteFill>
  );
};

/**
 * Shadow and light around the cut-out speaker, so he stands in the scene
 * instead of on top of it. Empty outside scenes and while the wipe is moving
 * past him, which keeps the room untouched.
 */
export const cutoutFilter = (plan: EditPlan, frame: number): string | undefined => {
  const state = sceneAt(plan, frame);
  if (!state) return undefined;
  const on = clamp01((state.enter - 0.55) / 0.45) * clamp01(1 - state.leave / 0.45);
  if (on <= 0) return undefined;
  const alpha = (v: number) => Math.round(255 * v * on).toString(16).padStart(2, "0");
  return `drop-shadow(0 0 9px ${glowOf(state.scene.kind, plan.theme)}${alpha(0.42)}) drop-shadow(0 10px 26px #000000${alpha(0.5)})`;
};
