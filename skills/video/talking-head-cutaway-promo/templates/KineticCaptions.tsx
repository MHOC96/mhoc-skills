import React from "react";
import { loadFont } from "@remotion/google-fonts/Poppins";
import {
  AbsoluteFill,
  Easing,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

/** Rendering waits until the font has arrived. Needs internet. Poppins is SIL OFL 1.1. */
const poppins = loadFont("normal", { weights: ["800"], subsets: ["latin", "latin-ext"] });

export interface PlannedWord {
  index: number;
  word: string;
  start: number;
  end: number;
  highlight: boolean;
  goldSpanId: number | null;
}

export interface PlannedPhrase {
  id: string;
  text: string;
  displayStart: number;
  displayEnd: number;
  displayDurationSec: number;
  charCount: number;
  hasGoldHighlight: boolean;
  words: PlannedWord[];
}

export interface HeroSizing {
  heroPx: number;
  siblingPx: number;
  gap: number;
  paddingBottomExtra: number;
}

export interface KineticCaptionsProps {
  phrases: PlannedPhrase[];
  activeSceneId: string;
  isCutawayActive?: boolean;
  fontFamily?: string;
  safeBottom?: number;
  baseColor?: string;
  upcomingColor?: string;
  highlightColor?: string;
  /** Optional Tier 3 hero span IDs elevated onto the speaker's chest. */
  heroSpanIds?: number[];
  /** Optional hero span IDs that receive an animated underline sweep. */
  underlineSpanIds?: number[];
  /** Optional hero span IDs that settle from a subtle -2deg -> 0deg tilt. */
  tiltSpanIds?: number[];
  /** Optional per-span sizing overrides (falls back to DEFAULT_HERO_SIZING). */
  heroSizingById?: Record<number, HeroSizing>;
}

const TIER2_POP_SPRING = { damping: 12, stiffness: 320, mass: 0.72 } as const;
const TIER3_POP_SPRING = { damping: 10, stiffness: 330, mass: 0.7 } as const;

const DEFAULT_HERO_SIZING: HeroSizing = {
  heroPx: 82,
  siblingPx: 50,
  gap: 22,
  paddingBottomExtra: 96,
};

const BASE_SHADOW =
  "0 2px 10px rgba(0, 0, 0, 0.85), 0 4px 24px rgba(0, 0, 0, 0.72), 0 0 4px rgba(0, 0, 0, 0.55)";
const GOLD_BLOOM_TIER2 =
  "0 0 26px rgba(253, 224, 71, 0.40), 0 2px 10px rgba(0, 0, 0, 0.88), 0 4px 24px rgba(0, 0, 0, 0.76), 0 0 4px rgba(0, 0, 0, 0.60)";
const GOLD_BLOOM_TIER3 =
  "0 0 32px rgba(253, 224, 71, 0.46), 0 3px 12px rgba(0, 0, 0, 0.90), 0 6px 28px rgba(0, 0, 0, 0.80), 0 0 5px rgba(0, 0, 0, 0.65)";

type CaptionTier = 1 | 2 | 3;

/**
 * 3-tier dynamic kinetic vertical-reel subtitles:
 * - Auto-suppressed during full-screen cutaways (`isCutawayActive`) and `"outro"`.
 * - Frame-0 visibility on phrase index 0 (instant opacity 1).
 * - Anti-strobe: phrases < 0.40s skip fade/slide animation.
 * - Tier 1: calm lower-third baseline (52-60px).
 * - Tier 2: lifted +22px, seek-safe spring pop (0.90 -> 1.10) with neighbor-aware margins.
 * - Tier 3: elevated hero breakouts (76-86px, single-line safe, optional tilt/underline).
 */
export const KineticCaptions: React.FC<KineticCaptionsProps> = ({
  phrases,
  activeSceneId,
  isCutawayActive = false,
  fontFamily = `${poppins.fontFamily}, sans-serif`,
  safeBottom = 315,
  baseColor = "#FAF9F5",
  upcomingColor = "rgba(250, 249, 245, 0.68)",
  highlightColor = "#FDE047",
  heroSpanIds = [],
  underlineSpanIds = [],
  tiltSpanIds = [],
  heroSizingById = {},
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const timeSec = frame / fps;

  if (activeSceneId === "outro" || isCutawayActive || phrases.length === 0) {
    return null;
  }

  const heroSet = new Set(heroSpanIds);
  const underlineSet = new Set(underlineSpanIds);
  const tiltSet = new Set(tiltSpanIds);

  const activeIdx = phrases.findIndex((p, idx) => {
    const startWindow = idx === 0 ? 0 : p.displayStart - 0.04;
    return timeSec >= startWindow && timeSec <= p.displayEnd;
  });
  if (activeIdx < 0) return null;

  const activePhrase = phrases[activeIdx];
  const heroWord = activePhrase.words.find(
    (w) => w.goldSpanId !== null && heroSet.has(w.goldSpanId),
  );
  const tier: CaptionTier = heroWord
    ? 3
    : activePhrase.hasGoldHighlight
      ? 2
      : 1;
  const heroSpanId = heroWord?.goldSpanId ?? null;

  const isOpeningHook = activeIdx === 0;
  const isShortPhrase = activePhrase.displayDurationSec < 0.4;

  const enterStartFrame = isOpeningHook
    ? 0
    : Math.round((activePhrase.displayStart - 0.04) * fps);
  const enterLocalFrame = Math.max(0, frame - enterStartFrame);

  const settleProgress =
    isOpeningHook || isShortPhrase
      ? 1
      : interpolate(enterLocalFrame, [0, 4], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        });

  const baseFontSize =
    activePhrase.charCount >= 24
      ? 52
      : activePhrase.charCount >= 18
        ? 56
        : activePhrase.charCount <= 11
          ? 60
          : 58;

  const heroSizing =
    heroSpanId !== null
      ? heroSizingById[heroSpanId] ?? DEFAULT_HERO_SIZING
      : null;

  const paddingBottom =
    tier === 3 && heroSizing
      ? safeBottom + heroSizing.paddingBottomExtra
      : tier === 2
        ? safeBottom + 28
        : safeBottom + 6;

  const goldWords = activePhrase.words.filter((w) => w.highlight);
  const firstGoldStartSec =
    goldWords.length > 0 ? goldWords[0].start : activePhrase.displayStart;
  const firstGoldStartFrame = Math.round(firstGoldStartSec * fps);

  const siblingEmphasisProgress =
    tier === 1 || frame < firstGoldStartFrame
      ? 0
      : interpolate(frame - firstGoldStartFrame, [0, 4], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        });

  const renderWord = (
    wordObj: PlannedWord,
    isHeroWord: boolean,
    wordIdx: number,
  ) => {
    const isUpcoming = !isOpeningHook && timeSec < wordObj.start - 0.03;
    const isGoldActive = wordObj.highlight && !isUpcoming;
    const prevWord = wordIdx > 0 ? activePhrase.words[wordIdx - 1] : null;
    const nextWord =
      wordIdx < activePhrase.words.length - 1
        ? activePhrase.words[wordIdx + 1]
        : null;

    if (tier === 3 && heroSizing && isHeroWord) {
      const popStartFrame = Math.round(wordObj.start * fps);
      const popActive = frame >= popStartFrame;
      const popSpring = popActive
        ? spring({
            frame: Math.max(0, frame - popStartFrame),
            fps,
            config: TIER3_POP_SPRING,
          })
        : 0;
      const scale = popActive ? 0.82 + (1.04 - 0.82) * popSpring : 0.82;
      const tiltDeg =
        heroSpanId !== null && tiltSet.has(heroSpanId) && popActive
          ? interpolate(popSpring, [0, 1], [-2, 0], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            })
          : 0;

      return (
        <span
          key={`${activePhrase.id}-${wordObj.index}`}
          style={{
            display: "inline-block",
            fontFamily,
            fontWeight: 800,
            fontSize: heroSizing.heroPx,
            lineHeight: 1.02,
            letterSpacing: "-0.035em",
            color: isGoldActive ? highlightColor : upcomingColor,
            textShadow: isGoldActive ? GOLD_BLOOM_TIER3 : BASE_SHADOW,
            transformOrigin: "center bottom",
            transform:
              tiltDeg !== 0
                ? `scale(${scale.toFixed(4)}) rotate(${tiltDeg.toFixed(3)}deg)`
                : `scale(${scale.toFixed(4)})`,
            whiteSpace: "nowrap",
          }}
        >
          {wordObj.word}
        </span>
      );
    }

    if (tier === 2 && wordObj.highlight) {
      const popStartFrame = Math.round(wordObj.start * fps);
      const popActive = frame >= popStartFrame;
      const popSpring = popActive
        ? spring({
            frame: Math.max(0, frame - popStartFrame),
            fps,
            config: TIER2_POP_SPRING,
          })
        : 0;
      const scale = popActive ? 0.9 + (1.1 - 0.9) * popSpring : 0.9;
      // Optical neighbor-aware horizontal margins prevent overshoot collisions.
      const marginLeft = prevWord ? (prevWord.highlight ? 6 : 14) : 0;
      const marginRight = nextWord ? (nextWord.highlight ? 6 : 14) : 0;

      return (
        <span
          key={`${activePhrase.id}-${wordObj.index}`}
          style={{
            display: "inline-block",
            fontFamily,
            fontWeight: 800,
            fontSize: baseFontSize,
            lineHeight: 1.06,
            letterSpacing: "-0.03em",
            color: isGoldActive ? highlightColor : upcomingColor,
            textShadow: isGoldActive ? GOLD_BLOOM_TIER2 : BASE_SHADOW,
            transformOrigin: "center bottom",
            transform: `scale(${scale.toFixed(4)})`,
            marginLeft,
            marginRight,
          }}
        >
          {wordObj.word}
        </span>
      );
    }

    const sibOpacity =
      tier === 1
        ? 1
        : interpolate(siblingEmphasisProgress, [0, 1], [1, 0.82], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
    const sibScale =
      tier === 2
        ? interpolate(siblingEmphasisProgress, [0, 1], [1, 0.93], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          })
        : 1;

    return (
      <span
        key={`${activePhrase.id}-${wordObj.index}`}
        style={{
          display: "inline-block",
          fontFamily,
          fontWeight: 800,
          fontSize:
            tier === 3 && heroSizing ? heroSizing.siblingPx : baseFontSize,
          lineHeight: 1.08,
          letterSpacing: "-0.03em",
          color: isUpcoming ? upcomingColor : baseColor,
          opacity: sibOpacity,
          textShadow: BASE_SHADOW,
          transformOrigin: "center bottom",
          transform: sibScale !== 1 ? `scale(${sibScale.toFixed(4)})` : undefined,
          whiteSpace: tier === 3 ? "nowrap" : undefined,
        }}
      >
        {wordObj.word}
      </span>
    );
  };

  const renderTier3Children = () => {
    const nodes: React.ReactNode[] = [];
    const words = activePhrase.words;
    let i = 0;

    while (i < words.length) {
      const w = words[i];
      if (w.goldSpanId !== null && w.goldSpanId === heroSpanId) {
        const spanStartIdx = i;
        const spanItems: Array<{ word: PlannedWord; idx: number }> = [];
        while (i < words.length && words[i].goldSpanId === heroSpanId) {
          spanItems.push({ word: words[i], idx: i });
          i += 1;
        }
        const spanStartFrame = Math.round(spanItems[0].word.start * fps);
        const hasUnderline = heroSpanId !== null && underlineSet.has(heroSpanId);
        const underlineProgress = hasUnderline
          ? interpolate(frame, [spanStartFrame, spanStartFrame + 16], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              easing: Easing.out(Easing.exp),
            })
          : 0;

        nodes.push(
          <span
            key={`${activePhrase.id}-hero-${heroSpanId}`}
            style={{
              position: "relative",
              display: "inline-flex",
              alignItems: "baseline",
              columnGap: heroSizing?.gap ?? 22,
              marginLeft: spanStartIdx > 0 ? 14 : 0,
              marginRight: i < words.length ? 12 : 0,
              whiteSpace: "nowrap",
            }}
          >
            {spanItems.map(({ word: sw, idx }) => renderWord(sw, true, idx))}
            {hasUnderline && (
              <span
                aria-hidden
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  bottom: -6,
                  height: 4,
                  borderRadius: 2,
                  backgroundColor: highlightColor,
                  boxShadow: "0 0 12px rgba(253, 224, 71, 0.55)",
                  transformOrigin: "left center",
                  transform: `scaleX(${underlineProgress.toFixed(4)})`,
                }}
              />
            )}
          </span>,
        );
      } else {
        nodes.push(renderWord(w, false, i));
        i += 1;
      }
    }

    return nodes;
  };

  return (
    <AbsoluteFill
      style={{
        justifyContent: "flex-end",
        alignItems: "center",
        paddingBottom,
        pointerEvents: "none",
      }}
    >
      <div
        data-caption-tier={tier}
        data-caption-id={activePhrase.id}
        style={{
          display: "flex",
          flexWrap: tier === 3 ? "nowrap" : "wrap",
          justifyContent: "center",
          alignItems: "baseline",
          columnGap: tier === 3 && heroSizing ? heroSizing.gap : 14,
          rowGap: 4,
          maxWidth: tier === 3 ? 920 : tier === 2 ? 860 : 820,
          textAlign: "center",
          opacity: settleProgress,
          transform: `translateY(${((1 - settleProgress) * 9).toFixed(2)}px)`,
        }}
      >
        {tier === 3
          ? renderTier3Children()
          : activePhrase.words.map((wordObj, idx) =>
              renderWord(wordObj, false, idx),
            )}
      </div>
    </AbsoluteFill>
  );
};
