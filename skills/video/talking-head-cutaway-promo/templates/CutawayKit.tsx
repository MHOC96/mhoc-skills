import React, { useState } from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile } from "remotion";

export interface CutawaySceneProps {
  localFrame: number;
  localSec: number;
  fps: number;
  durFrames: number;
}

export const EASE_KEYNOTE = Easing.bezier(0.22, 1, 0.36, 1);
export const EASE_SNAP = Easing.bezier(0.16, 1, 0.3, 1);

export const SPRING_TACTILE = {
  damping: 16,
  stiffness: 260,
  mass: 0.85,
} as const;

export const SPRING_HEAVY = {
  damping: 20,
  stiffness: 210,
  mass: 1.0,
} as const;

const clamp01 = (v: number): number => Math.max(0, Math.min(1, v));

export interface TactilePaperBgProps {
  children?: React.ReactNode;
  style?: React.CSSProperties;
}

export const TactilePaperBg: React.FC<TactilePaperBgProps> = ({
  children,
  style,
}) => {
  const [grainFailed, setGrainFailed] = useState(false);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#F5F3EE",
        overflow: "hidden",
        ...style,
      }}
    >
      {/* Subtle top-center studio key light */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse 88% 58% at 50% 18%, rgba(255, 255, 255, 0.45) 0%, rgba(255, 255, 255, 0) 72%)",
          pointerEvents: "none",
        }}
      />

      {/* Soft perimeter vignette */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse 96% 88% at 50% 50%, rgba(15, 23, 42, 0) 54%, rgba(15, 23, 42, 0.06) 100%)",
          pointerEvents: "none",
        }}
      />

      {/* Tactile matte paper grain */}
      {!grainFailed && (
        <Img
          src={staticFile("grain.png")}
          onError={() => setGrainFailed(true)}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            opacity: 0.04,
            mixBlendMode: "multiply",
            pointerEvents: "none",
          }}
        />
      )}

      {children}
    </AbsoluteFill>
  );
};

export type ObsidianTint = "navy" | "gold" | "emerald" | "neutral";

const OBSIDIAN_GLOW: Record<ObsidianTint, string> = {
  navy: "rgba(37, 99, 235, 0.13)",
  gold: "rgba(234, 179, 8, 0.11)",
  emerald: "rgba(16, 185, 129, 0.12)",
  neutral: "rgba(226, 232, 240, 0.09)",
};

export interface TactileObsidianBgProps {
  tint?: ObsidianTint;
  children?: React.ReactNode;
  style?: React.CSSProperties;
}

export const TactileObsidianBg: React.FC<TactileObsidianBgProps> = ({
  tint = "neutral",
  children,
  style,
}) => {
  const [grainFailed, setGrainFailed] = useState(false);
  const glow = OBSIDIAN_GLOW[tint];

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#0B0F17",
        overflow: "hidden",
        ...style,
      }}
    >
      {/* Atmospheric subtle radial studio key light (max 13% opacity) */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: `radial-gradient(ellipse 88% 60% at 50% 34%, ${glow} 0%, rgba(11, 15, 23, 0) 72%)`,
          pointerEvents: "none",
        }}
      />

      {/* Soft edge vignette */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse 96% 88% at 50% 50%, rgba(0, 0, 0, 0) 48%, rgba(2, 4, 8, 0.62) 100%)",
          pointerEvents: "none",
        }}
      />

      {/* Subtle tactile film grain */}
      {!grainFailed && (
        <Img
          src={staticFile("grain.png")}
          onError={() => setGrainFailed(true)}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            opacity: 0.05,
            mixBlendMode: "screen",
            pointerEvents: "none",
          }}
        />
      )}

      {children}
    </AbsoluteFill>
  );
};

export interface TransitionShellProps {
  localFrame: number;
  durFrames: number;
  enterType?: "wipe_up" | "wipe_left" | "scale_in";
  children: React.ReactNode;
}

export const TransitionShell: React.FC<TransitionShellProps> = ({
  localFrame,
  durFrames,
  enterType = "wipe_up",
  children,
}) => {
  const safeDur = Math.max(12, durFrames);
  const enterP = interpolate(localFrame, [0, 7], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_SNAP,
  });

  const exitStart = Math.max(7, safeDur - 5);
  const exitP = interpolate(localFrame, [exitStart, safeDur], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE_KEYNOTE,
  });

  const driftProgress = interpolate(localFrame, [0, safeDur], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const driftScale = 1.0 + driftProgress * 0.032;

  let clipPath: string | undefined;
  let tx = 0;
  let ty = 0;
  let scaleMod = 1;
  let opacity = 1;

  if (enterType === "wipe_up") {
    if (enterP < 1) {
      clipPath = `inset(${((1 - enterP) * 100).toFixed(2)}% 0% 0% 0%)`;
      ty = (1 - enterP) * 26;
    } else if (exitP > 0) {
      clipPath = `inset(0% 0% ${(exitP * 100).toFixed(2)}% 0%)`;
      ty = -exitP * 18;
    }
  } else if (enterType === "wipe_left") {
    if (enterP < 1) {
      clipPath = `inset(0% 0% 0% ${((1 - enterP) * 100).toFixed(2)}%)`;
      tx = (1 - enterP) * 30;
    } else if (exitP > 0) {
      clipPath = `inset(0% ${(exitP * 100).toFixed(2)}% 0% 0%)`;
      tx = -exitP * 20;
    }
  } else {
    if (enterP < 1) {
      scaleMod = 0.94 + 0.06 * enterP;
      opacity = clamp01(enterP * 1.45);
    } else if (exitP > 0) {
      scaleMod = 1 + exitP * 0.024;
      opacity = clamp01(1 - exitP);
    }
  }

  return (
    <AbsoluteFill
      style={{
        overflow: "hidden",
        clipPath,
        opacity,
        transform: `translate3d(${tx}px, ${ty}px, 0) scale(${(driftScale * scaleMod).toFixed(4)})`,
        transformOrigin: "50% 50%",
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

export interface MaskedHeadlineProps {
  children: React.ReactNode;
  progress: number;
  offsetPx?: number;
  style?: React.CSSProperties;
}

export const MaskedHeadline: React.FC<MaskedHeadlineProps> = ({
  children,
  progress,
  offsetPx = 18,
  style,
}) => {
  const c = clamp01(progress);
  return (
    <div
      style={{
        overflow: "hidden",
        display: "inline-block",
        paddingTop: "0.04em",
        marginTop: "-0.04em",
        paddingBottom: "0.1em",
        marginBottom: "-0.1em",
        ...style,
      }}
    >
      <div
        style={{
          transform: `translateY(calc(${((1 - c) * 108).toFixed(2)}% + ${((1 - progress) * offsetPx).toFixed(2)}px))`,
          willChange: "transform",
        }}
      >
        {children}
      </div>
    </div>
  );
};

export interface SheenSweepProps {
  progress: number;
  borderRadius?: number | string;
  opacity?: number;
}

export const SheenSweep: React.FC<SheenSweepProps> = ({
  progress,
  borderRadius = 0,
  opacity = 0.55,
}) => {
  if (progress <= 0 || progress >= 1) return null;
  const x = -55 + progress * 210;

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        borderRadius,
        overflow: "hidden",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          position: "absolute",
          top: "-35%",
          bottom: "-35%",
          left: `${x}%`,
          width: "36%",
          transform: "skewX(-24deg)",
          background:
            "linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.85) 50%, rgba(255,255,255,0) 100%)",
          opacity,
        }}
      />
    </div>
  );
};
