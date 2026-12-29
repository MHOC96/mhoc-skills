/**
 * Turns a phrase into absolutely positioned words. Every word gets its final
 * place up front, so a later word never moves an earlier one.
 */
import { measureText } from "@remotion/layout-utils";
import type { EditPlan, PlanPhrase } from "../types";
import { LATIN_FONT, SINHALA_FONT, type CaptionFont } from "./fonts";
import { bandsFor, sweptBox } from "./zones";

export interface Glyph {
  text: string;
  /** Left edge and advance, in em, kerning included. */
  x: number;
  w: number;
}

/** A word measured once, at caption size 1 (the script's own font scale is included). */
export interface WordShape {
  text: string;
  font: CaptionFont;
  sinhala: boolean;
  glyphs: Glyph[];
  width: number;
  /** Ink above and below the baseline. */
  asc: number;
  desc: number;
}

export interface PlacedWord {
  index: number;
  shape: WordShape;
  emphasis: 0 | 1 | 2;
  /** Gets the big treatment of the phrase's style. */
  isKey: boolean;
  line: number;
  size: number;
  /** Extra space between letters, px. */
  tracking: number;
  /** Extra vertical stretch at rest (tall poster letters). */
  stretchY: number;
  x: number;
  width: number;
  baseline: number;
  /** Ink box. */
  top: number;
  bottom: number;
  /** Moves that keep the visible part of the phrase centred while words arrive. */
  glides: Glide[];
}

/** Offset a word has until word `by` arrives. */
export interface Glide {
  by: number;
  dx: number;
  dy: number;
}

export interface PhraseLayout {
  words: PlacedWord[];
  lines: number;
  cx: number;
  cy: number;
  left: number;
  right: number;
  top: number;
  bottom: number;
  /** Resting tilt of the whole block, degrees. */
  tilt: number;
  /** Side of the avoided box the block stands on. */
  where: "below" | "above";
  /** First line is flush left beside the avoided box. */
  flush: boolean;
}

const MEASURE_PX = 200;
/** Outline thickness and extrusion depth as a share of font size. */
export const outlineOf = (size: number): number => 3 + size * 0.036;
export const depthOf = (size: number): number => 2 + size * 0.05;

const SINHALA_RE = /[\u0D80-\u0DFF]/;
const segmenter = new Intl.Segmenter("si", { granularity: "grapheme" });
/**
 * Letters as a reader sees them. Unicode splits Sinhala conjuncts after the
 * joiner (ක්‍ + ර), so those pieces are put back together.
 */
export const splitGraphemes = (text: string): string[] => {
  const out: string[] = [];
  for (const { segment } of segmenter.segment(text)) {
    const last = out.length - 1;
    if (last >= 0 && (out[last].endsWith("\u200D") || segment.startsWith("\u200D"))) out[last] += segment;
    else out.push(segment);
  }
  return out;
};

const advance = (text: string, font: CaptionFont): number =>
  (measureText({
    text,
    fontFamily: font.family,
    fontWeight: font.weight,
    fontSize: MEASURE_PX,
    letterSpacing: "0px",
    additionalStyles: { whiteSpace: "pre" },
  }).width * font.scale) / MEASURE_PX;

let canvas: CanvasRenderingContext2D | null = null;
const inkOf = (text: string, font: CaptionFont): { asc: number; desc: number } => {
  canvas ??= document.createElement("canvas").getContext("2d");
  if (!canvas) return { asc: 0.87, desc: 0 };
  canvas.font = `${font.weight} ${MEASURE_PX}px "${font.family}"`;
  const m = canvas.measureText(text);
  return {
    asc: (m.actualBoundingBoxAscent * font.scale) / MEASURE_PX,
    desc: Math.max(0, (m.actualBoundingBoxDescent * font.scale) / MEASURE_PX),
  };
};

