# QA, Static Audit & Final Verification Gates

Follow this checklist before delivering any talking-head cutaway promo MP4.

---

## 1. Mandatory 4-Frame Style Proof Gate

Before writing or refactoring all production scenes, build a standalone Remotion entry (e.g., `src/cutawayProofIndex.ts`) and run [render_cutaway_proof.mjs](../templates/render_cutaway_proof.mjs) from `remotion/`:

```bash
node render_cutaway_proof.mjs
```

Verify all 4 panels on `work/cutaway_proof/proof_sheet.jpg`:
1. **Clean speaker shot:** natural headroom, crisp edge matting, zero forehead clutter, one readable subtitle over dark clothing.
2. **Warm-paper cutaway:** tactile depth (key glow + subtle grain + shadow), bold focal metaphor, zero HUD clutter.
3. **Deep-obsidian comparison:** high contrast, thick beveled graphic, instant `< 0.3s` comprehension.
4. **Deep-obsidian scarcity/grid:** balanced vertical hierarchy, crisp grid spacing, consistent gold/white contrast.

Proceed to full timeline build **only after explicit visual approval**.

---

## 2. Automated Static & Code Audit

Run inside `remotion/`:
```bash
npm run typecheck
npm run compositions
```

Verify programmatically before rendering stills:
- **BFS import graph from `src/index.ts`:** confirm zero imports reach deprecated HUD/wireframe folders or proof-only components.
- **`caption_plan.json` integrity:** confirm timestamps were never altered after initial curation.
- **Deterministic rendering:** zero `Math.random()` calls and zero CSS `@keyframes` / `transition:` rules in active source.
- **Phone clipping guards:** every embedded/scrolling phone screen mask includes `overflow: "hidden"`, `isolation: "isolate"`, `contain: "paint"`, `clipPath`, `zIndex: 2`, and `transform: "translateZ(0)"`.
- **SFX clearance:** every non-burst gap between consecutive `sfxCues` is `>= 1.0s`.
- **Asset existence:** every `staticFile(...)` path resolves inside `remotion/public/`.

---

## 3. Multi-Keyframe Visual QA (Contact Sheets)

Use [render_stills.mjs](../templates/render_stills.mjs) to render ~25 keyframes covering:
- **Every cutaway:** both **mid-animation** and **settled** frames for kinetic beats (draw-ons, card/book fans, arrow surges, disc waves, stamp slams).
- **Scrolling phones:** both **mid-scroll** and **near-end scroll** frames (verify bottom buffer and zero rounded-corner bleed).
- **3–4 clean speaker shots:** verify headroom, live CSS color grade, single-line caption placement, zero double-subtitles, zero neighbor collision on scaled emphasis words.
- **Outro card:** centered logo tile inside light surface, crisp hairline, balanced metadata.

Inspect every tile on the stitched contact sheets (`work/stills/sheet_*.jpg`) for:
- Overlapping or clipped glyphs
- Double text (subtitle visible during cutaway)
- Flat/muddy contrast or unclipped specular sheen flashes
- Blank white edges inside scrolling phone bezels

Fix every defect, re-render **only affected frames** (`node render_stills.mjs <name1> <name2>`), re-stitch sheets, **verify sheet timestamps are newer than the last component edit**, and inspect again until zero defects remain.

---

## 4. Final Render & Platform Verification

Render the composition (`npm run render` from `remotion/`):
- Preserve any prior MP4 if doing A/B comparisons.
- If `remotion.config.ts` sets `Config.setVideoImageFormat("jpeg")` (recommended for speed at quality `95`), note that FFmpeg encodes JPEG-sourced frames as `yuvj420p` / `bt470bg` / `pc` range even if `pixelFormat` is configured as `yuv420p`.

Run the platform-safe limiter pass:
```bash
python ./scripts/master_audio.py limit-mp4 --input output/promo.mp4 --output output/promo_final.mp4
```

Then verify both container metadata and loudness:
```bash
ffprobe -v quiet -print_format json -show_format -show_streams output/promo_final.mp4
ffmpeg -i output/promo_final.mp4 -af "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json" -f null -
```

### Acceptance Gates
| Check | Target |
| :--- | :--- |
| Video codec & size | H.264 High, `1080x1920`, `9:16` DAR, progressive |
| Frame rate & duration | Exact `30/1` CFR, exact expected `nb_frames` & duration |
| Web streaming flag | `+faststart` (`moov` atom at beginning of file) |
| Audio codec | AAC LC, `48000 Hz`, stereo, `~256 kbps` |
| Integrated loudness | **`-13.5` to `-14.5 LUFS`** (sweet spot `-14.0 LUFS`) |
| True peak | **`<= -1.0 dBTP`** (prevents distortion on IG/TikTok/Shorts re-encode) |
| Loudness range (`LRA`) | Typical `2.0-3.5 LU` on final speech-led mix (`>= 4.0 LU` on raw BGM stem) |
