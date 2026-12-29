---
name: talking-head-cutaway-promo
description: >-
  Edits vertical talking-head video (1080x1920, 30 fps) with Remotion, in two
  modes. "subtitles-fx" keeps the speaker on screen and adds punchy animated
  subtitles, camera moves, transitions, sound effects and, if wanted, animated
  scenes that replace the background behind the cut-out speaker. "cutaway-promo" turns
  the footage into a promo reel with full-screen Vox/Apple-keynote graphic
  cutaways, music and calm 3-tier subtitles. Use when asked to add subtitles or
  captions to a video, make punchy, animated, kinetic, word-by-word or
  TikTok/Reels/Shorts-style captions, subtitle Sinhala, Singlish, mixed
  Sinhala-English or other non-English speech, animate what the speaker says, put words behind the speaker, or produce or upgrade a
  talking-head course, founder, SaaS, coaching or creator promo.
---

# Talking-Head Video Editing (Remotion, 9:16)

## 1. Choose the mode

| | `subtitles-fx` | `cutaway-promo` |
|---|---|---|
| Use when | The user wants their own video, better: subtitles, energy, polish | The user wants a promo that explains or sells with graphics |
| On screen | The speaker all the time; the room can give way to a scene for 1-5 s | About half footage, half full-screen graphics |
| Subtitles | Bold, large, animated, driven by `edit_plan.json` | Calm lower third, hidden during graphics |
| Sound | Voice and effects, no music | Voice, music and sparse effects |
| Needs from the user | Short answers at the start, a correction pass on the transcript, approval of a sample | Brand assets, music mood, approval of a style proof |

"Add subtitles" or "make the captions pop" means `subtitles-fx`. "Make a promo" or "add graphics" means `cutaway-promo`. If it is still unclear, ask one question: *should your footage stay on screen the whole time?* Do not mix the two caption systems in one video.

## 2. Set up (both modes)

`<skill>` is this skill's folder. Work in a separate project folder and never modify the source video.

```text
project/
  source.mp4      never modified
  work/           intermediates
  models/         downloaded models
  output/         finished files
  remotion/       copy of <skill>/templates/remotion-starter
```

1. Create the folders and copy the contents of `<skill>/templates/remotion-starter/` into `remotion/`.
2. In `remotion/`: `npm install`, then `npx remotion browser ensure`. Optional test without your own video: `npm run example`.
3. Create a Python virtual environment (3.10 or newer) and install what the steps need:
   `python -m pip install numpy pillow av tqdm soundfile torch transformers faster-whisper onnxruntime opencv-python-headless`
   For background scenes also `torchvision`, in the version that matches `torch`.
4. Put FFmpeg and ffprobe on `PATH`. Most scripts call them by name.
5. Check, and fix everything marked `MISSING`: `python <skill>/scripts/doctor.py --project remotion --models models --work work`

Run every command below from `project/` unless it says otherwise. On Windows set `PYTHONUTF8=1`.

## 3. Mode: subtitles-fx

Read [subtitles-fx.md](./references/subtitles-fx.md) first. It has the file formats, styles, look rules, render settings and fixes.

0. **STOP: ask the user before building.** Look at the footage first, then ask in one short message, with your suggestion for each, and skip what they have already said:
   - **Spoken language, and the letters on screen:** original script, romanized, or mixed (native words in their own script, English in Latin)?
   - **Brand colours:** main accent and second colour? If they have none, suggest two that stand out in the footage. They go into `theme` in `edit_notes.json`.
   - **Feel:** aggressive, balanced or calm? And sound effects, yes or no?
   - **Background scenes:** none, or about 1 per 13 s? Name the moments and what would appear. Mention that cut-outs take 1.5-2 minutes per second of scene without an NVIDIA GPU.
   - **Transcription:** only on this computer, or is a cloud service allowed? Never upload audio without a yes.
   - Anything to hide or keep clear, such as a logo or old text in the picture.

   The skill has no brand of its own: the default yellow and pink are placeholders. Never reuse names, colours, wording or scenes from an earlier job or from the example notes.

1. **Inspect the footage.** Size, frame rate, existing cuts, burned-in text, logos, headroom. If it is not 1080x1920 at a constant 30 fps, normalise it with `prepare_media.ps1` (Windows PowerShell or `pwsh`). Put the result at `remotion/public/media/speaker.mp4`.
2. **Prepare the sound and the face box.**
   ```bash
   python <skill>/scripts/master_audio.py voice --input source.mp4 --output remotion/public/media/voice.wav
   ffmpeg -i source.mp4 -vn -ac 1 -ar 16000 work/voice16k.wav
   python <skill>/scripts/face_track.py --input remotion/public/media/speaker.mp4 --out work/face.json --preview work/face.jpg
   ```
3. **Transcribe.** Always pass `--language`. Use two or three different models for a language Whisper is weak in.
   ```bash
   python <skill>/scripts/transcribe.py --audio work/voice16k.wav --language <code> --model <whisper-model> --model <ctc-model> --out work/transcript.json --review transcript_review.txt
   ```
