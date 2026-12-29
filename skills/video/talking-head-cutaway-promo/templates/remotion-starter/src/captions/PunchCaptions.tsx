/**
 * Punchy word-by-word captions driven by edit_plan.json.
 *
 *   <PunchCaptions plan={plan} layer="front" />   above everything
 *   <PunchCaptions plan={plan} layer="behind" />  between footage and matte
 *
 * Six styles, each with its own entry, hold and exit: pop, slam, cascade,
 * stack, sweep, behind. A word is never visible before it is spoken (a slam may
 * fly in during the 2 frames before its hit).
 */
import React, { useMemo } from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { EditPlan, PlanPhrase } from "../types";
import { cameraAt } from "../motion/CameraRig";
import { noise1 } from "../motion/motion";
import {
  glideAt,
  glyphPose,
  hitFlash,
  isSplit,
  phrasePose,
  sheenAt,
  sweepBox,
  timePhrase,
  track,
  wordOrigin,
  wordPose,
  type PhraseTiming,
} from "./animate";
import { useCaptionFonts } from "./fonts";
import { BOX_PAD, layoutBehind, layoutPhrase, type PhraseLayout, type PlacedWord, type View } from "./layout";
import { css, mul, poseMatrix, REST, type Mat } from "./matrix";
import type { Sampled } from "./MotionBlur";
import { glyphRect, Letters, mix, paintFor, PLAIN_ON_BOX, WordArt, type Paint } from "./WordArt";

export type CaptionLayer = "front" | "behind";

/** What the camera leaves visible during the whole phrase, in footage pixels. */
const viewOf = (phrase: PlanPhrase, plan: EditPlan): View => {
  const { width, height } = plan.video;
  const view: View = { left: 0, right: width, top: 0 };
  for (let f = phrase.startFrame; f < phrase.endFrame; f++) {
    const c = cameraAt({ ...plan, impacts: [] }, f);
    const ox = (c.originX / 100) * width;
    const oy = (c.originY / 100) * height;
    view.left = Math.max(view.left, ox + (0 - ox - c.dx) / c.scale);
    view.right = Math.min(view.right, ox + (width - ox - c.dx) / c.scale);
    view.top = Math.max(view.top, oy + (0 - oy - c.dy) / c.scale);
  }
  return view;
};

/** Short spokes that shoot out from a slam. Kept inside the safe area. */
const Burst: React.FC<{
  id: string;
  w: PlacedWord;
  t: number;
  colors: string[];
  bounds: [number, number];
  floor: number;
}> = ({ id, w, t, colors, bounds, floor }) => {
  if (t < 0 || t >= 7) return null;
  const head = track(t, [[0, 0.35], [1, 0.72], [2, 0.88], [6, 1]]);
  const tail = track(t, [[0, 0], [1, 0.2], [2, 0.5], [4, 0.86], [6.5, 1]]);
  const width = track(t, [[0, 11], [2, 8], [6, 2]]);
  const cx = w.x + w.width / 2;
  const cy = (w.top + w.bottom) / 2;
  const hw = w.width / 2 + 4;
  const hh = (w.bottom - w.top) / 2 + 12;
  const n = 7;
  const rays = [-1, 1].flatMap((dir) =>
    Array.from({ length: n }, (_, i) => {
      const u = (i / (n - 1)) * 2 - 1;
      const j = noise1(`${id}-ray${dir}`, i * 3.7);
      const x = cx + u * hw * 0.98;
      const y = Math.min(floor, cy + dir * hh);
      const len = w.size * (0.3 + 0.13 * j) * (1 + 0.25 * Math.abs(u));
      return { x, y, vx: u * len * 0.95, vy: dir * len, c: colors[(i + (dir > 0 ? 1 : 0)) % colors.length] };
    }),
  );
  const keep = (x: number) => Math.min(bounds[1] - width / 2, Math.max(bounds[0] + width / 2, x));
  return (
    <g strokeLinecap="round" strokeWidth={width}>
      {rays.map((r, i) => {
        // Spokes that would cross the lower safe line fly flatter instead.
        const room = r.vy > 0 ? Math.max(0, Math.min(1, (floor - r.y) / r.vy)) : 1;
        return (
          <line
            key={i}
            x1={keep(r.x + r.vx * tail)}
            y1={r.y + r.vy * tail * room}
            x2={keep(r.x + r.vx * head)}
            y2={r.y + r.vy * head * room}
            stroke={r.c}
          />
        );
      })}
    </g>
  );
};

