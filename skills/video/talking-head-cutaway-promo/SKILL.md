---
name: talking-head-cutaway-promo
description: >-
  Repeatable end-to-end pipeline for turning raw vertical talking-head footage
  into an agency-grade 9:16 promo reel (1080x1920 @ 30fps) using Remotion,
  full-screen dimensional Vox/Apple-keynote graphic cutaways, uncluttered
  speaker shots, 3-tier dynamic subtitles, commercial-licensed upbeat music with
  pause-aware ducking, organic foley SFX, anti-slop visual QA, and platform-safe
  loudness mastering (-14 LUFS / <= -1.0 dBTP). Use whenever producing or
  upgrading a talking-head course, founder, SaaS, coaching, or creator promo.
---

# Talking-Head Cutaway Promo Pipeline (Remotion, 9:16)

Turns raw talking-head footage into a crisp, high-retention vertical promo (`1080x1920 @ 30fps`) with real art direction — alternating clean human speaker shots with **full-screen dimensional Vox / Apple-keynote graphic cutaways**.

---

## Core Design Philosophy

1. **Alternate clean speaker <-> full-screen cutaway.** Never cram tiny diagrams, badges, or widgets into the speaker's forehead gap (`y ≈ 140-480px`). Target **~40-50%** clean speaker + crisp subtitles, **~50-55%** full-screen `1080x1920` visual beats (`1.7-4.9s` each), and a minimal brand outro (`~3.5-4.5s`).
2. **One bold focal metaphor per cutaway.** Each cutaway communicates one idea in `< 0.3s` on a 6-inch phone screen.
3. **Never build all scenes blind.** Always pass a **4-frame standalone style proof** before building the full timeline.
4. **Suppress subtitles during full-screen cutaways.** Drive both cutaways and caption suppression from one shared timing table (`CUTAWAY_SEGMENTS`) so spoken phrases never appear twice on screen.
5. **Show real proof huge, never as ear stickers.** Books, testimonials, screenshots, and websites get full-width showcase cutaways (`450-860px` wide) with soft studio contact shadows and strict bezel clipping.

## Strict Anti-Slop Checklist (Reject Immediately If Present)

- [ ] **NO** sci-fi HUD L-brackets / corner crop marks on cards or titles
- [ ] **NO** spinning radar arcs, dashed telemetry circles, or orbiting neon dots
- [ ] **NO** decorative PCB / neural node-noodle wireframes
- [ ] **NO** meaningless filler micro-labels (`CORE LOGIC`, `SOLVE VELOCITY`, `LOCK TARGET`)
- [ ] **NO** invented metrics unless verified in the speaker's script/data
- [ ] **NO** thick `4-7px` tilted white Polaroid borders or continuous `Math.sin` bobbing loops
- [ ] **NO** primitive clip-art `<svg>` shapes
- [ ] **NO** CSS `@keyframes` / `transition:` or `Math.random()` inside Remotion (100% deterministic, frame-driven, seek-safe)
- [ ] **NO** flat untextured hex backgrounds — always layer subtle key-light falloff, film grain, and grounded contact shadows

---

## Bundled Files

- **References (read when working on that stage):**
  - [motion-and-captions.md](./references/motion-and-captions.md) — Two-surface palette, motion kit, phone clipping guards, speaker framing, transition micro-dip, 3-tier captions, ducking math.
  - [audio-mastering.md](./references/audio-mastering.md) — BGM sourcing, two-pass FFmpeg `loudnorm`, SFX peaking & clearance rules, pause-aware ducking, platform true-peak pass.
  - [qa-and-verification.md](./references/qa-and-verification.md) — 4-frame proof gate, 25-frame contact-sheet QA, BFS dead-code audit, `ffprobe` & `loudnorm` gates.
