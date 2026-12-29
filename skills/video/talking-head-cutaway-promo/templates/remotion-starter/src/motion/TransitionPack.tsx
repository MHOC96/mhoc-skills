import React, { useEffect, useMemo, useState } from "react";
import { AbsoluteFill, cancelRender, continueRender, delayRender, useCurrentFrame } from "remotion";
import type { EditPlan, PlanTransition } from "../types";
import { clamp01 } from "./motion";

/**
 * The cuts are already in the footage. Each effect moves the whole picture so
 * that it is fastest exactly between the last old frame and the first new one.
 * Empty space is filled with the mirrored picture (like Motion Tile with
 * mirror edges in After Effects), and blur follows the real speed.
 */

export interface TransitionState {
  type: PlanTransition["type"];
  /** Whip: picture offset in px. */
  x: number;
  y: number;
  /** Zoomblur: picture scale. */
  scale: number;
  /** Movement during this frame: px for whip, share of size for zoomblur. */
  speed: number;
  /** 0..1, 1 at the cut. Drives flash and rgbsplit. */
  energy: number;
  /** Frames from the cut instant, negative before it. */
  u: number;
}

const WHIP_TRAVEL_X = 0.86;
const WHIP_TRAVEL_Y = 0.5;
/**
 * Zoomblur rushes in on the face, then falls back out of the new shot from the
 * same size. Matching size at the cut hides the jump, and the picture never
 * gets smaller than the frame, so it needs no mirrored edges.
 */
const ZOOM = Math.log(1.5);
const POWER_OUT = 3;
const POWER_IN = 3.4;

/** Frames before and after the cut. Leaving is a bit quicker than landing. */
export const transitionWindow = (t: PlanTransition): { start: number; end: number } => {
  const n = Math.max(4, Math.round(t.durationInFrames));
  const before = Math.max(2, Math.round(n * 0.42));
  return { start: t.frame - before, end: t.frame - before + n };
};

/** 0 at rest -> 1 at the cut, and -1 at the cut -> 0 at rest. */
const travel = (u: number, before: number, after: number): number =>
  u < 0
    ? Math.pow(clamp01(1 + u / before), POWER_OUT)
    : -Math.pow(clamp01(1 - u / after), POWER_IN);

/** Same curve joined up at the cut, so its slope is the speed. */
const joined = (u: number, before: number, after: number): number =>
  u < 0 ? travel(u, before, after) : 2 + travel(u, before, after);

/** Pure state of the transition active on this frame, or null. */
export const transitionAt = (
  transitions: PlanTransition[],
  frame: number,
  size: { width: number; height: number },
): TransitionState | null => {
  for (const t of transitions) {
    const { start, end } = transitionWindow(t);
    if (frame < start || frame >= end) continue;
    const u = frame - (t.frame - 0.5);
    const before = t.frame - start;
    const after = end - t.frame;
    const p = travel(u, before, after);
    const rate = joined(u + 0.5, before, after) - joined(u - 0.5, before, after);
    const energy = Math.pow(clamp01(u < 0 ? 1 + u / before : 1 - u / after), 1.6);
    const state: TransitionState = { type: t.type, x: 0, y: 0, scale: 1, speed: 0, energy, u };
    if (t.type === "whip") {
      const dir = t.direction ?? "left";
      const sign = dir === "left" || dir === "up" ? -1 : 1;
      const horizontal = dir === "left" || dir === "right";
      const dist = horizontal ? size.width * WHIP_TRAVEL_X : size.height * WHIP_TRAVEL_Y;
      if (horizontal) state.x = sign * dist * p;
      else state.y = sign * dist * p;
      state.speed = dist * rate;
    } else if (t.type === "zoomblur") {
      state.scale = Math.exp(Math.abs(p) * ZOOM);
      state.speed = rate * ZOOM;
    }
    return state;
  }
  return null;
};

const FILTER_ID = "transition-fx";

/**
 * Zoom blur as a chain of nested elements, one filter each. A gradient map
 * pulls every pixel towards the centre by a share of its distance, and each
 * pass averages the result with its input. Distances 8:4:2:1 give 16 samples
 * from 4 passes. Keep them on separate elements: chained inside one filter the
 * browser re-evaluates every earlier pass and the cost doubles each time.
 * Pixels are only ever pulled from nearer the centre, so no edge can appear.
 */
