# Cutaway Promo: Motion, Visual System & 3-Tier Captions

Visual, animation, camera and subtitle specifications for the **`cutaway-promo` mode** (`1080x1920 @ 30fps`).

> For animated subtitles on footage that stays on screen, use [subtitles-fx.md](./subtitles-fx.md). Its captions, camera and transitions are a separate system: do not combine `KineticCaptions` with `PunchCaptions`, or `TransitionFx` with the starter's `TransitionLayer`.

---

## 1. Two-Surface Tactile Color System

Keep the entire reel cohesive on two tactile surfaces (implemented in [CutawayKit.tsx](../templates/CutawayKit.tsx)):

### Warm Paper (`#F5F3EE`)
- Base background: `#F5F3EE` (speaker-shot base studio cyclorama can use a slightly warmer matte `#EFEDE7` backed by a dithered paper PNG).
- Top-center studio key glow: `radial-gradient(ellipse 88% 58% at 50% 18%, rgba(255,255,255,0.45) 0%, rgba(255,255,255,0) 72%)`.
- Soft perimeter vignette: `rgba(15,23,42,0.06)` at outer edge.
- Paper grain (`grain.png`): `opacity: 0.04`, `mixBlendMode: "multiply"` (`0.03` on the minimal brand outro).
- Core accents: deep ink `#0F172A`, primary brand blue `#2563EB`, success emerald `#10B981`, gold punctuation `#EAB308`.

### Deep Obsidian (`#0B0F17`)
- Base background: `#0B0F17`.
- Soft upper-center atmospheric key glow (`50% 34%`, max `13%` opacity):
  - `navy`: `rgba(37,99,235,0.13)`
  - `gold`: `rgba(234,179,8,0.11)`
  - `emerald`: `rgba(16,185,129,0.12)`
  - `neutral`: `rgba(226,232,240,0.09)`
- Edge vignette: `rgba(2,4,8,0.62)` at outer edge.
- Film grain (`grain.png`): `opacity: 0.05`, `mixBlendMode: "screen"`.
- Core accents: crisp white `#FAF9F5`, punch gold `#FDE047`, muted slate `#64748B`.

---

## 2. Dimensional Motion Primitives (`CutawayKit.tsx`)

- **Easings:**
  - `EASE_KEYNOTE = Easing.bezier(0.22, 1, 0.36, 1)` (smooth confident settle)
  - `EASE_SNAP = Easing.bezier(0.16, 1, 0.3, 1)` (decisive whip/reveal)
- **Springs:**
  - `SPRING_TACTILE = { damping: 16, stiffness: 260, mass: 0.85 }` (discs, cards, headlines)
  - `SPRING_HEAVY = { damping: 20, stiffness: 210, mass: 1.0 }` (phones, podium bars, stamps)
- **`TransitionShell`:**
  - `enterType?: "wipe_up" | "wipe_left" | "scale_in"`
  - 7-frame directional clip/scale entry + 5-frame exit
  - Continuous gentle camera drift `1.00 -> 1.032` so no cutaway frame is completely static
- **`MaskedHeadline`:**
  - `overflow: "hidden"` baseline clip reveal using `translateY` + `offsetPx`
  - Callers stagger consecutive lines by `3-4` frames via separate progress values
- **`SheenSweep`:**
  - One-shot angled specular sweep clipped by `overflow: "hidden"` and `borderRadius` inside rounded cards, medallions, and phone screens
  - **Custom SVG silhouettes:** Never place an unclipped `SheenSweep` behind a vector shape. Clip closed silhouettes (such as a shield) using SVG `<clipPath>`, and clip line/loop marks (such as an infinity ribbon) using a traveling `strokeDasharray` highlight along the same `<path>`.

---

## 3. Single Source of Truth (`cutaways.ts`)

Use [cutaways.ts](../templates/cutaways.ts) as the sole timing table driving both:
1. `<CutawayStage />` (mounts only the active cutaway above `<SpeakerCutout />`)
2. `<KineticCaptions isCutawayActive={...} />` (automatically returns `null` when inside any segment)

Guidelines:
- Keep cutaways between **`1.7s` and `4.9s`**.
- Align `startSec` / `endSec` strictly to spoken word timestamps and SFX hits.
- Use **zero-gap back-to-back handoffs** (`segA.endSec === segB.startSec`) when chaining two related cutaways, and clean speaker gaps (`1.1-5.0s`) everywhere else.
- Target roughly **50-55%** cutaway time, **40-50%** clean speaker shots, and **`3.5-4.5s`** minimal brand outro.

---

## 4. Strict Real-Asset Phone Clipping (Chromium / Remotion)

Rounded `overflow: hidden` alone leaks transformed child images during headless Chromium rendering. Apply all 6 guards on the inner screen mask container:

```tsx
{
  overflow: "hidden",
  isolation: "isolate",
  contain: "paint",
  clipPath: "inset(0 round 36px)", // match inner bezel radius (e.g., 30px or 36px)
  zIndex: 2,
  transform: "translateZ(0)",
}
```

