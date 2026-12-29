/** Lettering with depth: outline, extruded side, lit face, soft drop shadow. */
import React from "react";
import { depthOf, outlineOf, type PlacedWord } from "./layout";
import { MotionBlur, type Rect, type Sampled } from "./MotionBlur";
import { css } from "./matrix";

export interface Paint {
  faceTop: string;
  face: string;
  faceBottom: string;
  side: string;
  outline: string | null;
  /** Colour of the short flash when the letters land. */
  flash: string;
}

const INK = "#08080C";

const channels = (hex: string): number[] => {
  const h = hex.replace("#", "");
  const full = h.length === 3 ? [...h].map((c) => c + c).join("") : h;
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
};
export const mix = (a: string, b: string, k: number): string => {
  const B = channels(b);
  return `rgb(${channels(a)
    .map((v, i) => Math.round(v + (B[i] - v) * k))
    .join(",")})`;
};

const isNeutral = (hex: string): boolean => {
  const c = channels(hex);
  return Math.max(...c) - Math.min(...c) < 24;
};

export const paintFor = (color: string, flash: string, outlined = true): Paint => ({
  faceTop: mix(color, "#FFFFFF", 0.35),
  face: color,
  faceBottom: mix(color, "#000000", isNeutral(color) ? 0.06 : 0.12),
  side: mix(color, INK, isNeutral(color) ? 0.62 : 0.55),
  outline: outlined ? INK : null,
  flash,
});

export const PLAIN_ON_BOX: Paint = {
  faceTop: "#17171F",
  face: INK,
  faceBottom: INK,
  side: INK,
  outline: null,
  flash: INK,
};

interface LettersProps {
  w: PlacedWord;
  /** Draw one glyph only. */
  only?: number;
  split: boolean;
  dy?: number;
  fill: string;
  stroke?: string;
  strokeWidth?: number;
}

/** Raw text. Letters are placed one by one only when they move one by one. */
export const Letters: React.FC<LettersProps> = ({ w, only, split, dy = 0, fill, stroke, strokeWidth }) => {
  const common = {
    y: w.baseline + dy,
    fill,
    stroke,
    strokeWidth,
    strokeLinejoin: "round" as const,
    fontFamily: `"${w.shape.font.family}"`,
    fontWeight: w.shape.font.weight,
    fontSize: w.size * w.shape.font.scale,
    style: { textRendering: "geometricPrecision" as const, whiteSpace: "pre" as const },
  };
  if (!split) {
    return (
      <text x={w.x} {...common}>
        {w.shape.text}
      </text>
    );
  }
  return (
    <>
      {w.shape.glyphs.map((g, i) =>
        only !== undefined && only !== i ? null : (
          <text key={i} x={w.x + g.x * w.size + i * w.tracking} {...common}>
            {g.text}
          </text>
        ),
      )}
    </>
  );
};

export const glyphRect = (w: PlacedWord, i: number): Rect => {
  const g = w.shape.glyphs[i];
  return {
    x: w.x + g.x * w.size + i * w.tracking,
    y: w.baseline - w.shape.asc * w.size,
    w: g.w * w.size,
    h: (w.shape.asc + w.shape.desc) * w.size,
  };
};

export const wordRect = (w: PlacedWord): Rect => ({
  x: w.x,
  y: w.baseline - w.shape.asc * w.size,
  w: w.width,
  h: (w.shape.asc + w.shape.desc) * w.size,
});

interface Props {
  id: string;
  w: PlacedWord;
  paint: Paint;
  frame: number;
  split: boolean;
  /** Placement of the word, or of one letter when split. */
  sample: (frame: number, glyph: number) => Sampled;
  /** 0..1 flash strength per letter. */
  flash: (glyph: number) => number;
  /** 0..1 position of the light band, or null. */
  sheen: number | null;
  shadow?: number;
  sharp?: number;
  shutter?: number;
}