- **Reusable Scripts (`./scripts/`):**
  - [prepare_media.ps1](./scripts/prepare_media.ps1) — Normalizes raw footage to `1080x1920 @ 30fps` CFR, cleans/loudnorms voice (`-14 LUFS`), detects silences.
  - [transcribe.py](./scripts/transcribe.py) — Whisper word-level timestamps (`--initial-prompt`) + optional silence-tightened cut list (`--build-cuts`).
  - [matte_rvm.py](./scripts/matte_rvm.py) — RVM portrait matting (VP9 alpha `.webm`, optional `--prores` / `--dual` / `--qa-only`; requires local RVM code & weights under `work/models/`).
  - [grade_speaker.py](./scripts/grade_speaker.py) — Measures exposure/white-balance drift and outputs a side-by-side look comparison sheet + CSS/FFmpeg grade spec.
  - [master_audio.py](./scripts/master_audio.py) — FFmpeg-only CLI for BGM mastering (`bgm`), SFX trimming/peaking (`sfx`), audition previews (`audition`), and final MP4 true-peak limiting (`limit-mp4`).
- **Drop-In Remotion Templates (`./templates/`):**
  - [CutawayKit.tsx](./templates/CutawayKit.tsx) · [TransitionFx.tsx](./templates/TransitionFx.tsx) · [KineticCaptions.tsx](./templates/KineticCaptions.tsx) · [cutaways.ts](./templates/cutaways.ts) · [render_cutaway_proof.mjs](./templates/render_cutaway_proof.mjs) · [render_stills.mjs](./templates/render_stills.mjs)

---

## Step-by-Step Pipeline

### Stage 0 — Gather Brief & Align Direction (Ask Before Editing)
Confirm up front with concise options:
1. **Target audience & tone** (warm/trustworthy, energetic creator, crisp B2B SaaS, etc.).
2. **Music mood** (upbeat pop/indie, motivational, lo-fi/hip-hop, or voice+SFX only).
3. **Subtitle style** (default: 3-tier dynamic pops on speaker shots; auto-hidden on cutaways).
4. **Visual style** (default: full-screen Vox/Apple-keynote cutaways on 2 cohesive surfaces + clean speaker shots).
5. **Real brand assets** (official logo, exact hex palette, real testimonials, product/note covers, live mobile site screenshots, contact/URL CTA).

### Stage 1 — Media Prep, Transcription, Matting & Exact Cuts
1. **Normalize & isolate voice:** Run `./scripts/prepare_media.ps1 -InputVideo <path/to/raw.mov>` → produces `work/raw_cfr.mp4`, `work/voice_clean.wav` (`48 kHz` stereo `pcm_s16le`, two-pass `loudnorm I=-14 / TP=-1.0 / LRA=9`), and `work/silences.json`. Copy `work/voice_clean.wav` into `remotion/public/voice_clean.wav`.
2. **Word-level transcription:** Run `python ./scripts/transcribe.py --audio work/voice_clean.wav --initial-prompt "<brand, terms>" --build-cuts` → produces `work/transcript.json` and pause-tightened `work/cuts.json`.
3. **Portrait matting:** Run `python ./scripts/matte_rvm.py --input work/raw_cfr.mp4 --qa-only` to check edges first, then run without `--qa-only` → `work/speaker_alpha.webm` (VP9 `yuva420p`, `6M`, `alpha_mode=1`). Copy into `remotion/public/speaker_alpha.webm`. *(Requires local RVM repo & weights under `work/models/`.)*
4. **Exposure & color-drift analysis:** Run `python ./scripts/grade_speaker.py --raw work/raw_cfr.mp4 --webm work/speaker_alpha.webm --label "<Speaker>"` → writes `work/color/grade_compare.jpg` and `work/color/grade_spec.json` (no video re-encode). Apply the winning grade live via CSS `filter` in your speaker component.
5. **Exact cut table & patched words:** Verify every Whisper slip against the audio, snap keep segments to exact `30 fps` frames, and export `remotion/src/data/cuts.json` + `remotion/src/data/transcript.json`. Record every jump-cut timestamp so Stage 5 hides each jump cut behind either a **crisp speaker scale punch** (`~1.19 -> 1.27`) or a **full-screen cutaway**.
6. **Curated phrase grouping (`caption_plan.json`):** Group retimed words into `1-3` word phrases (`<= ~14-15%` highlighted gold spans, zero orphaned function words, zero broken compound phrases, exact word timestamps untouched). **Treat `caption_plan.json` as read-only timing truth.**