const shapeCache = new Map<string, WordShape>();
export const shapeWord = (raw: string): WordShape => {
  const sinhala = SINHALA_RE.test(raw);
  const text = sinhala ? raw.trim() : raw.trim().toUpperCase();
  const hit = shapeCache.get(text);
  if (hit) return hit;
  const font = sinhala ? SINHALA_FONT : LATIN_FONT;
  let prefix = "";
  const glyphs = splitGraphemes(text).map((g) => {
    prefix += g;
    const w = advance(g, font);
    return { text: g, x: advance(prefix, font) - w, w };
  });
  const shape = { text, font, sinhala, glyphs, width: advance(text, font), ...inkOf(text, font) };
  shapeCache.set(text, shape);
  return shape;
};

/** Wanted font sizes. Key words grow with the normal words around them. */
const SIZE = { normal: 128, accent: 188, hero: 210 } as const;
/** Nothing should go below this. */
export const MIN_SIZE = 84;
/** Small lines next to a hero may use this, so the hero stays clearly bigger. */
const SMALL_WITH_HERO = 84;
const HERO_MAX = 300;

/** Widest a word gets while settling, relative to its resting size. Reserved by the fit. */
export const PEAK: Record<PlanPhrase["style"], number> = {
  pop: 1.09,
  slam: 1.08,
  cascade: 1.03,
  stack: 1.04,
  sweep: 1.05,
  behind: 1.03,
};
/** Slow push during the hold, also reserved by the fit. */
export const HOLD_PUSH = 0.022;

const TILT: Record<PlanPhrase["style"], number> = {
  pop: 0,
  slam: -2.2,
  cascade: 0,
  stack: -3,
  sweep: -1.6,
  behind: 0,
};

/** Padding of the accent box around a "sweep" word, share of font size. */
export const BOX_PAD = { x: 0.17, y: 0.13 } as const;

const CHEST_CENTRE = 1388;

type Sized = { index: number; shape: WordShape; emphasis: 0 | 1 | 2; isKey: boolean };

/** All ways to break n words into consecutive lines, as arrays of line lengths. */
const partitions = (n: number): number[][] => {
  if (n === 0) return [[]];
  const out: number[][] = [];
  for (let first = 1; first <= n; first++) {
    for (const rest of partitions(n - first)) out.push([first, ...rest]);
  }
  return out;
};

const gapOf = (a: number, b: number): number => 0.2 * Math.min(a, b) + 0.05 * Math.max(a, b) + 6;

/** Space before word i, including the room its own or its neighbour's box needs. */
const gapBefore = (line: Sized[], sizes: number[], i: number, boxed: boolean): number => {
  if (i === 0) return 0;
  const box = (j: number) => (boxed && line[j].isKey ? BOX_PAD.x * sizes[j] * 1.15 : 0);
  return gapOf(sizes[i - 1], sizes[i]) + box(i - 1) + box(i);
};

const lineWidth = (line: Sized[], sizes: number[], boxed = false): number =>
  line.reduce((sum, w, i) => sum + w.shape.width * sizes[i] + gapBefore(line, sizes, i, boxed), 0);

const lineAsc = (line: Sized[], sizes: number[]) => Math.max(...line.map((w, i) => w.shape.asc * sizes[i]));
const lineDesc = (line: Sized[], sizes: number[]) => Math.max(...line.map((w, i) => w.shape.desc * sizes[i]));
/** Clear space between two lines: outlines plus extrusion plus a little air. */
const leading = (above: number, below: number, tight = false): number =>
  tight
    ? depthOf(above) + 0.75 * (outlineOf(above) + outlineOf(below))
    : outlineOf(above) + depthOf(above) + outlineOf(below) + 5;

