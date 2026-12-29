# QA and Final Verification

| Section | `subtitles-fx` | `cutaway-promo` |
|---|---|---|
| 1. Code checks | yes | yes |
| 2. Motion QA | yes | no |
| 3. Style proof and contact sheets | no | yes |
| 4. Final file | yes | yes |

`<skill>` is this skill's folder. Run commands from the project folder unless a step says `remotion/`.

---

## 1. Code Checks (both modes)

In `remotion/`:
```bash
npm run typecheck
npm run compositions
```

- No `Math.random()`, `Date`, CSS `@keyframes` or CSS `transition` in active source. Everything comes from the frame number.
- Every `staticFile(...)` path exists in `remotion/public/`. For `subtitles-fx`, `validate_edit_plan.py --public remotion/public` checks the plan's files.
- `subtitles-fx`: `validate_edit_plan.py` reports 0 errors, and you have read every warning. `words.json` has status `approved`.
- `cutaway-promo`, also:
  - Imports reachable from `src/index.ts` contain no proof-only or abandoned components.
  - `caption_plan.json` timestamps have not changed since they were curated.
  - Every phone screen mask has all six guards: `overflow: "hidden"`, `isolation: "isolate"`, `contain: "paint"`, `clipPath`, `zIndex: 2`, `transform: "translateZ(0)"`.
  - Effects are at least 1.0 s apart, except deliberate bursts. This rule is for `cutaway-promo` only.

---

## 2. Subtitles FX: Motion QA

Still frames hide bad timing, flicker and jitter, so check consecutive frames.

```bash
python <skill>/scripts/qa_motion.py --project remotion --notes work/edit_notes.json --out work/qa
```

It renders three views of the real composition:

| View | Shows | Finds |
|---|---|---|
| `probe` | A test pattern through the real camera and transitions | Empty screen edges, visible hidden regions, unplanned picture jumps |
| `captions` | Captions alone | Missing or blinking text, text outside the safe area or over the face, jitter, leftovers |
| `full` | The finished picture | Flicker, black frames; also the strips to look at |

Results are in `work/qa/report.json` and `work/qa/sheet_*.jpg`. Exit code 1 means at least one error.
- **Error:** fix it, normally in `edit_notes.json`, then build, validate and run again.
- **Warning:** look at the frame and decide.
- **Note:** expected, for example a slam crossing the safe line while it moves.

By default only 6 normal phrases get a strip and captions are measured on key frames. Before delivery, run once with `--thorough`; it is slower, so split it with `--range FROM TO` if needed. Use `--reuse-bundle` only when nothing but the plan has changed. `--analyse-only` repeats the checks on frames that already exist.

### Look at every sheet
- [ ] **Hits:** the word lands on its first spoken frame, stays sharp after landing, and is readable at once
- [ ] **Exits:** each phrase leaves cleanly, with no frame of old and new text on top of each other
- [ ] **Transitions:** strongest at the cut, no visible mirror edge, no double image left behind
- [ ] **Words behind the speaker:** clean hair edge, no colour change on the first or last matte frame, word still readable
- [ ] **Hidden regions:** gone on the first and last frames of the range
- [ ] **Readability:** over skin, dark clothing and bright areas
- [ ] **Text:** matches the approved transcript, with one spelling per word

---

## 3. Cutaway Promo: Style Proof and Contact Sheets

### 4-frame style proof
Before building the scenes, create `src/cutawayProofIndex.ts` with one composition per proof, ids starting with `Proof`. Copy [render_cutaway_proof.mjs](../templates/render_cutaway_proof.mjs) into `remotion/` and run it there:

```bash
node render_cutaway_proof.mjs                         # every composition starting with "Proof"
node render_cutaway_proof.mjs ProofHook ProofCta:24   # only these, the second at frame 24
```

Without a frame number it uses the composition's `proofFrame` default prop, or 60% of its length. Environment variables: `PROOF_ENTRY`, `PROOF_PREFIX`, `PROOF_OUT`, `PROOF_COLS`.

Check `work/cutaway_proof/proof_sheet.jpg`:
1. **Clean speaker:** natural headroom, clean matte edge, nothing around the head, one readable subtitle.
2. **Light cutaway:** depth from light, grain and shadow; one bold metaphor.
3. **Dark comparison:** high contrast, understood in under 0.3 s.
4. **Dark grid or numeral:** balanced layout, even spacing.

Continue **only after the user approves**.

### Key frames
Copy [render_stills.mjs](../templates/render_stills.mjs) into `remotion/`, set its `FRAMES` list, and set the `COMPOSITION_ID` environment variable (default `MainPromo`). Run `node render_stills.mjs`, or add names to render only those. Cover about 25 frames:
- Every cutaway, mid-animation **and** settled
- Scrolling phones, mid-scroll and near the end
- 3-4 clean speaker shots
- The outro

Look on `work/stills/sheet_*.jpg` for clipped or overlapping text, a subtitle during a cutaway, flat contrast, unclipped highlights, and white edges in phone screens. Fix, render the affected frames again, and confirm that the sheets are newer than the last code change.

Stills do not show motion. Also watch each cutaway and transition in `npm run studio`.

---

## 4. The Final File (both modes)

```bash
python <skill>/scripts/master_audio.py master-mp4 --input output/render.mov --output output/final.mp4
```

Use the file you rendered as `--input`. This is always the last step. It sets loudness, limits true peak, checks that the video stream is unchanged, and must print `"passed": true` (exit code 0). `limit-mp4` does not set loudness and does not replace it.

```bash
ffprobe -v error -count_packets -select_streams v:0 -show_entries stream=codec_name,width,height,r_frame_rate,nb_read_packets,pix_fmt,color_space -of default=nw=1 output/final.mp4
python <skill>/scripts/master_audio.py measure --input output/final.mp4
```

| Check | Target |
|---|---|
| Video | H.264, `1080x1920`, `30/1` fps |
| Frames | Exactly the planned number (`durationInFrames`) |
| Colour | `yuv420p`, `bt709` with the starter's settings |
| Audio | AAC, 48 kHz, stereo |
| Integrated loudness | `-14 LUFS` within `0.5` |
| True peak | `-1.0 dBTP` or lower |

A `cutaway-promo` project without the starter's `remotion.config.ts` may give `yuvj420p` and `bt470bg` because of JPEG frames. Set the pixel format and colour space there.

Loudness range (LRA) of a speech mix is usually low. The `LRA >= 4.0` rule is for choosing music, not for the final file.

**Last, play the whole file once**, on a phone if possible, with sound:
- Lips, words and captions match at the start, middle and end.
- No effect hides a word or startles.
- Captions stay clear of the platform's buttons.
