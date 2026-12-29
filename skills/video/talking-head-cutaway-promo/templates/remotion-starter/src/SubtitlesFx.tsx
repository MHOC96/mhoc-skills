import React, { useMemo } from "react";
import { Video } from "@remotion/media";
import {
  AbsoluteFill,
  Freeze,
  Sequence,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
  type CalculateMetadataFunction,
} from "remotion";
import { GlassSweat } from "./scenes/GlassSweat";
import { mixHex } from "./scenes/Research";
import { SceneLayer, cutoutFilter, sceneClip } from "./scenes/SceneLayer";
import { SoundLayer } from "./audio/SoundLayer";
import { PunchCaptions } from "./captions/PunchCaptions";
import { GraphicsLayer } from "./graphics/GraphicsLayer";
import { CameraRig } from "./motion/CameraRig";
import { TransitionLayer } from "./motion/TransitionPack";
import type { EditPlan, MatteClip } from "./types";

/** Shaded sides of drawings. The default colours have hand-picked shades; brand colours get a darker mix. */
const darkTones = ({ accent, accent2 }: EditPlan["theme"]): React.CSSProperties =>
  ({
    "--accent-dark": accent.toUpperCase() === "#FFD60A" ? "#E39A00" : mixHex(accent, "#000000", 0.3),
    "--accent2-dark": accent2.toUpperCase() === "#FF2BD6" ? "#B3108F" : mixHex(accent2, "#000000", 0.3),
  }) as React.CSSProperties;

/**
 * full     = the finished picture and sound (what gets delivered)
 * captions = front captions alone on a transparent background
 * probe    = test pattern in place of the footage, through the real camera and
 *            transitions. Pure green with two blue dots; hidden regions are red
 *            and everything outside the footage is magenta.
 * The last two exist so qa_motion.py can measure exactly what is on screen.
 */
export type SubtitlesFxView = "full" | "captions" | "probe";

export type HiddenRegion = { startFrame: number; endFrame: number; x: number; y: number; w: number; h: number };

export type SubtitlesFxProps = {
  /** Path relative to public/. */
  planFile: string;
  voiceSrc: string;
  view: SubtitlesFxView;
  /** Only used by the probe view. */
  hiddenRegions: HiddenRegion[];
  /** Filled in by calculateMetadata from planFile. */
  plan: EditPlan | null;
};

export const defaultSubtitlesFxProps: SubtitlesFxProps = {
  planFile: "edit_plan.json",
  voiceSrc: "media/voice.wav",
  view: "full",
  hiddenRegions: [],
  plan: null,
};

export const calculateSubtitlesFxMetadata: CalculateMetadataFunction<
  SubtitlesFxProps
> = async ({ props, abortSignal }) => {
  const res = await fetch(staticFile(props.planFile), { signal: abortSignal });
  if (!res.ok) {
    throw new Error(
      `Could not load public/${props.planFile} (HTTP ${res.status}). Run build_edit_plan.py first.`,
    );
  }
  const plan = (await res.json()) as EditPlan;
  if (plan.version !== 1) {
    throw new Error(`public/${props.planFile} has version ${plan.version}, expected 1.`);
  }
  return {
    durationInFrames: plan.video.durationInFrames,
    fps: plan.video.fps,
    width: plan.video.width,
    height: plan.video.height,
    props: { ...props, plan },
  };
};

/**
 * Captions that last until the final frame should hold there, not animate out.
 * Moving their end past the video puts the exit where nobody sees it.
 */
const TAIL = 24;
const holdLastCaptions = (plan: EditPlan): EditPlan => {
  const end = plan.video.durationInFrames;
  return {
    ...plan,
    video: { ...plan.video, durationInFrames: end + TAIL },
    phrases: plan.phrases.map((p) => (p.endFrame >= end ? { ...p, endFrame: end + TAIL } : p)),
  };
};

const fill: React.CSSProperties = { width: "100%", height: "100%" };