const blockHeight = (lines: Sized[][], sizes: number[][], boxed: boolean, tight = false): number =>
  lines.reduce((h, line, i) => {
    const pad = boxed && line.some((w) => w.isKey) ? 2 * BOX_PAD.y * Math.max(...sizes[i]) : 0;
    const lead = i ? leading(Math.max(...sizes[i - 1]), Math.max(...sizes[i]), tight) : 0;
    return h + lead + pad + lineAsc(line, sizes[i]) + lineDesc(line, sizes[i]);
  }, 0);

const cut = (words: Sized[], shape: number[]): Sized[][] => {
  let at = 0;
  return shape.map((n) => words.slice(at, (at += n)));
};

const pickKeys = (phrase: PlanPhrase): boolean[] => {
  const top = Math.max(...phrase.words.map((w) => w.emphasis));
  if (top > 0) return phrase.words.map((w) => w.emphasis === top);
  // Nothing marked: styles built around one word still need a lead word.
  if (phrase.style === "pop" || phrase.style === "cascade") return phrase.words.map(() => false);
  const longest = phrase.words.reduce(
    (best, w, i) => (w.text.length > phrase.words[best].text.length ? i : best),
    0,
  );
  return phrase.words.map((_, i) => i === longest);
};

type Kind = "hero" | "accent" | "normal";

interface Candidate {
  lines: Sized[][];
  sizes: number[][];
  /** Height of the lines that need the free band. */
  height: number;
  /** First line stands beside the avoided box, flush with the left edge of the hero line. */
  flush: boolean;
  tilt: number;
  band: { top: number; bottom: number; where: "below" | "above" };
  score: number;
}

