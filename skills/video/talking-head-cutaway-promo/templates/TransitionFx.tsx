import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";

export type TransitionKind = "none" | "dip_dark" | "dip_light";

export interface TransitionScene {
  id: string;
  startSec: number;
  transitionIn?: TransitionKind;
}

interface TransitionFxProps {
  scenes: TransitionScene[];
  darkDipColor?: string;
  lightDipColor?: string;
}

/**
 * Restrained micro-exposure dip on hard light/dark scene cuts.
 * Interpolates over `rel` in [-1, 2] (2 visible non-zero frames: 0.08 at rel=0, 0.04 at rel=1).
 */
export const TransitionFx: React.FC<TransitionFxProps> = ({
  scenes,
  darkDipColor = "#000000",
  lightDipColor = "#0D1016",
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {scenes.map((scene) => {
        const kind = scene.transitionIn ?? "none";
        if (kind === "none" || scene.startSec <= 0) return null;

        const startFrame = Math.round(scene.startSec * fps);
        const rel = frame - startFrame;
        if (rel < -1 || rel > 2) return null;

        const opacity = interpolate(rel, [-1, 0, 2], [0, 0.08, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });

        return (
          <AbsoluteFill
            key={scene.id}
            style={{
              backgroundColor: kind === "dip_dark" ? darkDipColor : lightDipColor,
              opacity,
            }}
          />
        );
      })}
    </AbsoluteFill>
  );
};