/** Outline copy that leaves the word on impact and fades. Stops at the safe width. */
const Echo: React.FC<{ w: PlacedWord; t: number; color: string; bounds: [number, number] }> = ({ w, t, color, bounds }) => {
  if (t < 0 || t >= 4) return null;
  const room = Math.min(w.x - bounds[0], bounds[1] - w.x - w.width) - 14;
  const grow = Math.max(0, Math.min(0.26, (2 * room) / w.width));
  const s = 1 + grow * track(t, [[0, 0.3], [1, 0.72], [2, 0.9], [4, 1]]);
  const m = poseMatrix({ ...REST, sx: s, sy: s }, w.x + w.width / 2, (w.top + w.bottom) / 2);
  return (
    <g transform={css(m)} opacity={track(t, [[0, 0.95], [1, 0.75], [2, 0.32], [4, 0]])}>
      <Letters w={w} split={false} fill="none" stroke={color} strokeWidth={track(t, [[0, 9], [5, 2]])} />
    </g>
  );
};

/** Accent box of a "sweep" word: accent2 leads, accent covers it, the word is cut out by the box. */
const SweepWord: React.FC<{
  id: string;
  w: PlacedWord;
  tm: PhraseTiming;
  frame: number;
  phraseMat: Mat;
  sample: (frame: number) => Sampled;
  plan: EditPlan;
}> = ({ id, w, tm, frame, phraseMat, sample, plan }) => {
  const padX = BOX_PAD.x * w.size;
  const padY = BOX_PAD.y * w.size;
  const left = w.x - padX;
  const width = w.width + 2 * padX;
  const mid = (w.top + w.bottom) / 2;
  const slant = w.size * 0.07;

  const shape = (f: number, delay: number): string => {
    const b = sweepBox(tm, w, f, delay);
    const h = ((w.bottom - w.top) / 2 + padY) * b.h;
    const l = left + width * b.l;
    const r = left + width * b.r;
    if (r - l < 1) return "";
    return `M${l + slant} ${mid - h}L${r + slant} ${mid - h}L${r - slant} ${mid + h}L${l - slant} ${mid + h}Z`;
  };
  // Edge smear: the box is drawn at several moments of the open shutter.
  const smear = Array.from({ length: 11 }, (_, i) => i * 0.06);
  const layerOf = (delay: number, fill: string) =>
    smear.map((s, i) => {
      const d = shape(frame - s, delay);
      return d ? <path key={i} d={d} fill={fill} opacity={i === 0 ? 1 : 0.17} strokeLinejoin="round" stroke={fill} strokeWidth={w.size * 0.05} /> : null;
    });
  const off = w.size * 0.055;
  const clip = shape(frame, 0);
  const hot = hitFlash(frame - tm.hit[w.index]);
  const accent = plan.theme.accent;

  return (
    <g>
      <defs>
        <clipPath id={`clip-${id}`}>
          <path d={clip || "M0 0"} />
        </clipPath>
        <linearGradient id={`box-${id}`} gradientUnits="userSpaceOnUse" x1={0} x2={0} y1={w.top - padY} y2={w.bottom + padY}>
          <stop offset="0" stopColor={mix(accent, "#FFFFFF", 0.22)} />
          <stop offset="0.5" stopColor={accent} />
          <stop offset="1" stopColor={mix(accent, "#000000", 0.09)} />
        </linearGradient>
        <filter id={`bs-${id}`} filterUnits="userSpaceOnUse" x={left - 90} y={w.top - padY - 90} width={width + 180} height={w.bottom - w.top + 2 * padY + 220}>
          <feGaussianBlur stdDeviation="16" />
        </filter>
      </defs>
      <g transform={css(phraseMat)}>
        <path d={clip || "M0 0"} fill="#000" opacity={0.6} transform={`translate(${off} ${off + 14})`} filter={`url(#bs-${id})`} />
        <g transform={`translate(${off} ${off})`}>{layerOf(-0.8, plan.theme.accent2)}</g>
        {layerOf(0, `url(#box-${id})`)}
        {hot > 0.02 && clip ? <path d={clip} fill="#FFF" opacity={hot * 0.55} /> : null}
      </g>
      <g clipPath={`url(#clip-${id})`} transform={css(phraseMat)}>
        <WordArt
          id={id}
          w={w}
          paint={PLAIN_ON_BOX}
          frame={frame}
          split={false}
          sample={sample}
          flash={() => 0}
          sheen={null}
          shadow={0}
          sharp={0.6}
        />
      </g>
    </g>
  );
};