### Safe Vertical Scroll Math
For a tall screenshot (`imgW x imgH`) scrolling inside a phone viewport (`viewW x viewH`):
```ts
const scaledHeight = viewW * (imgH / imgW);
const maxSafeShiftY = -(scaledHeight - viewH);
// Example: 1080x6400 inside 452x822 -> scaledHeight = 2678.5px, maxSafeShiftY = -1856.5px.
// Clamping to -1520px retains a 336.5px bottom buffer (zero blank edge).
```
Always keep at least `150px` of bottom buffer (more when convenient) so rounded bottom corners never expose background canvas.

---

## 5. Speaker Framing & Micro-Exposure Dip

- **Camera grammar:** Use a small set of calm `inOutCubic` scale segments (typically `6-10` segments across a `60-90s` reel) with `transformOrigin: "70% 100%"` (or adjusted to keep the crown around upper-middle third and hands inside frame).
- **Jump-cut concealment:** Mask every timeline jump cut either behind a full-screen cutaway or with a crisp editorial scale punch (`~1.19 -> 1.27` on the exact cut frame).
- **Live CSS grading:** Apply the winning grade from `grade_speaker.py` directly on the speaker container:
  - Light scenes: `brightness(1.02 + tailLift) contrast(1.06) saturate(1.05)`
  - Dark scenes: `brightness(1.07 + tailLift * 0.5) contrast(1.05) saturate(1.06)`
  - Optional gentle auto-exposure tail lift (`0 -> +0.03` across the final ~20s if shadows deepen).
- **Matte playback:** Play the VP9 alpha WebM (`speaker_alpha.webm`) with `<Video muted />` from `@remotion/media`. In Remotion 4.0.552, `<OffthreadVideo transparent>` darkens half-transparent dark pixels such as hair. `matte_rvm.py --dual` writes separate RGB and mask videos as a fallback.
- **Minimal transition dip (`TransitionFx.tsx`):** On dark/light hard cuts (`dip_dark`, `dip_light`), interpolate opacity over `rel ∈ [-1, 2]` (`4`-frame window) peaking at `0.08` on `rel = 0` (`2` visible non-zero frames: `rel = 0` at `0.08`, `rel = 1` at `0.04`).

---

## 6. 3-Tier Dynamic Subtitles (`KineticCaptions.tsx`)

Drive [KineticCaptions.tsx](../templates/KineticCaptions.tsx) from a curated `caption_plan.json` (`1-3` word phrases, `<= ~15%` highlighted gold spans, unmodified word timestamps). Write it by hand as `PlannedPhrase[]`, the type exported by the component; no script generates it.

- **Font:** the component loads Poppins 800 (Latin letters) from Google Fonts. For another font or script, load it yourself with `@remotion/google-fonts` and pass it as `fontFamily`.
- **Calm by design:** phrases have no exit animation, and words that are not spoken yet show dimmed. If the user wants punchy captions, choose `subtitles-fx` instead of tuning this component.

- **Auto-suppression:** Return `null` whenever `isCutawayActive` or `activeSceneId === "outro"`.
- **Frame-0 hook:** Render phrase 0 immediately at `t = 0.00` with `settleProgress = 1` (zero blank frame).
- **Lead-in & anti-strobe:** Other phrases enter `-0.04s` early with a 4-frame fade + `translateY(9 -> 0px)`. Phrases shorter than `0.40s` hold `settleProgress = 1` (no bounce/strobe).
- **Tier 1 (Base):** Calm lower third (`paddingBottom: SAFE_BOTTOM + 6`, `SAFE_BOTTOM = 315`, `52-60px` scaled by char count, `#FAF9F5`).
- **Tier 2 (Gold Emphasis Pop):** Lifted `+22px` (`paddingBottom: SAFE_BOTTOM + 28`), `TIER2_POP_SPRING = { damping: 12, stiffness: 320, mass: 0.72 }`, scale `0.90 -> 1.10` target (natural spring overshoot) + warm gold bloom. Non-gold siblings ease to `opacity: 0.82`, `scale: 0.93`.
  - **Neighbor-aware margins (mandatory):** Add `marginLeft/Right: 14px` beside non-gold words, `6px` beside adjacent gold words, and `0` at phrase edges so scaled overshoot never touches neighbors.
- **Tier 3 (Hero Breakouts):** Selected span IDs elevated onto dark shirt chest (`paddingBottomExtra: 96..98`, `heroPx: 76..86`, `siblingPx: 48..52`, `gap: 20..24`, `maxWidth: 920px`, `flexWrap: "nowrap"`), `TIER3_POP_SPRING = { damping: 10, stiffness: 330, mass: 0.7 }`, scale `0.82 -> 1.04` target, optional slight tilt (`-2deg -> 0deg`) and animated underline sweeps (`scaleX: 0 -> 1`).
- **Safe-zone constants (`1080x1920`):** `SAFE_TOP = 180`, `SAFE_BOTTOM = 315`, `SAFE_SIDE = 72`.