export const layoutPhrase = (phrase: PlanPhrase, plan: EditPlan): PhraseLayout => {
  const { safe, video } = plan;
  const { style } = phrase;
  const keys = pickKeys(phrase);
  const words: Sized[] = phrase.words.map((w, index) => ({
    index,
    shape: shapeWord(w.text),
    emphasis: w.emphasis,
    isKey: keys[index],
  }));
  const boxed = style === "sweep";
  // Three lines or more pull together, so the key line keeps its size.
  const isTight = (count: number) => style === "stack" || count > 2;
  const isHero = (w: Sized) => w.isKey && (w.emphasis === 2 || (w.emphasis === 0 && style !== "pop"));
  const kindOf = (l: Sized[]): Kind => (l.some(isHero) ? "hero" : l.some((w) => w.isKey || w.emphasis > 0) ? "accent" : "normal");

  /* Room ------------------------------------------------------------------ */
  const safeL = safe.left;
  const safeR = video.width - safe.right;
  // A slam dips a little below its resting place on impact.
  const floor = video.height - (phrase.safeBottom ?? safe.bottom) - (style === "slam" ? 13 : 8);
  const avoid = (plan.avoid ?? []).map((b) => sweptBox(plan, b, phrase));
  const sinOf = (tilt: number) => Math.abs(Math.sin((tilt * Math.PI) / 180));
  const push = 1 + HOLD_PUSH;
  const tiltPad = sinOf(TILT[style]) * 250;

  /** Factor a whole line grows by when its widest word overshoots. */
  const lineGrowth = (line: Sized[], sizes: number[]): number => {
    const widest = Math.max(...line.map((w, i) => w.shape.width * sizes[i]));
    return push * (1 + (PEAK[style] - 1) * (widest / lineWidth(line, sizes, boxed)));
  };
  const boxPad = (line: Sized[], sizes: number[]): number =>
    boxed && line.some((w) => w.isKey) ? 2 * BOX_PAD.x * Math.max(...sizes) : 0;
  /** Largest unit u so that sizes u * ratio stay inside the safe width. */
  const fitUnit = (line: Sized[], ratio: number[]): number => {
    const at100 = ratio.map((r) => r * 100);
    const edge = 2 * outlineOf(160);
    const per = (lineWidth(line, at100, boxed) + boxPad(line, at100)) / 100;
    return ((safeR - safeL - tiltPad) / lineGrowth(line, at100) - edge) / per;
  };
  /** Height kept free around the ink: outline above, outline and side below, push and tilt. */
  const inkHeight = (band: { top: number; bottom: number }, blockW: number, sin: number, big: number): number =>
    (band.bottom - band.top - sin * blockW * 0.8) / push - 2 * outlineOf(big) - depthOf(big) - 4;

  /* Candidates ------------------------------------------------------------- */
  const n = words.length;
  let shapes = n <= 7 ? partitions(n).filter((p) => p.length <= 4) : [];
  if (shapes.length === 0) {
    const per = Math.ceil(n / 4);
    const shape: number[] = [];
    for (let left = n; left > 0; left -= per) shape.push(Math.min(per, left));
    shapes = [shape];
  }
  const all = bandsFor(plan, phrase, avoid, floor);
  // "lower" asks for the strip under the logo, even if another one has more room.
  const under = all.filter((b) => b.where === "below");
  const bands = phrase.anchor === "lower" && under.length ? under : all;
  const candidates: Candidate[] = [];

  for (const shape of shapes) {
    const lines = cut(words, shape);
    const kinds = lines.map(kindOf);
    const heroLine = kinds.indexOf("hero");
    const ratios = lines.map((line) => {
      const alone = line.every((w) => kindOf([w]) === kindOf(line));
      return line.map((w) => {
        const k = alone ? 1 : isHero(w) ? 1.5 : w.isKey || w.emphasis > 0 ? 1.4 : 1;
        return k;
      });
    });
    const limit = lines.map((l, i) => fitUnit(l, ratios[i]));
    const tight = isTight(lines.length);
    const smallest = heroLine >= 0 ? SMALL_WITH_HERO : MIN_SIZE;

    // A strong tilt costs height; where room is short a slight one does.
    for (const [band, tilt] of bands.flatMap((b) => (TILT[style] ? [1, 0.35] : [1]).map((k) => [b, TILT[style] * k] as const))) {
      const sin = sinOf(tilt);
      for (const flush of heroLine === 1 && avoid.length && band.where === "below" ? [false, true] : [false]) {
        for (const small of [148, 138, 128, 118, 108, 98, 90, smallest]) {
          const sizesAt = (key: number) =>
            lines.map((_, i) => {
              const alone = ratios[i].every((r) => r === ratios[i][0]);
              const want = kinds[i] === "normal" || !alone ? small : kinds[i] === "accent" ? Math.min(key, SIZE.accent * 1.2) : key;
              const u = Math.min(want, limit[i]);
              return ratios[i].map((r) => r * u);
            });
          const measured = (sizes: number[][]) => {
            const from = flush ? 1 : 0;
            return blockHeight(lines.slice(from), sizes.slice(from), boxed, tight);
          };
          const blockW = (sizes: number[][]) => Math.max(...lines.map((l, i) => lineWidth(l, sizes[i], boxed)));
          let key: number = kinds.includes("hero") ? HERO_MAX : SIZE.accent * 1.2;
          let sizes = sizesAt(key);
          while (key > small && measured(sizes) > inkHeight(band, blockW(sizes), sin, Math.max(...sizes.flat()))) {
            key -= 3;
            sizes = sizesAt(key);
          }
          const room = inkHeight(band, blockW(sizes), sin, Math.max(...sizes.flat()));
          const h = measured(sizes);
          if (h > room) {
            if (room <= 0) continue;
            sizes = sizes.map((l) => l.map((s) => (s * room) / h));
          }
          // In a low strip the contrast inside a line gives way before legibility does.
          sizes = sizes.map((l, i) => {
            const floorSize = Math.min(MIN_SIZE, Math.max(...l));
            const raised = l.map((s) => Math.max(s, floorSize));
            return lineWidth(lines[i], raised, boxed) + boxPad(lines[i], raised) <= limit[i] * (lineWidth(lines[i], ratios[i].map((r) => r * 100), boxed) / 100)
              ? raised
              : l;
          });

          if (flush) {
            // The small first line has to fit between the safe edge and the avoided box.
            const w0 = lineWidth(lines[0], sizes[0]);
            const heroLeft = (safeL + safeR) / 2 - (lineWidth(lines[1], sizes[1], boxed) + boxPad(lines[1], sizes[1])) / 2;
            if (kinds[0] !== "normal" || heroLeft + w0 + outlineOf(sizes[0][0]) + 16 > Math.min(...avoid.map((a) => a.left))) continue;
          }

          /* Score: 1 = every word at its wanted size. */
          let got = 0;
          let weight = 0;
          let penalty = 0;
          lines.forEach((line, i) =>
            line.forEach((w, j) => {
              const kind = isHero(w) ? "hero" : w.isKey || w.emphasis > 0 ? "accent" : "normal";
              const size = sizes[i][j];
              const wt = kind === "hero" ? 3 : kind === "accent" ? 1.3 : 1;
              got += wt * Math.min(kind === "hero" ? 1.3 : 1.12, size / SIZE[kind]);
              weight += wt;
              penalty += Math.max(0, MIN_SIZE - 0.5 - size) / 30;
            }),
          );
          const heroSizes = lines.flatMap((l, i) => l.map((w, j) => (isHero(w) ? sizes[i][j] : 0))).filter(Boolean);
          const otherSizes = lines.flatMap((l, i) => l.map((w, j) => (isHero(w) ? 0 : sizes[i][j]))).filter(Boolean);
          if (heroSizes.length && otherSizes.length) {
            penalty += 0.8 * Math.max(0, 1.5 - Math.min(...heroSizes) / Math.max(...otherSizes));
          }
          lines.forEach((line, i) => {
            // Heroes stand alone, and neighbouring heroes stay together.
            // Only where height is scarce may a small word follow a hero that stays far bigger.
            if (kinds[i] === "hero" && !line.every(isHero)) {
              const heroMin = Math.min(...line.map((w, j) => (isHero(w) ? sizes[i][j] : Infinity)));
              const restMax = Math.max(...line.map((w, j) => (isHero(w) ? 0 : sizes[i][j])));
              penalty += isHero(line[0]) && heroMin >= 1.45 * restMax ? 0.5 : 0.9;
            }
            if (kinds[i] === "accent" && line.length > 1 && !line.every((w) => w.isKey || w.emphasis > 0)) penalty += 0.05;
            if (i && kinds[i] === "hero" && kinds[i - 1] === "hero") penalty += 0.35;
          });
          penalty += 0.035 * (lines.length - 1) + (band.where === "above" ? 0.16 : 0) + (flush ? 0.06 : 0) + (tilt === TILT[style] ? 0 : 0.04);
          candidates.push({ lines, sizes, height: measured(sizes), flush, tilt, band, score: got / weight - penalty });
        }
      }
    }
  }
  const best = candidates.reduce((x, y) => (y.score > x.score ? y : x));

  /* Position --------------------------------------------------------------- */
  const { lines, sizes, band, flush, tilt } = best;
  const tight = isTight(lines.length);
  const sin = sinOf(tilt);
  const edgeOf = (i: number) => outlineOf(Math.max(...sizes[i]));
  const widths = lines.map((l, i) => lineWidth(l, sizes[i], boxed));
  const halfOf = (i: number) => ((widths[i] + boxPad(lines[i], sizes[i])) / 2 + edgeOf(i)) * lineGrowth(lines[i], sizes[i]);
  const half = Math.max(...lines.map((_, i) => halfOf(i))) + tiltPad / 2;
  const middle = (safeL + safeR) / 2;
  const cx = flush ? middle : Math.min(Math.max(video.width / 2, safeL + half), Math.max(safeR - half, middle));
  const slack = (sin * Math.max(...widths) * 0.8) / 2;
  const last = lines.length - 1;
  const up = (best.height / 2) * push + edgeOf(flush ? 1 : 0) + slack;
  const down = (best.height / 2) * push + edgeOf(last) + depthOf(Math.max(...sizes[last])) + slack;
  const want = band.where === "above" ? band.bottom - down : phrase.anchor === "lower" ? CHEST_CENTRE + 40 : CHEST_CENTRE;
  const cy = Math.max(Math.min(want, band.bottom - down), band.top + up);

  const heroIndex = flush ? 1 : -1;
  const placed: PlacedWord[] = [];
  let y = cy - best.height / 2;
  if (flush) {
    y -= leading(Math.max(...sizes[0]), Math.max(...sizes[1]), tight) + lineAsc(lines[0], sizes[0]) + lineDesc(lines[0], sizes[0]);
  }
  const top = y;
  lines.forEach((line, li) => {
    const own = sizes[li];
    const big = Math.max(...own);
    if (li) y += leading(Math.max(...sizes[li - 1]), big, tight);
    const pad = boxed && line.some((w) => w.isKey) ? BOX_PAD.y * big : 0;
    y += pad;
    const baseline = y + lineAsc(line, own);
    const lineMid =
      flush && li < heroIndex
        ? cx - widths[heroIndex] / 2 + widths[li] / 2
        : flush && li > heroIndex
          ? cx + widths[heroIndex] / 2 - widths[li] / 2
          : cx;
    let x = lineMid - widths[li] / 2;
    const row = line.map((w, i): PlacedWord => {
      x += gapBefore(line, own, i, boxed);
      const width = w.shape.width * own[i];
      const word: PlacedWord = {
        ...w,
        line: li,
        size: own[i],
        tracking: 0,
        stretchY: 1,
        x,
        width,
        baseline,
        top: baseline - w.shape.asc * own[i],
        bottom: baseline + w.shape.desc * own[i],
        glides: [],
      };
      x += width;
      return word;
    });
    // While a line is incomplete, its visible part stands in the middle.
    const reach = (k: number) => row[k].x + row[k].width + (boxed && row[k].isKey ? BOX_PAD.x * row[k].size : 0);
    const start = row[0].x - (boxed && row[0].isKey ? BOX_PAD.x * row[0].size : 0);
    const centred = (k: number) => cx - (start + reach(k)) / 2;
    for (let j = 1; j < row.length; j++) {
      const dx = centred(j - 1) - centred(j);
      for (let i = 0; i < j; i++) row[i].glides.push({ by: row[j].index, dx, dy: 0 });
    }
    placed.push(...row);
    y = baseline + lineDesc(line, own) + pad;
  });

  if (flush) {
    // The opening word waits in the middle and is pushed aside by the hero.
    const hero = placed.filter((w) => w.line === heroIndex);
    const first = placed.filter((w) => w.line === 0);
    const heroMid = (hero[0].top + hero[0].bottom) / 2;
    const dx = cx - (first[0].x + first[first.length - 1].x + first[first.length - 1].width) / 2;
    const dy = heroMid - (first[0].top + first[0].bottom) / 2;
    first.forEach((w) => w.glides.push({ by: hero[0].index, dx, dy }));
    // Later it stays on the left edge of the hero line while that line fills up,
    // as far as the avoided box allows.
    const lastWord = first[first.length - 1];
    let free = Math.min(...avoid.map((a) => a.left)) - 16 - outlineOf(lastWord.size) - lastWord.x - lastWord.width;
    for (const g of [...hero[0].glides].reverse()) {
      const step = Math.max(0, Math.min(g.dx, free));
      free -= step;
      first.forEach((w) => w.glides.push({ by: g.by, dx: step, dy: 0 }));
    }
    const carried = first[0].glides.filter((g) => g.by !== hero[0].index).reduce((s, g) => s + g.dx, 0);
    first.forEach((w) => {
      const own = w.glides.find((g) => g.by === hero[0].index);
      if (own) own.dx -= carried;
    });
  }

  return {
    words: placed,
    lines: lines.length,
    cx,
    cy,
    left: cx - Math.max(...widths) / 2,
    right: cx + Math.max(...widths) / 2,
    top,
    bottom: cy + best.height / 2,
    tilt,
    where: band.where,
    flush,
  };
};