const Matte: React.FC<{ clip: MatteClip; filter?: string }> = ({ clip, filter }) => {
  const { durationInFrames } = useVideoConfig();
  const from = clip.startFrame;
  const length = Math.min(clip.endFrame, durationInFrames) - from;
  if (length <= 0) return null;
  return (
    <Sequence from={from} durationInFrames={length} name={`matte ${from}`}>
      {/* Keeps the matte's colours exact. OffthreadVideo darkens dark, half-transparent pixels such as hair. */}
      <Video src={staticFile(clip.src)} muted disallowFallbackToOffthreadVideo objectFit="cover" style={{ ...fill, filter }} />
    </Sequence>
  );
};

/** Dot centres in percent of the frame; qa_motion.py uses the same numbers. */
const PROBE_DOTS = [
  { x: 30, y: 30 },
  { x: 70, y: 60 },
];

const ProbePicture: React.FC<{ regions: HiddenRegion[] }> = ({ regions }) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ backgroundColor: "#00ff00" }}>
      {PROBE_DOTS.map((d) => (
        <div
          key={d.x}
          style={{
            position: "absolute",
            left: `calc(${d.x}% - 40px)`,
            top: `calc(${d.y}% - 40px)`,
            width: 80,
            height: 80,
            borderRadius: 40,
            backgroundColor: "#0000ff",
          }}
        />
      ))}
      {regions
        .filter((r) => frame >= r.startFrame && frame < r.endFrame)
        .map((r) => (
          <div
            key={`${r.startFrame}-${r.x}-${r.y}`}
            style={{ position: "absolute", left: r.x, top: r.y, width: r.w, height: r.h, backgroundColor: "#ff0000" }}
          />
        ))}
    </AbsoluteFill>
  );
};

export const SubtitlesFx: React.FC<SubtitlesFxProps> = ({ plan, voiceSrc, view, hiddenRegions }) => {
  const frame = useCurrentFrame();
  const captions = useMemo(() => (plan ? holdLastCaptions(plan) : null), [plan]);
  if (!plan || !captions) return null;
  if (view === "captions") {
    return (
      <AbsoluteFill>
        <PunchCaptions plan={captions} layer="front" />
      </AbsoluteFill>
    );
  }
  if (view === "probe") {
    return (
      <AbsoluteFill style={{ backgroundColor: "#ff00ff" }}>
        <TransitionLayer plan={plan}>
          <CameraRig plan={plan}>
            <ProbePicture regions={hiddenRegions} />
          </CameraRig>
        </TransitionLayer>
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill style={{ backgroundColor: "black", ...darkTones(plan.theme) }}>
      <TransitionLayer plan={plan}>
        <CameraRig plan={plan}>
          <AbsoluteFill>
            {/* Decodes in the browser: same frames as OffthreadVideo, several times faster. */}
            <Freeze frame={plan.video.freezeUntil ?? 0} active={frame < (plan.video.freezeUntil ?? 0)}>
              <Video src={staticFile(plan.video.src)} muted objectFit="cover" style={fill} />
            </Freeze>
          </AbsoluteFill>
          <SceneLayer plan={plan} />
          <GraphicsLayer plan={plan} layer="behind" />
          <PunchCaptions plan={captions} layer="behind" />
          {plan.mattes.map((clip) => {
            // Full-body cut-outs have the room's light removed from their edges, so they
            // may only stand in front of a scene, never in front of the room itself.
            const full = clip.src.includes("full_");
            const area = full ? sceneClip(plan, frame, true) : undefined;
            if (area === null) return null;
            return (
              <AbsoluteFill key={`${clip.src}@${clip.startFrame}`} style={{ clipPath: area }}>
                <Matte clip={clip} filter={cutoutFilter(plan, frame)} />
              </AbsoluteFill>
            );
          })}
          {(plan.glassSweat ?? []).map((g) => (
            <GlassSweat key={g.startFrame} startFrame={g.startFrame} endFrame={g.endFrame} frame={frame} />
          ))}
        </CameraRig>
      </TransitionLayer>
      <GraphicsLayer plan={plan} layer="front" />
      <PunchCaptions plan={captions} layer="front" />
      <SoundLayer plan={plan} voiceSrc={voiceSrc} />
    </AbsoluteFill>
  );
};
