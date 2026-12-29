/** Small 2D affine helpers. A matrix is [a, b, c, d, e, f] as in SVG matrix(). */
export type Mat = readonly [number, number, number, number, number, number];

export interface Pose {
  x: number;
  y: number;
  /** Degrees. */
  rot: number;
  /** Degrees. Positive leans the top to the left, like SVG skewX(-n). */
  skew: number;
  sx: number;
  sy: number;
  opacity: number;
}

export const REST: Pose = { x: 0, y: 0, rot: 0, skew: 0, sx: 1, sy: 1, opacity: 1 };
export const IDENTITY: Mat = [1, 0, 0, 1, 0, 0];

export const mul = (m: Mat, n: Mat): Mat => [
  m[0] * n[0] + m[2] * n[1],
  m[1] * n[0] + m[3] * n[1],
  m[0] * n[2] + m[2] * n[3],
  m[1] * n[2] + m[3] * n[3],
  m[0] * n[4] + m[2] * n[5] + m[4],
  m[1] * n[4] + m[3] * n[5] + m[5],
];

export const at = (m: Mat, x: number, y: number): [number, number] => [
  m[0] * x + m[2] * y + m[4],
  m[1] * x + m[3] * y + m[5],
];

/** Scale, then skew, then rotate around (ox, oy), then move. */
export const poseMatrix = (p: Pose, ox: number, oy: number): Mat => {
  const r = (p.rot * Math.PI) / 180;
  const k = Math.tan((p.skew * Math.PI) / 180);
  const cos = Math.cos(r);
  const sin = Math.sin(r);
  const m: Mat = [cos, sin, -sin, cos, ox + p.x, oy + p.y];
  return mul(mul(m, [p.sx, 0, k * p.sy, p.sy, 0, 0]), [1, 0, 0, 1, -ox, -oy]);
};

export const css = (m: Mat): string => `matrix(${m.map((v) => v.toFixed(5)).join(" ")})`;