/** Visible part of the picture, in footage pixels, for the whole phrase (camera zoom included). */
export interface View {
  left: number;
  right: number;
  top: number;
}

/**
 * Giant word behind the head. It sits high enough that the upper part of every
 * letter clears the hair, and long words are stretched tall to keep their mass.
 */
export const layoutBehind = (phrase: PlanPhrase, plan: EditPlan, view: View): PhraseLayout => {
  const keys = pickKeys(phrase);
  const words: Sized[] = phrase.words.map((w, index) => ({
    index,
    shape: shapeWord(w.text),
    emphasis: w.emphasis,
    isKey: keys[index],
  }));
  const margin = 44;
  const left = view.left + margin;
  const right = view.right - margin;
  const growth = PEAK.behind * (1 + HOLD_PUSH);
  const maxW = (right - left) / growth;
  const cx = (left + right) / 2;
  const hairTop = plan.faceBox.y;
  const small = words.filter((w) => !w.isKey);
  const big = words.filter((w) => w.isKey);

  const placed: PlacedWord[] = [];
  let top = view.top + (small.length ? 34 : 52);

  if (small.length) {
    const want = small.map((w) => 62);
    const k = Math.min(1, maxW / lineWidth(small, want));
    const sizes = want.map((s) => s * k);
    const baseline = top + lineAsc(small, sizes);
    let x = cx - lineWidth(small, sizes) / 2;
    small.forEach((w, i) => {
      if (i) x += gapOf(sizes[i - 1], sizes[i]);
      const width = w.shape.width * sizes[i];
      placed.push({
        ...w, line: 0, size: sizes[i], tracking: 0, stretchY: 1, glides: [], x, width, baseline,
        top: baseline - w.shape.asc * sizes[i], bottom: baseline + w.shape.desc * sizes[i],
      });
      x += width;
    });
    top = baseline + lineDesc(small, sizes) + 20;
  }

  const n = big.reduce((s, w) => s + w.shape.glyphs.length, 0);
  const em = big.reduce((s, w, i) => s + w.shape.width + (i ? 0.25 : 0), 0);
  const asc = Math.max(...big.map((w) => w.shape.asc));
  // 45-60% of the letter height stays above the hairline.
  const capH = Math.min(330, Math.max(280, (hairTop - top) * 2));
  const size = Math.min(capH / asc, maxW / em);
  // Short words spread out sideways, long ones grow upward.
  const tracking = n > 1 ? Math.min(size * 0.16, Math.max(0, (maxW - em * size) / (n - 1))) : 0;
  const stretchY = Math.min(1.45, Math.max(1, capH / (asc * size)));
  const baseline = top + asc * size * stretchY;
  const total = em * size + tracking * (n - 1);
  let x = cx - total / 2;
  big.forEach((w, i) => {
    if (i) x += 0.25 * size;
    const width = w.shape.width * size + tracking * (w.shape.glyphs.length - 1);
    placed.push({
      ...w, line: small.length ? 1 : 0, size, tracking, stretchY, glides: [], x, width, baseline,
      top: baseline - w.shape.asc * size * stretchY, bottom: baseline + w.shape.desc * size * stretchY,
    });
    x += width + tracking;
  });
  placed.sort((a, b) => a.index - b.index);
  return {
    words: placed, lines: small.length ? 2 : 1, cx, cy: (view.top + 52 + baseline) / 2,
    left: cx - total / 2, right: cx + total / 2, top: view.top + 52, bottom: baseline, tilt: 0, where: "above", flush: false,
  };
};