const Phrase: React.FC<{ phrase: PlanPhrase; plan: EditPlan; frame: number }> = ({ phrase, plan, frame }) => {
  const layout: PhraseLayout = useMemo(
    () => (phrase.style === "behind" ? layoutBehind(phrase, plan, viewOf(phrase, plan)) : layoutPhrase(phrase, plan)),
    [phrase, plan],
  );
  const tm = useMemo(
    () => timePhrase(phrase, layout, plan.video.durationInFrames),
    [phrase, layout, plan.video.durationInFrames],
  );
  if (frame >= tm.end) return null;

  const { base, accent, accent2 } = plan.theme;
  const split = isSplit(phrase.style);
  const behind = phrase.style === "behind";
  const phraseMat = (f: number): Mat => poseMatrix(phrasePose(phrase, layout, tm, f), layout.cx, layout.cy);
  /** Block matrix plus the word's own shift while the line fills up. */
  const placeMat = (w: PlacedWord, f: number): Mat => {
    const g = glideAt(w, tm, f);
    return mul(phraseMat(f), [1, 0, 0, 1, g.x, g.y]);
  };

  const paint = (w: PlacedWord): Paint => {
    const loud = w.emphasis > 0 || (w.isKey && phrase.style === "slam");
    return loud ? paintFor(accent, "#FFFFFF", !behind) : paintFor(base, phrase.style === "cascade" ? accent : base, !behind);
  };

  // Key words are drawn last, on top.
  const order = [...layout.words].sort((a, b) => Number(a.isKey) - Number(b.isKey) || a.index - b.index);
  const safeX: [number, number] = [plan.safe.left + 10, plan.video.width - plan.safe.right - 10];

  return (
    <>
      {phrase.style === "slam"
        ? layout.words
            .filter((w) => w.isKey)
            .map((w) => (
              <g key={`burst-${w.index}`} transform={css(placeMat(w, frame))}>
                <Burst
                  id={`${phrase.id}-${w.index}`}
                  w={w}
                  t={frame - tm.hit[w.index]}
                  colors={[accent, "#FFFFFF", accent2]}
                  bounds={safeX}
                  floor={plan.video.height - (phrase.safeBottom ?? plan.safe.bottom) - 24}
                />
              </g>
            ))
        : null}
      {order.map((w) => {
        if (frame < tm.show[w.index]) return null;
        const id = `${phrase.id}-${w.index}`.replace(/[^\w-]/g, "_");
        const t = frame - tm.hit[w.index];
        const [ox, oy] = wordOrigin(w, phrase.style);
        const inWord = (f: number): Sampled => {
          const p = wordPose(phrase, layout, tm, w, f);
          return { m: poseMatrix(p, ox, oy), opacity: p.opacity };
        };
        const sample = (f: number, gi: number): Sampled => {
          const word = inWord(f);
          let m = mul(placeMat(w, f), word.m);
          let opacity = word.opacity;
          if (w.stretchY !== 1) m = mul(m, [1, 0, 0, w.stretchY, 0, w.baseline * (1 - w.stretchY)]);
          if (split) {
            const p = glyphPose(phrase, tm, w, gi, f);
            const r = glyphRect(w, gi);
            m = mul(m, poseMatrix(p, r.x + r.w / 2, behind ? w.baseline : w.baseline - (w.shape.asc * w.size) / 2));
            opacity *= p.opacity;
          }
          return { m, opacity };
        };

        if (phrase.style === "sweep" && w.isKey) {
          return <SweepWord key={id} id={id} w={w} tm={tm} frame={frame} phraseMat={placeMat(w, frame)} sample={inWord} plan={plan} />;
        }
        const slam = phrase.style === "slam" && w.isKey;
        const sheen = w.isKey && w.emphasis === 2 && frame < tm.end - tm.exit ? sheenAt(t - (split ? 4 : 0)) : null;
        return (
          <React.Fragment key={id}>
            {slam ? (
              <g transform={css(placeMat(w, frame))}>
                <Echo w={w} t={t} color={accent2} bounds={safeX} />
              </g>
            ) : null}
            <WordArt
              id={id}
              w={w}
              paint={paint(w)}
              frame={frame}
              split={split}
              sample={sample}
              flash={(gi) => (w.emphasis > 0 || slam || phrase.style === "cascade" ? hitFlash(split ? t - gi * 0.6 : t) : 0)}
              sheen={sheen}
              shadow={behind ? 0.5 : 0.62}
              sharp={slam || phrase.style === "pop" ? 0.5 : undefined}
            />
          </React.Fragment>
        );
      })}
    </>
  );
};

export const PunchCaptions: React.FC<{
  plan: EditPlan;
  layer: CaptionLayer;
}> = ({ plan, layer }) => {
  const frame = useCurrentFrame();
  const ready = useCaptionFonts();
  if (!ready) return null;
  const active = plan.phrases.filter(
    (p) =>
      (p.style === "behind") === (layer === "behind") &&
      p.words.length > 0 &&
      frame >= p.startFrame &&
      frame < p.endFrame,
  );
  if (active.length === 0) return null;
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg
        width={plan.video.width}
        height={plan.video.height}
        viewBox={`0 0 ${plan.video.width} ${plan.video.height}`}
        style={{ position: "absolute", inset: 0, overflow: "hidden" }}
      >
        {active.map((p) => (
          <Phrase key={p.id} phrase={p} plan={plan} frame={frame} />
        ))}
      </svg>
    </AbsoluteFill>
  );
};