4. **STOP: the user corrects `transcript_review.txt`.** They edit only the `EDIT` lines and mark key words with `*stars*` or `**two stars**`. Do not build on unchecked text.
5. **Align the words.**
   ```bash
   python <skill>/scripts/align_words.py --audio work/voice16k.wav --text transcript_review.txt --model <ctc-model> --out work/words.json --status approved
   ```
6. **Write `work/edit_notes.json`**: face box, cuts, hidden regions, logos to avoid, words to put behind the speaker, background scenes. A complete finished example is [example-edit-notes.json](./references/example-edit-notes.json).
   - *Mixed scripts* (native words in their own letters, English in Latin): run `mix_scripts.py` first, let the user read its `--check` file, and use the mixed file as `--words` from here on.
     `python <skill>/scripts/mix_scripts.py --words work/words.json --out work/words_mixed.json --check mixed_check.txt`
7. **Build and validate the plan.** Never edit `edit_plan.json` by hand: change the notes and build again.
   ```bash
   python <skill>/scripts/build_edit_plan.py --words work/words.json --notes work/edit_notes.json --face work/face.json --public remotion/public --out remotion/public/edit_plan.json --matte-requests work/matte_requests.json --explain
   python <skill>/scripts/validate_edit_plan.py remotion/public/edit_plan.json --words work/words.json --notes work/edit_notes.json --face work/face.json --public remotion/public
   ```