### Stage 2 — Brand & Real Proof Assets
1. Record official brand metadata (`brand_info.json`: name, tagline, exact hex tokens, logo dimensions, venue/contact info, privacy-safe constraints).
2. Keep logos with dark cores inside a clean light tile sized within their native resolution (e.g., `<= 260-320px` for a `~330px` PNG) so they stay crisp on both light and dark scenes.
3. Prepare a matte warm paper backdrop + subtle `grain.png`, graded photographic speaker-shot backdrops (`1080x1920`), cleaned/anonymized testimonials, product/note covers, and real mobile website screenshots (`1080x1920` static + tall scroll capture such as `1080x6400`).

### Stage 3 — Soundtrack Sourcing, Organic SFX & FFmpeg Mastering
Read [audio-mastering.md](./references/audio-mastering.md) before sourcing or mixing.
1. Scrape commercial-licensed music matching the audience (e.g., `pop`, `uplifting`, `inspirational`, `motivational`, `indie-pop`, `upbeat`, `happy`, `corporate` — avoid defaulting to flat ambient/trap beds).
2. Screen candidates: `duration >= videoDurationSec`, **BGM `LRA >= 4.0`** *(gate applies to the music track, not the final speech-dominated mix)*, zero distracting vocals across the spoken window.
3. Master via `master_audio.py` (FFmpeg only, no synthetic Python music):
   - `audition`: top 3 preview clips (`20s intro + 0.4s silence + 20s mid`).
   - `bgm`: vocal-pocket EQ (`2200 Hz`, `-3 dB`, `Q=1.0`), smooth fades, two-pass `loudnorm=I=-13:TP=-1.5:LRA=11` (auto-retries `TP=-2.0` if decoded MP3 exceeds `-1.0 dBTP`), `48 kHz` stereo `256 kbps` MP3.
   - `sfx`: organic recorded foley only (whoosh, marker swipe, page turn, shutter click, bass hit, 1 soft organic pop `< 1 kHz` centroid), trimmed tight, peaked `-1.5 dBFS`, `48 kHz` stereo `pcm_s16le`.
4. Keep **`>= 1.0s` clearance** between non-burst SFX cues (only intentional rapid series like 3 page flips `0.50s` apart or 2 shutter clicks `0.43s` apart sit tighter). Record full licensing and measured LUFS/TP/LRA in `credits.json`.

### Stage 4 — Mandatory 4-Frame Standalone Style Proof Gate
Copy [render_cutaway_proof.mjs](./templates/render_cutaway_proof.mjs) and create a standalone entry (e.g., `src/cutawayProofIndex.ts`) leaving your production entry untouched. Render 4 stills stitched into `proof_sheet.jpg`:
1. Clean speaker shot (zero forehead clutter, single readable subtitle on dark clothing).
2. Warm-paper cutaway (sculpted focal disc + bold display headline).
3. Deep-obsidian comparison cutaway (bold shaded arrow vs stalled baseline).
4. Deep-obsidian scarcity/grid cutaway (hero numeral + large tactile disc grid).

**Stop and visually inspect `proof_sheet.jpg` with the user.** Proceed to Stage 5 only after approval.

### Stage 5 — Build the Production System
Read [motion-and-captions.md](./references/motion-and-captions.md) and drop in the starter files from `./templates/`:
1. **Two-surface tactile palette:** Warm Paper (`#F5F3EE`) & Deep Obsidian (`#0B0F17`) with layered key glow, `grain.png`, and edge vignette via `CutawayKit.tsx`.
2. **Single source of truth:** Populate `cutaways.ts` (`CUTAWAY_SEGMENTS`) aligned strictly to word timestamps and SFX cues (zero-gap back-to-back handoffs where cutaways chain). Mount only the active cutaway inside a `CutawayStage` above the speaker layer.
3. **Strict phone clipping:** Apply all 6 clipping guards (`overflow`, `isolation`, `contain`, `clipPath`, `zIndex`, `translateZ(0)`) on every embedded/scrolling phone screen and clamp scroll offsets to leave `>= 150-330px` bottom buffer.
4. **Speaker framing & transition micro-dip:** Smooth `inOutCubic` camera segments (`transformOrigin: "70% 100%"`), jump-cut scale punches where uncovered, live CSS grade + late-clip tail lift, and `TransitionFx.tsx` (`rel ∈ [-1, 2]`, `2` visible frames peaking at `0.08` opacity on light/dark hard cuts).
5. **Pause-aware audio mix:** Speech BGM `-14.5 dB` -> outro `-4.5 dB`; lift `+2.6` to `+2.8 dB` across speech gaps `>= 0.35s` and key scene transitions; add a `-4.5 dB` pre-drop dip right before the main pivot/scarcity bass hit.
6. **3-tier dynamic subtitles:** Use `KineticCaptions.tsx` (auto-suppressed during cutaways and outro, frame-0 hook visible immediately, `< 0.40s` anti-strobe, spring pop emphasis with neighbor-aware margins, elevated hero breakouts on speaker shots). Keep hero/emphasis soft-pop SFX aligned with either the cutaway reveal or the speaker-shot caption hit.