const ZOOM_PASSES = [8, 4, 2, 1];

const ZoomPass: React.FC<{ id: string; amount: number; map: string; w: number; h: number; reach: number }> = ({
  id,
  amount,
  map,
  w,
  h,
  reach,
}) => (
  <filter id={id} filterUnits="userSpaceOnUse" primitiveUnits="userSpaceOnUse" colorInterpolationFilters="sRGB" x={0} y={0} width={w} height={h}>
    <feImage href={map} x={0} y={0} width={w} height={h} preserveAspectRatio="none" result="map" />
    <feDisplacementMap in="SourceGraphic" in2="map" scale={amount * 2 * reach} xChannelSelector="R" yChannelSelector="G" result="moved" />
    <feComposite in="SourceGraphic" in2="moved" operator="arithmetic" k1={0} k2={0.5} k3={0.5} k4={0} />
  </filter>
);

const zoomMap = (w: number, h: number, cx: number, cy: number, reach: number): string => {
  const level = (d: number): number => (0.5 - d / (2 * reach)) * 255;
  const stop = (o: number, r: number, g: number): string =>
    `<stop offset="${o}" stop-color="rgb(${r.toFixed(3)},${g.toFixed(3)},0)"/>`;
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}">` +
    `<linearGradient id="x">${stop(0, level(-cx), 0)}${stop(1, level(w - cx), 0)}</linearGradient>` +
    `<linearGradient id="y" x2="0" y2="1">${stop(0, 0, level(-cy))}${stop(1, 0, level(h - cy))}</linearGradient>` +
    `<rect width="100%" height="100%" fill="url(#x)"/>` +
    `<rect width="100%" height="100%" fill="url(#y)" style="mix-blend-mode:plus-lighter"/></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
};

const only = (r: number, g: number, b: number): string =>
  `${r} 0 0 0 0  0 ${g} 0 0 0  0 0 ${b} 0 0  0 0 0 1 0`;

type Mirror = "left" | "right" | "above" | "below";
/** Mirrored copy beside the picture. The 2 px overlap closes the hairline seam. */
const mirror = (side: Mirror, on: boolean): React.CSSProperties =>
  on ? ({ WebkitBoxReflect: `${side} -2px` } as React.CSSProperties) : {};

export const TransitionLayer: React.FC<{ plan: EditPlan; children: React.ReactNode }> = ({
  plan,
  children,
}) => {
  const frame = useCurrentFrame();
  const w: number = plan.video.width;
  const h: number = plan.video.height;
  const { faceBox } = plan;
  const cx = Math.round(faceBox.x + faceBox.w / 2);
  const cy = Math.round(faceBox.y + faceBox.h / 2);
  const reach = Math.max(cx, w - cx, cy, h - cy);
  const usesZoom = plan.transitions.some((t) => t.type === "zoomblur");
  const map = useMemo(() => (usesZoom ? zoomMap(w, h, cx, cy, reach) : null), [usesZoom, w, h, cx, cy, reach]);

  // The map is an image, so make sure it is decoded before any frame is taken.
  const [handle] = useState(() => (map ? delayRender("zoom blur map") : null));
  useEffect(() => {
    if (!map || handle === null) return;
    const img = new Image();
    img.src = map;
    img.decode().then(() => continueRender(handle)).catch(cancelRender);
  }, [map, handle]);

  const s = transitionAt(plan.transitions, frame, plan.video);

  let filter: React.ReactNode = null;
  let zoom = 0;
  let region = { x: 0, y: 0, width: w, height: h };
  let transform: string | undefined;
  let glow = 0;
  let sideways = false;
  let upright = false;

  if (s?.type === "whip") {
    const across = s.x !== 0;
    // Half-open shutter: smear covers half the distance moved in the frame.
    const sigma = Math.min(130, s.speed * 0.22);
    const pad = Math.ceil(sigma * 3) + 6;
    sideways = across;
    upright = !across;
    transform = `translate(${s.x.toFixed(2)}px, ${s.y.toFixed(2)}px)`;
    if (sigma > 0.4) {
      region = across
        ? { x: -pad, y: 0, width: w + 2 * pad, height: h }
        : { x: 0, y: -pad, width: w, height: h + 2 * pad };
      filter = <feGaussianBlur stdDeviation={across ? `${sigma.toFixed(2)} 0` : `0 ${sigma.toFixed(2)}`} />;
    }
  } else if (s?.type === "zoomblur") {
    transform = `scale(${s.scale.toFixed(5)})`;
    const amount = Math.min(0.3, s.speed * 0.75);
    if (map && amount > 0.004) zoom = amount;
  } else if (s?.type === "flash") {
    // Fast attack, longer tail, with a small zoom kick so it has some weight.
    glow = s.u < 0 ? s.energy : Math.pow(s.energy, 0.7);
    transform = `scale(${(1 + 0.05 * glow).toFixed(5)})`;
    const gain = 1 + 1.5 * glow;
    filter = <feColorMatrix type="matrix" values={`${gain} 0 0 0 0  0 ${gain * 0.985} 0 0 0  0 0 ${gain * 0.95} 0 0  0 0 0 1 0`} />;
  } else if (s?.type === "rgbsplit") {
    // Alternates sides every frame, so it buzzes instead of sliding.
    const side = Math.floor(s.u) % 2 === 0 ? 1 : -1;
    const d = 34 * s.energy * side;
    sideways = true;
    transform = `translate(${(-0.35 * d).toFixed(2)}px, 0px)`;
    region = { x: -40, y: 0, width: w + 80, height: h };
    filter = (
      <>
        <feColorMatrix in="SourceGraphic" type="matrix" values={only(1, 0, 0)} result="r" />
        <feOffset in="r" dx={d} dy={0} result="r1" />
        <feColorMatrix in="SourceGraphic" type="matrix" values={only(0, 1, 0)} result="g1" />
        <feColorMatrix in="SourceGraphic" type="matrix" values={only(0, 0, 1)} result="b" />
        <feOffset in="b" dx={-d} dy={0} result="b1" />
        <feBlend in="r1" in2="g1" mode="screen" result="rg" />
        <feBlend in="rg" in2="b1" mode="screen" />
      </>
    );
  }

  // Zoomblur first softens by about half a sample gap, otherwise thin bright
  // lines (logos, stripes) turn into combs.
  const baseFilter = zoom ? `blur(${(zoom * 27).toFixed(2)}px)` : filter ? `url(#${FILTER_ID})` : undefined;

  // The element tree never changes, so the video inside is never remounted.
  let picture = (
    <AbsoluteFill style={baseFilter ? { filter: baseFilter } : undefined}>
      <AbsoluteFill style={transform ? { transform, transformOrigin: `${cx}px ${cy}px` } : undefined}>
        <AbsoluteFill style={mirror("below", upright)}>
          <AbsoluteFill style={mirror("above", upright)}>
            <AbsoluteFill style={mirror("right", sideways)}>
              <AbsoluteFill style={mirror("left", sideways)}>{children}</AbsoluteFill>
            </AbsoluteFill>
          </AbsoluteFill>
        </AbsoluteFill>
      </AbsoluteFill>
    </AbsoluteFill>
  );
  ZOOM_PASSES.forEach((_, i) => {
    picture = <AbsoluteFill style={zoom ? { filter: `url(#${FILTER_ID}-${i})` } : undefined}>{picture}</AbsoluteFill>;
  });

  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <svg width={0} height={0} style={{ position: "absolute" }}>
        {filter ? (
          <filter id={FILTER_ID} filterUnits="userSpaceOnUse" primitiveUnits="userSpaceOnUse" colorInterpolationFilters="sRGB" {...region}>
            {filter}
          </filter>
        ) : null}
        {zoom && map
          ? ZOOM_PASSES.map((n, i) => (
              <ZoomPass key={i} id={`${FILTER_ID}-${i}`} amount={(zoom * n) / 15} map={map} w={w} h={h} reach={reach} />
            ))
          : null}
      </svg>
      {picture}
      {glow > 0 ? (
        <AbsoluteFill style={{ backgroundColor: "#FFF8EA", opacity: 0.8 * glow * glow }} />
      ) : null}
    </AbsoluteFill>
  );
};