8. **Make the mattes** listed in `work/matte_requests.json`, if any, then repeat step 7.
   ```bash
   python <skill>/scripts/matte_rvm.py --input remotion/public/media/speaker.mp4 --range <start>:<end> --out remotion/public/media/matte_<start>_<end>.webm
   ```
   Background scenes need a **full-body** cut-out named `full_<start>.webm`: see [Background scenes](./references/subtitles-fx.md#background-scenes).
9. **STOP: the user approves a sample.** Render 6-8 seconds that include a key word, a cut and a normal phrase (in `remotion/`):
   `npx remotion render src/index.ts SubtitlesFx ../work/sample.mp4 --frames=0-219`
10. **Run motion QA** and look at every sheet it writes:
    `python <skill>/scripts/qa_motion.py --project remotion --notes work/edit_notes.json --out work/qa`
11. **Render in full.** For more than about 30 seconds, render muted parts and join them, so a crash costs one part and not the whole video. Exact commands are in [subtitles-fx.md](./references/subtitles-fx.md#10-full-render-in-parts).
12. **Master and verify** (section 5), and write a normal subtitle file for platforms that accept one:
    `python <skill>/scripts/write_srt.py --plan remotion/public/edit_plan.json --words work/words.json --out output/final.srt`

## 4. Mode: cutaway-promo

### Principles
1. Alternate a clean speaker with full-screen cutaways: about 40-50% speaker, 50-55% cutaways of 1.7-4.9 s, and a 3.5-4.5 s outro. Never squeeze small diagrams beside the speaker's head.
2. One bold idea per cutaway, understood in under 0.3 s on a phone.
3. Get a 4-frame style proof approved before building the scenes.
4. One timing table (`CUTAWAY_SEGMENTS`) drives cutaways and hides subtitles, so text never appears twice.
5. Show real proof (books, reviews, sites) large, 450-860 px wide.

### Reject on sight
- HUD brackets, radar rings, circuit lines, neural-network wireframes, primitive clip-art shapes
- Filler labels ("CORE LOGIC"), or numbers that are not in the speaker's script or data
- Thick tilted Polaroid borders, endless sine-wave bobbing, flat untextured backgrounds
- CSS `@keyframes`, CSS `transition`, `Math.random()` or `Date`: everything must come from the frame number

### Steps
1. **Agree the brief:** audience and tone, music mood, subtitle and visual style, real brand assets (logo, colours, testimonials, screenshots, contact or URL).
2. **Prepare the media.**
   ```bash
   powershell -File <skill>/scripts/prepare_media.ps1 -InputVideo source.mp4 -WorkDir work
   python <skill>/scripts/transcribe.py --audio work/voice_clean.wav --language en --initial-prompt "<brand, terms>" --build-cuts
   ```
   `-Fit crop` (default) fills the frame, with `-FocusX` / `-FocusY` choosing the part to keep; `-Fit pad` adds bars. Outputs: `work/raw_cfr.mp4`, `voice_clean.wav`, `silences.json`, `transcript.json`, `cuts.json`. For a language Whisper is weak in, use steps 3-5 of `subtitles-fx`, then `transcribe.py --cuts-only --audio work/voice_clean.wav --out work/words.json`.
3. **Cut out the speaker**, checking the edges first. On a CPU allow about a minute or more per second of video.
   ```bash
   python <skill>/scripts/matte_rvm.py --input work/raw_cfr.mp4 --qa-only
   python <skill>/scripts/matte_rvm.py --input work/raw_cfr.mp4
   python <skill>/scripts/grade_speaker.py --raw work/raw_cfr.mp4 --webm work/speaker_alpha.webm --label "<Speaker>"
   ```
   The grade report is in `work/color/`. Apply the chosen grade as a CSS `filter`.
4. **Fix the timing by hand.** Check every word against the audio, snap cuts to exact frames, and note every jump cut. Write `caption_plan.json` as `PlannedPhrase[]` (type in `KineticCaptions.tsx`): 1-3 words per phrase, at most about 15% highlighted. No script generates this file. After this it is read-only.
5. **Prepare assets:** logo on a light tile at or below its native size, `public/grain.png`, backdrops, anonymised testimonials, 1080-px-wide screenshots.
6. **Choose and master the music and effects** with [audio-mastering.md](./references/audio-mastering.md): `master_audio.py audition`, `bgm`, `sfx`. In this mode keep at least 1.0 s between effects, except deliberate bursts. Record licences in `credits.json`.
7. **STOP: style proof.** Copy `<skill>/templates/render_cutaway_proof.mjs` into `remotion/`. Create `src/cutawayProofIndex.ts` with compositions whose ids start with `Proof` (clean speaker, light cutaway, dark comparison, dark grid), then run `node render_cutaway_proof.mjs`. Show the user `work/cutaway_proof/proof_sheet.jpg` and wait for approval.
8. **Build** with [motion-and-captions.md](./references/motion-and-captions.md). Copy the cutaway templates (section 6) into `remotion/src/` and register your own composition. `KineticCaptions` loads Poppins; to use another font, load it yourself and pass it as `fontFamily`.
9. **Check:** `npm run typecheck`, `npm run compositions`, then about 25 key frames with `render_stills.mjs`. Follow [qa-and-verification.md](./references/qa-and-verification.md).
10. **Render** in `remotion/`: `npx remotion render src/index.ts <CompositionId> ../output/promo.mp4`. The starter's `npm run render` renders `SubtitlesFx`, not your promo.
11. **Master and verify** (section 5).

## 5. Finish (both modes)

```bash
python <skill>/scripts/master_audio.py master-mp4 --input output/render.mov --output output/final.mp4
```

Use the file you rendered as `--input`. The command sets loudness to -14 LUFS, limits true peak to -1.0 dBTP, leaves the picture untouched, and must print `"passed": true`. `limit-mp4` is the older pass: it limits peaks but does not correct loudness, so it is not the final step.

Then run the checks in [qa-and-verification.md](./references/qa-and-verification.md), and watch and listen to the whole file once.

## 6. Files

**References:** [subtitles-fx.md](./references/subtitles-fx.md) · [motion-and-captions.md](./references/motion-and-captions.md) (cutaway visuals) · [audio-mastering.md](./references/audio-mastering.md) · [qa-and-verification.md](./references/qa-and-verification.md)

**Scripts** (each has `--help`, except the PowerShell one)

| Script | Mode | Job |
|---|---|---|
| `doctor.py` | both | Check the computer; changes nothing |
| `prepare_media.ps1` | both | Normalise to 1080x1920, 30 fps; clean voice; find silences |
| `transcribe.py` | both | Transcribe, compare models, write the review file, build cuts |
| `align_words.py` | both | Time the corrected text word by word |
| `face_track.py` | subtitles-fx | Measure the area captions must keep clear |
| `build_edit_plan.py`, `validate_edit_plan.py` | subtitles-fx | Create and check `edit_plan.json` |
| `matte_rvm.py` | both | Cut out the speaker, for a whole video or a few seconds |
| `grade_speaker.py` | cutaway | Measure exposure and colour drift |
| `mix_scripts.py` | subtitles-fx | Show native words in their own script, English in Latin |
| `write_srt.py` | subtitles-fx | Normal `.srt` subtitles from the plan |
| `qa_motion.py` | subtitles-fx | Frame strips and automatic motion checks |
| `master_audio.py` | both | Voice, music, effects, final loudness |

**Templates:** `remotion-starter/` (project with the `SubtitlesFx` composition, sound effects and a small example) · cutaway: `CutawayKit.tsx`, `TransitionFx.tsx`, `KineticCaptions.tsx`, `cutaways.ts`, `render_cutaway_proof.mjs`, `render_stills.mjs`

## 7. Tell the user about these limits

- **Transcripts contain errors**, above all in less common languages. A person who speaks the language must check the text.
- **Matting is slow without an NVIDIA GPU:** about 1 minute or more per second of video. Matte only the seconds that need it.
- **Internet is needed while rendering**, because caption fonts come from Google Fonts. Models download on first use. Transcription, matting and rendering run locally.
- **Remotion** is free for individuals and companies of up to 3 people. Larger companies need a paid licence: <https://remotion.dev/license>.
- **Robust Video Matting is GPL-3.0.** It is downloaded when needed and not bundled. Check that this suits the project, and check the licence of every speech model and sound.
