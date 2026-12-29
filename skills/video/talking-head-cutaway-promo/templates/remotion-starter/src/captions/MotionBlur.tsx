/**
 * Real motion blur: the artwork is drawn several times between the previous
 * and the current frame and the copies are averaged, like the shutter in
 * After Effects. Direction and strength come from the movement itself, so
 * slides smear sideways, drops smear down and scaling smears radially.
 */
import React from "react";
import { at, css, type Mat } from "./matrix";

export interface Sampled {
  m: Mat;
  opacity: number;
}

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Props {
  id: string;
  frame: number;
  sample: (frame: number) => Sampled;
  /** Artwork bounds before the matrix is applied. */
  box: Rect;
  /** Share of a frame the shutter stays open. */
  shutter?: number;
  /** Weight of the sharp final copy, so the word is readable even at full speed. */
  sharp?: number;
  children: React.ReactNode;
}

const corners = (b: Rect): [number, number][] => [
  [b.x, b.y],
  [b.x + b.w, b.y],
  [b.x, b.y + b.h],
  [b.x + b.w, b.y + b.h],
];

const MIN_TRAVEL = 3;
const STEP_PX = 4.5;
const MAX_COPIES = 16;

export const MotionBlur: React.FC<Props> = ({
  id,
  frame,
  sample,
  box,
  shutter = 0.75,
  sharp = 0.34,
  children,
}) => {
  const now = sample(frame);
  if (now.opacity <= 0.004) return null;
  const pts = corners(box);
  const path = [now, sample(frame - shutter / 2), sample(frame - shutter)].map((s) =>
    pts.map(([x, y]) => at(s.m, x, y)),
  );
  let dx = 0;
  let dy = 0;
  pts.forEach((_, i) => {
    dx = Math.max(dx, Math.abs(path[0][i][0] - path[1][i][0]) + Math.abs(path[1][i][0] - path[2][i][0]));
    dy = Math.max(dy, Math.abs(path[0][i][1] - path[1][i][1]) + Math.abs(path[1][i][1] - path[2][i][1]));
  });
  const travel = Math.hypot(dx, dy);
  if (travel < MIN_TRAVEL) {
    return (
      <g transform={css(now.m)} opacity={now.opacity}>
        {children}
      </g>
    );
  }

  const n = Math.min(MAX_COPIES, Math.max(3, Math.ceil(travel / STEP_PX)));
  // Small moves stay crisp; the trail takes over as the speed grows.
  const lead = Math.max(1 / n, sharp + (1 - sharp) * Math.max(0, 1 - travel / 40));
  const xs = path.flat().map((p) => p[0]);
  const ys = path.flat().map((p) => p[1]);
  const bx = dx / n;
  const by = dy / n;
  const pad = 40 + 3 * Math.max(bx, by);
  const filterId = `mb-${id}`;
  const x0 = Math.min(...xs) - pad;
  const y0 = Math.min(...ys) - pad;

  // Older copies weigh less, so the trail fades out behind the word.
  const raw = Array.from({ length: n - 1 }, (_, i) => 1 - (0.6 * (i + 1)) / n);
  const rawSum = raw.reduce((a, b) => a + b, 0);
  const copies = [
    { u: frame, weight: lead },
    ...raw.map((r, i) => ({ u: frame - (shutter * (i + 1)) / (n - 1), weight: ((1 - lead) * r) / rawSum })),
  ];

  return (
    <g style={{ isolation: "isolate" }}>
      <defs>
        {/* Melts the gaps between copies together, only along the movement. */}
        <filter
          id={filterId}
          filterUnits="userSpaceOnUse"
          x={x0}
          y={y0}
          width={Math.max(...xs) + pad - x0}
          height={Math.max(...ys) + pad - y0}
          colorInterpolationFilters="sRGB"
        >
          <feGaussianBlur stdDeviation={`${(bx * 0.6).toFixed(2)} ${(by * 0.6).toFixed(2)}`} />
        </filter>
      </defs>
      {copies.map(({ u, weight }, i) => {
        const s = i === 0 ? now : sample(u);
        const o = weight * s.opacity;
        if (o <= 0.002) return null;
        return (
          <g key={i} opacity={o} style={{ mixBlendMode: "plus-lighter" }} filter={i ? `url(#${filterId})` : undefined}>
            <g transform={css(s.m)}>{children}</g>
          </g>
        );
      })}
    </g>
  );
};