export const WordArt: React.FC<Props> = ({
  id,
  w,
  paint,
  frame,
  split,
  sample,
  flash,
  sheen,
  shadow = 0.62,
  sharp,
  shutter,
}) => {
  const outline = outlineOf(w.size);
  // Sinhala counters are small: a shallower side keeps them open, and on the box there is none.
  const depth = depthOf(w.size) * (!w.shape.sinhala ? 1 : paint.outline ? 0.55 : 0);
  const items = split ? w.shape.glyphs.map((_, i) => i) : [0];
  const only = (i: number) => (split ? i : undefined);
  const box = (i: number) => (split ? glyphRect(w, i) : wordRect(w));
  const top = w.baseline - w.shape.asc * w.size;
  const bottom = w.baseline + w.shape.desc * w.size;
  const faceId = `face-${id}`;
  const sheenId = `sheen-${id}`;
  const shadowId = `shadow-${id}`;
  const blur = 7 + w.size * 0.07;

  const back = (i: number) => (
    <>
      {paint.outline
        ? [0, 0.5, 1].map((k) => (
            <Letters
              key={k}
              w={w}
              split={split}
              only={only(i)}
              dy={depth * k}
              fill={paint.outline as string}
              stroke={paint.outline as string}
              strokeWidth={outline * 2}
            />
          ))
        : null}
      {[1, 0.66, 0.33].map((k) => (
        <Letters key={`s${k}`} w={w} split={split} only={only(i)} dy={depth * k} fill={paint.side} />
      ))}
    </>
  );
  const front = (i: number) => {
    const hot = flash(i);
    return (
      <>
        <Letters w={w} split={split} only={only(i)} fill={`url(#${faceId})`} />
        {hot > 0.01 ? (
          <g opacity={hot}>
            <Letters w={w} split={split} only={only(i)} fill={paint.flash} />
          </g>
        ) : null}
        {sheen !== null ? <Letters w={w} split={split} only={only(i)} fill={`url(#${sheenId})`} /> : null}
      </>
    );
  };

  const band = w.size * 0.55;
  const sheenX = sheen === null ? 0 : w.x + sheen * w.width;
  const poses = items.map((i) => sample(frame, i));

  return (
    <g>
      <defs>
        <linearGradient id={faceId} gradientUnits="userSpaceOnUse" x1={0} x2={0} y1={top} y2={bottom}>
          <stop offset="0" stopColor={paint.faceTop} />
          <stop offset="0.45" stopColor={paint.face} />
          <stop offset="1" stopColor={paint.faceBottom} />
        </linearGradient>
        {sheen !== null ? (
          <linearGradient
            id={sheenId}
            gradientUnits="userSpaceOnUse"
            x1={sheenX - band / 2}
            x2={sheenX + band / 2}
            y1={bottom}
            y2={bottom - band * 0.35}
          >
            <stop offset="0" stopColor="#FFF" stopOpacity="0" />
            <stop offset="0.5" stopColor="#FFF" stopOpacity="0.85" />
            <stop offset="1" stopColor="#FFF" stopOpacity="0" />
          </linearGradient>
        ) : null}
        <filter
          id={shadowId}
          filterUnits="userSpaceOnUse"
          x={w.x - w.size}
          y={top - w.size}
          width={w.width + 2 * w.size}
          height={bottom - top + 2 * w.size}
          colorInterpolationFilters="sRGB"
        >
          <feGaussianBlur stdDeviation={blur} />
        </filter>
      </defs>

      <g filter={`url(#${shadowId})`} opacity={shadow} transform={`translate(0 ${(depth + w.size * 0.05).toFixed(2)})`}>
        {items.map((i) =>
          poses[i].opacity > 0.01 ? (
            <g key={i} transform={css(poses[i].m)} opacity={poses[i].opacity}>
              <Letters w={w} split={split} only={only(i)} fill="#000" stroke="#000" strokeWidth={outline * 2.4} />
            </g>
          ) : null,
        )}
      </g>

      {split ? (
        // Two passes, so the outline of one letter never cuts into its neighbour.
        <>
          {items.map((i) => (
            <MotionBlur key={`b${i}`} id={`${id}-b${i}`} frame={frame} sample={(f) => sample(f, i)} box={box(i)} sharp={sharp} shutter={shutter}>
              {back(i)}
            </MotionBlur>
          ))}
          {items.map((i) => (
            <MotionBlur key={`f${i}`} id={`${id}-f${i}`} frame={frame} sample={(f) => sample(f, i)} box={box(i)} sharp={sharp} shutter={shutter}>
              {front(i)}
            </MotionBlur>
          ))}
        </>
      ) : (
        <MotionBlur id={id} frame={frame} sample={(f) => sample(f, 0)} box={box(0)} sharp={sharp} shutter={shutter}>
          {back(0)}
          {front(0)}
        </MotionBlur>
      )}
    </g>
  );
};