### Stage 6 — Automated Checks, Contact-Sheet QA & Final Render
Read [qa-and-verification.md](./references/qa-and-verification.md) for the full checklist:
1. Run `npm run typecheck` and `npm run compositions` inside `remotion/`.
2. Run a BFS import audit from `src/index.ts` (zero dead wireframe/HUD modules, zero `Math.random()`, zero CSS `@keyframes`/`transition:`, unmodified `caption_plan.json`, strict phone clipping, SFX spacing check).
3. Render ~25 keyframes (mid-animation + settled for kinetic beats, clean speaker shots, phone max-scroll, outro) using [render_stills.mjs](./templates/render_stills.mjs) into stitched contact sheets. Fix every visual defect, re-render affected frames, confirm post-edit timestamps, and re-inspect until clean.
4. Render the composition (`npm run render`). Note: if `remotion.config.ts` sets `jpeg` frame format, H.264 encodes out as `yuvj420p` / `bt470bg` / `pc` range.
5. Run the lossless-video platform-safe true-peak pass:
   ```bash
   python ./scripts/master_audio.py limit-mp4 --input output/promo.mp4 --output output/promo_final.mp4
   ```
   *(Applies `-c:v copy`, `alimiter=limit=0.87:attack=3:release=50:level=false`, `AAC 48 kHz 256 kbps`, `-movflags +faststart`.)*
6. Confirm acceptance gates with `ffprobe` + `ffmpeg loudnorm`: H.264 `1080x1920`, `30 fps`, exact frame count, `+faststart`, AAC `48 kHz` stereo `~256 kbps`, integrated loudness **`-13.5` to `-14.5 LUFS`**, true peak **`<= -1.0 dBTP`**.

---

## Lessons Learned

| Pitfall | Root Cause | Permanent Fix |
| :--- | :--- | :--- |
| Flat, lifeless soundtrack | Scraped only dark ambient/tech/trap beds | Scrape pop/uplifting/motivational/indie-pop; require BGM `LRA >= 4.0`, zero vocals |
| Wireframe "AI-slop" look | HUD brackets, radar rings, PCB lines, micro-labels in forehead gap | Full-screen Vox/Apple cutaways, 1 solid metaphor per beat, 4-frame proof gate |
| Double/triple text on screen | Cutaway + title + subtitle repeated the same words | Single `CUTAWAY_SEGMENTS` table suppresses `KineticCaptions` during cutaways |
| Scaled emphasis words colliding | CSS `scale()` expands visually past flex gap | Neighbor-aware margins (`+14px` vs non-gold, `+6px` vs adjacent gold) |
| Scrolling phone screen bleed | Rounded `overflow: hidden` alone leaks transformed children in Chromium | Use all 6 guards (`overflow`, `isolation`, `contain`, `clipPath`, `zIndex`, `translateZ(0)`) |
| Final MP4 peaking past `-1.0 dBTP` | Voice + SFX + BGM transients sum above safe limit | Always run final `-c:v copy` `alimiter=limit=0.87` + `+faststart` pass |
| Stale QA contact sheets | Stills rendered before the last component edit | Always verify still timestamps are newer than source edits before final render |
| Rectangular `SheenSweep` flash | Unclipped highlight rect flashes behind vector strokes | Clip rounded items via `borderRadius`, custom shapes via `<clipPath>`, strokes via `strokeDasharray` |
