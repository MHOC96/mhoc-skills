# Subtitles FX: Animated Subtitles on Your Own Footage

The speaker stays on screen from the first frame to the last. Subtitles, camera moves, transitions and sound effects are laid over it, all driven by one file, `edit_plan.json`. There is no music. Optional animated scenes can replace the room behind the speaker for a few seconds.

`<skill>` is this skill's folder. Run commands from the project folder unless a step says `remotion/`.

**Contents:** [1 Starter](#1-the-starter-project) · [2 Footage](#2-inspect-the-footage) · [3 Transcript](#3-transcribe-and-correct) · [4 Alignment](#4-align-the-words) · [5 edit_notes](#5-edit_notesjson) · [6 edit_plan](#6-build-and-validate-edit_planjson) · [7 Styles and look](#7-caption-styles-and-look-rules) · [8 Words behind the speaker](#8-words-behind-the-speaker) · [Mixed scripts](#mixed-scripts) · [Background scenes](#background-scenes) · [9 Sample and QA](#9-sample-approval-and-qa) · [10 Full render](#10-full-render-in-parts) · [11 Problems](#11-common-problems)

---

## 1. The starter project

`<skill>/templates/remotion-starter/` is a complete Remotion project. Copy its contents to `remotion/`, run `npm install`, then `npx remotion browser ensure`.

| Path in `remotion/` | What it is |
|---|---|
| `src/types.ts` | The exact `edit_plan.json` format |
| `src/SubtitlesFx.tsx`, `src/Root.tsx` | The `SubtitlesFx` composition. It reads size and length from the plan |
| `src/captions/` | Six caption styles, automatic layout, fonts |
| `src/motion/` | Camera and transitions |
| `src/scenes/`, `src/graphics/` | Background scenes, glass drops and small drawings, each folder with a README |
| `src/audio/` | Voice and effects mix |
| `public/sfx/` | Sound effects, `manifest.json` (the project does not compile without it) and `credits.json` (sources and licences) |
| `public/example/` | A 3-second neutral example. `npm run example` renders it to `out/example.mp4`; delete the folder when you no longer need it |
| `public/media/speaker.mp4` | **You add this:** the footage |
| `public/media/voice.wav` | **You add this:** output of `master_audio.py voice` |
| `public/media/matte_*.webm` | **You add these**, only for words behind the speaker. `full_*.webm` for background scenes |
| `public/edit_plan.json` | **You build this** |

Scripts: `npm run studio` (preview), `npm run typecheck`, `npm run compositions`, `npm run render` (whole video to `remotion/out/video.mp4`).

The included `.gitignore` keeps `public/media/`, the plan and renders out of Git, so private footage is not committed by accident.

You normally change only the notes and the plan, not the code. Run `doctor.py --project remotion --models models --work work` before the first render. If FFmpeg is not on `PATH`, `--ffmpeg-dir` lets doctor find it, but the other scripts still need it on `PATH`.

---

## 2. Inspect the footage

Look before you plan. The notes file depends on these facts.

**Size and frame rate.** The mode works only with 1080x1920 at 30 fps.
```bash
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,avg_frame_rate,nb_frames -of default=nw=1 source.mp4
```
If this already matches, copy the source to `remotion/public/media/speaker.mp4`. If it does not, normalise it and copy `work/raw_cfr.mp4` there instead:
```bash
powershell -File <skill>/scripts/prepare_media.ps1 -InputVideo source.mp4 -WorkDir work -Fit crop -FocusX 0.5
```
**Take every frame number from `speaker.mp4`**, never from the original.

**Overview**, one picture per second, 10 per row (raise the 6 for videos longer than 60 s):
```bash
ffmpeg -i remotion/public/media/speaker.mp4 -vf "fps=1,scale=216:-2,tile=10x6" -frames:v 1 work/overview.jpg
```

**Existing cuts.** This lists candidates; multiply `pts_time` by 30 for the frame.
```bash
ffmpeg -i remotion/public/media/speaker.mp4 -an -vf "scale=270:-2,select='gt(scene,0.08)',showinfo" -f null -
```
Jump cuts on the same background score low, so the threshold is low and gives false hits such as fades. Confirm each one on consecutive frames. A cut is the **first frame of the new shot**:
```bash
ffmpeg -ss <seconds> -i remotion/public/media/speaker.mp4 -vf "scale=216:-2,tile=12x2" -frames:v 1 work/strip.jpg
```

**Also write down:**
- **Burned-in text or graphics:** first and last frame, and the highest row they touch. Look closely at the edges; thin bars are easy to miss.
- **Logos on clothing** that captions should not cover.
- **Headroom** above the hair. Words behind the speaker need about 200 px or more.
- **Colours in the room**, to choose an accent that stands out.

**Face box.** `face_track.py` writes `faceBox`, including hair, to `work/face.json`. Check `work/face.jpg`; raise the first number of `--hair` for tall hair.

---

## 3. Transcribe and correct

```bash
python <skill>/scripts/transcribe.py --audio work/voice16k.wav --language si \
  --model <fine-tuned-whisper> --model <second-whisper> --model <ctc-model> \
  --out work/transcript.json --review transcript_review.txt
```

- `--model` accepts a Whisper size (`small`, `medium`, `large-v3`), a Hugging Face id, or a local folder. The first model is the main result; the others vote on it. The default is `medium`.
- For English, one `large-v3` is usually enough. For less common languages, look on Hugging Face for a Whisper fine-tuned on the language plus a CTC model such as wav2vec2. Check each licence. For Sinhala, search the Hub for "whisper sinhala" and "wav2vec2 sinhala".
- Always pass `--language`. Automatic detection can pick a related language and produce fluent nonsense.
- `--initial-prompt "<names, brands>"` helps with proper names.
- Two or more models also write `work/transcript_compare.txt`. A CTC model also saves `work/ctc_logp.npy`, which step 4 can reuse.
- An existing review file is never replaced unless you pass `--force-review`, because it may hold corrections.

### The person corrects the text

**Do not skip this.** Speech models make errors, and in less common languages many. Published error rates come from clean test recordings; real videos with music, slang and mixed English do worse. You cannot judge a language by how plausible it looks.

```text
[03]  0:04.1 - 0:05.6
SRC:   <original script>
EDIT:  this will [??safe??] **two hours**
MAYBE: safe = save
```

Ask the user to:
1. change only the `EDIT` lines, to exactly what was said;
2. fix words marked `[??like this??]` and remove the marks;
3. put `*one star*` around accents and `**two stars**` around the few key words;
4. empty an `EDIT` line to leave it out.

Stars decide the rhythm of the whole edit. Aim for one key word every 3-5 seconds. If nothing is starred, key words are picked automatically, which is weaker.

If the user answers some questions in chat, put the answers in the file yourself, then search the rest of the text for the same word. Agree on **one spelling per word**.

### Languages and scripts

| On-screen text | Supported |
|---|---|
| Latin letters, including accents | Yes |
| Sinhala speech as Singlish (Sinhala in English letters) | Yes: drafted automatically, timed through the Sinhala source line |
| Sinhala script | Yes: a Sinhala font is included |
| Another script (Tamil, Devanagari, Arabic) | Transcription and alignment work. Add a font for it in `src/captions/fonts.ts` and choose it in `shapeWord` in `layout.ts` |
| Another language written in English letters | Text yes, timing no: with a model that writes another script, words are only placed between their neighbours. Use a CTC model that writes Latin letters, or show the original script |

Captions are always uppercase where the script has capitals.

---

## 4. Align the words

Speech-to-text timing is too loose for captions that hit on the word. Alignment times the **corrected** text against the sound.

```bash
python <skill>/scripts/align_words.py --audio work/voice16k.wav --text transcript_review.txt \
  --model <ctc-model> --emissions work/ctc_logp.npy --out work/words.json --status approved
```

- The model must be a CTC model for the spoken language. For English: `facebook/wav2vec2-base-960h`.
- `--status approved` means a person has checked the text. Otherwise leave it out; the later steps will warn you.
- `--lexicon work/lexicon.json` teaches a Sinhala model how English words sound: `{"pronounce": {"workout": ["<Sinhala spelling>"]}}`.
- Read the output. *Low confidence* words need a check by ear. *Speech without text* means a missing word. Numbers and symbols cannot be matched, so check their timing.
- Spot-check about 15 words. The target is within 2 frames of the audible start.

`words.json` holds `{"status", "words": [{"id", "si", "text", "start", "end", "confidence", "emphasis", "line"}]}` in seconds. `si` is the original-script word. To change text, edit the review file and align again. **Ids are positions**, so adding or removing a word shifts every later id: check the ids in `edit_notes.json` afterwards.

---

## 5. edit_notes.json

This is the only file you write by hand. It holds the facts about this video and your decisions. Every key is optional. [example-edit-notes.json](./example-edit-notes.json) is the complete file of a finished 80 s video with six scenes. Frames start at 0, and an `endFrame` is the first frame **after** the range.

```json
{
  "video": {"src": "media/speaker.mp4", "durationInFrames": 900},
  "theme": {"base": "#FFFFFF", "accent": "#FFD60A", "accent2": "#FF2BD6"},
  "safe": {"top": 200, "bottom": 380, "left": 70, "right": 120},
  "face_box": {"x": 300, "y": 200, "w": 500, "h": 600},
  "avoid": [{"x": 480, "y": 1130, "w": 160, "h": 60}],
  "cuts": [120, {"frame": 300, "transition": "whip", "direction": "left"}, {"frame": 420, "transition": "none"}],
  "hidden_regions": [{"startFrame": 500, "endFrame": 560, "hideBelowY": 1700}],
  "words": {"12": {"emphasis": 2, "style": "slam"}},
  "behind": [{"word": 51, "endFrame": 660}],
  "disable": []
}
```

| Key | Meaning |
|---|---|
| `video` | Defaults to `media/speaker.mp4`, 1080x1920, 30 fps. Length is read with ffprobe if you leave it out. `freezeUntil` (0-60) holds that frame from the start until it is reached, to cover a bad opening; the sound is not affected |
| `theme` | `base` normal words, `accent` key words, `accent2` offsets and echoes. Use `#RRGGBB` |
| `safe` | Distance from each edge that captions stay out of. The defaults clear the TikTok and Reels buttons |
| `safe_bottom` | `[{"startFrame", "endFrame", "bottom", "anchor"}]`: another bottom limit for phrases in that range. `anchor` is optional. Below about 380 the text may sit under the platform's buttons |
| `face_box` | Copy `faceBox` from `work/face.json`. Without it a centred speaker is assumed |
| `avoid` | Boxes, such as a shirt logo, that captions should not cover. Footage pixels |
| `cuts` | **Every** cut in the footage. A plain number lets the builder decide on an effect; `transition` is `whip`, `zoomblur`, `rgbsplit`, `flash` or `none`. Optional: `direction`, `durationInFrames` (2-24) |
| `hidden_regions` | Unwanted graphics in the footage: everything below a row (`hideBelowY`), or a box (`x`, `y`, `w`, `h`). The camera zooms until they are off screen |
| `words` | Per word id: `emphasis` (0, 1, 2), `style`, `anchor` (`chest`, `lower`), `break_before`, `join_next`, and `endFrame` for the last word of a phrase. Unknown keys are refused |
| `behind` | Word ids, or `{"word", "endFrame"}`, to put behind the speaker |
| `mattes` | `[{"startFrame", "endFrame", "src"}]`. Not needed when files are named `matte_<start>_<end>.webm` in `public/media/` |
| `scenes`, `glass_sweat`, `graphics` | See [Background scenes](#background-scenes) |
| `camera` | Your own segments. They replace the automatic camera in the shot they start in |
| `impacts` | Extra camera shakes, `{"frame", "strength"}` with strength above 0 and up to 1 |
| `sfx` | `files` and `gain_db` per moment (`slam`, `behind`, `stack`, `cascade`, `sweep`, `whip`, `zoomblur`, `rgbsplit`, `flash`), and `add` for extra cues |
| `disable` | `punch`, `push`, `reframe`, `impacts`, `transitions`, `sfx`, `behind`, `auto_emphasis` or a big style, for the whole video or as `{"effect", "startFrame", "endFrame"}` |
| `settings` | Fine tuning, such as `min_big_gap`, `max_words`, or `origin_y` (height the zoom grows from, in percent). The names and defaults are in `SETTINGS` in `build_edit_plan.py` |
| `comment` | Free text |

A region can be hidden only if a zoom of at most 1.35x reaches it: for `hideBelowY` that means row 1440 or lower. For anything higher, ask for cleaner footage or crop the source.

---

## 6. Build and validate edit_plan.json

Use the build and validate commands from `SKILL.md`. `--explain` prints each phrase with the reason for its style. The build has no randomness: the same input gives the same file.

Do not edit the plan by hand, since the next build replaces it. Change the notes. Reading it is useful:

| Field | Content |
|---|---|
| `version`, `video`, `theme`, `safe`, `faceBox`, `avoid` | Copied from the notes, with defaults |
| `phrases[]` | `id`, `startFrame`, `endFrame`, `style`, `anchor`, `words[]` (`text`, `startFrame`, `endFrame`, `emphasis`), sometimes `safeBottom` |
| `camera[]` | `startFrame`, `endFrame`, `type` (`punch`, `push`, `hold`), `fromScale`, `toScale`, `originX`, `originY` (percent) |
| `impacts[]` | `frame`, `strength` |
| `transitions[]` | `frame`, `type`, `durationInFrames`, `direction` |
| `sfx[]` | `frame` (when the hit is **heard**), `file`, `gainDb` |
| `mattes[]` | `startFrame`, `endFrame`, `src` |

All times are whole frames. Validator errors break the render or a hard rule and must be fixed. Warnings are about taste: read each one and decide. `--strict` makes warnings fail too.

---

## 7. Caption styles and look rules

| Style | Looks like | Use for |
|---|---|---|
| `pop` | Words pop in fast and clean | Everything that is not a key word |
| `slam` | The word flies at the viewer and lands with shake, echo and burst | The strongest claim, a shock, a number. Best up to 8 letters |
| `stack` | Lines of mixed size slide in from the sides | A key word that needs its two or three words of context |
| `sweep` | An accent box wipes in behind the word | Terms, product names, a calmer emphasis |
| `cascade` | Letters arrive one after another | One word of 4-12 letters spoken slowly |
| `behind` | A giant word between the background and the speaker | 2-4 peak moments in a video. Needs a matte |

The builder rotates the big styles and never repeats one twice in a row. Override it with `words.<id>.style` only when the meaning calls for it.

**Rules**
1. 1-3 words at a time. Two key words spoken together count as one.
2. Big effects on key words only, about one every 3-5 s. If everything is big, nothing is.
3. A word appears when it is spoken, or at most 2 frames later when the word before needs time to be read. Never show coming words dimmed; it spoils the punch. (A slam may fly in 2 frames early.)
4. Every phrase has an entry and an exit.
5. The key word is clearly larger than its neighbours. The layout aims for about 210 px against 128 px and does not go below 84 px unless there is no room.
6. Never cover the face. Captions sit on the chest, inside the safe area.
7. White plus one accent colour. Pick an accent that no large area of the footage already has.
8. Not every cut needs an effect. The builder uses about 60% and varies the type.
9. Everything is computed from the frame number: no `Math.random()`, `Date`, CSS animation or CSS transition.

**Sound:** one effect per visual hit, none on normal words. The rule of 1.0 s between effects belongs to `cutaway-promo` and does **not** apply here. The spacing rules for this mode are in section 6 of [audio-mastering.md](./audio-mastering.md).

---

## 8. Words behind the speaker

1. Choose 2-4 short, strong words with free space above the hair and little hand movement near the head.
2. List them under `behind`. A word stays 24 frames unless you set `endFrame`; the next words play in front meanwhile. Stay inside one shot.
3. Build with `--matte-requests work/matte_requests.json`. Until a matte exists, the word gets another style and you see a warning.
4. For each request, run:
   ```bash
   python <skill>/scripts/matte_rvm.py --input remotion/public/media/speaker.mp4 --range 600:660 \
     --crop-bottom 1088 --out remotion/public/media/matte_600_660.webm
   ```
   `--crop-bottom` skips the rows below it. The word stands near the top of the frame, so about 1100 is safe and faster.
5. Build and validate again, then look at the hair edges in the QA strips.

**Time:** without an NVIDIA GPU, plan for about 1 minute or more per second of video. Measured on a 4-core laptop: 56-74 s per second with `--crop-bottom 1088`. `--backbone mobilenetv3` is a lighter model with rougher edges.

The ONNX weights download on first use and are checked by checksum. No other setup is needed on a CPU. On an NVIDIA GPU the script uses PyTorch and also needs the RVM code in `models/rvm_code/` and `rvm_resnet50.pth` in `models/`; `--engine onnx` avoids that. Robust Video Matting is **GPL-3.0** and is not bundled.

---

## Mixed scripts

Native words in their own letters, English words in Latin letters, in the same phrase. Ask which the user wants before building: all romanized, or mixed.

1. Align as usual. `words.json` then holds both spellings of every word.
2. `python <skill>/scripts/mix_scripts.py --words work/words.json --out work/words_mixed.json --check mixed_check.txt`
3. **STOP: someone who reads the language checks `mixed_check.txt`.** They corrected the romanized line before, not this one. Correct single words with `--set <id>=<word>` and run it again from `words.json`.
4. Use `work/words_mixed.json` as `--words` for the builder, the validator and `write_srt.py`.

Ids and times stay the same, so `edit_notes.json` still fits. Sinhala uses Gemunu Libre ExtraBold beside Anton for Latin, drawn 1.25x larger to look equally tall. Letter effects split by grapheme cluster, so conjuncts stay whole.

---

## Background scenes

For a few seconds the room disappears and an animated scene plays behind the cut-out speaker. About 6 scenes in 80 s is plenty. Show a sample with one scene before making the other cut-outs, because the cut-outs take the most time.

```json
"scenes": [{"kind": "research", "startFrame": 1149, "endFrame": 1236, "beats": [95, 99], "labels": ["Journal"]}],
"glass_sweat": [{"startFrame": 47, "endFrame": 104}],
"graphics": [{"kind": "scale", "word": 113, "beats": [113, 116], "endFrame": 1440}]
```

| Key | Kinds | Notes |
|---|---|---|
| `scenes` | `fire`, `heatice`, `water`, `research`, `battery`, `habits` | Full-frame background. `beats` are **word ids**. May not cross a cut or overlap another scene. Without a covering `full_<start>.webm` it is left out with a warning |
| `glass_sweat` | - | Water drops running down the lens, in front of everything but the captions. No cut-out needed. Keeps clear of a centred face |
| `graphics` | `scale`, `battery`, `paper`, `checklist`, `sweat`, `flame`, `splash` | Small drawing beside the head, placed with `--face`. Looks weaker than a scene; use it for what no scene covers |

What each beat does and good lengths: `src/scenes/README.md` and `src/graphics/README.md` in the starter. For another topic, write a new scene component in `src/scenes/`, add its kind to `SceneKind` in `types.ts`, to `SceneLayer.tsx`, and to the kinds in `build_edit_plan.py` and `validate_edit_plan.py`. Show only what is said: no invented numbers, findings or logos. The included scenes suit fitness and health; for other topics reuse one only if it truly fits what is said.

**Colours:** `research` and `habits` follow `theme.accent` and `theme.accent2`. Fire, ice, water and the draining battery keep natural colours, because those carry the meaning.

**Font:** Anton for Latin and Gemunu Libre for Sinhala. To use a brand font, change it in `src/captions/fonts.ts`, then check all phrases again, since widths change.

### Full-body cut-out

The matte must hold the whole person, both arms, and anything in front of them such as a microphone, but no chair.

```bash
python <skill>/scripts/matte_rvm.py --input remotion/public/media/speaker.mp4 --range 1146:1240 --rgb clean \
  --body-points work/points_1146.json --body-cache work/sam_1146.npy --body-step 8 --hair-line 690 \
  --prop-mask work/prop_mic.png --prop-mask work/prop_cable.png --prop-frame 122 \
  --out remotion/public/media/full_1146.webm
```

- Start 3-5 frames before the scene and end 4 after it, inside one shot.
- `--body-points`: pixel positions on the **first frame of the range**. Look at that frame and choose 6-12 in all: `body` on face, shirt, both forearms, hands and trousers, `not_body` on the chair, the wall and the gap between arm and body. If a bit of chair stays, mark it with a `clear` polygon (or `clear_dark` where skin may pass). If a hole appears in dark clothes, put a `solid` box there.
  ```json
  {"body": [[530, 560], [400, 1150], [60, 1050], [1000, 1080], [500, 1500]],
   "not_body": [[120, 825], [1000, 700], [845, 1480]],
   "solid": [[200, 1000, 700, 1890]],
   "clear": [[[0, 700], [284, 700], [200, 814], [0, 893]]]}
  ```
- `--prop-mask`: a 1080x1920 PNG, white on black with a 1 px soft edge, drawn over the frame given by `--prop-frame`. Use one file for each part that can move by itself: microphone, arm, cable. With a fixed camera the same masks serve every range.
- `--hair-line`: a row just below the hair, at about ear or mouth height. Above it only RVM decides, which keeps curls.
- Check about 6 frames per range over a plain bright colour: hair, fast hands, collar, the gap under the arm.
- **Time on a 4-core CPU:** 94 frames in 4.5 minutes plus about 9 s for every 8th frame. `--body-step 1` is slightly cleaner but took 10-14 s per frame.

Bundle again after adding cut-outs. Scenes are drawn with WebGL: render with `--gl=angle`, which is already in the config.

---

## 9. Sample, approval and QA

In `remotion/`, render 6-8 seconds that contain a key word, a cut and normal phrases:
```bash
npx remotion render src/index.ts SubtitlesFx ../work/sample.mp4 --frames=0-219
```
Show it **with sound** and wait for approval. Changing the look now costs one short render; later it costs the full render and QA again. For quick drafts add `--scale=0.5`.

Then check the motion:
```bash
python <skill>/scripts/qa_motion.py --project remotion --notes work/edit_notes.json --out work/qa
```
It measures caption position, blinking, jitter, picture edges and hidden regions, and writes strips of consecutive frames as `work/qa/sheet_*.jpg`. Exit code 1 means an error. **Look at the sheets as well:** the script cannot judge taste, matte edges or readability. Details are in [qa-and-verification.md](./qa-and-verification.md#2-subtitles-fx-motion-qa).

Useful options: `--range 300 520`, `--only full`, `--kinds hit transition`, `--thorough` (every frame), `--reuse-bundle` (only the plan has changed, not code or media).

---

## 10. Full render in parts

A long render can stop halfway. Render muted parts of about 600 frames, render the sound once, and join them without re-encoding.

In `remotion/`. The range in `--frames` **includes** its last frame:
```bash
npx remotion bundle src/index.ts --out-dir=../work/render/bundle
npx remotion render ../work/render/bundle SubtitlesFx ../work/render/part_01.mp4 --frames=0-599 --muted
npx remotion render ../work/render/bundle SubtitlesFx ../work/render/part_02.mp4 --frames=600-1199 --muted
npx remotion render ../work/render/bundle SubtitlesFx ../work/render/mix.wav --codec=wav
```
Continue to the last frame, `durationInFrames - 1`. List the parts in `work/render/parts.txt`:
```text
file 'part_01.mp4'
file 'part_02.mp4'
```
In the project folder:
```bash
ffmpeg -f concat -safe 0 -i work/render/parts.txt -i work/render/mix.wav -map 0:v:0 -map 1:a:0 -c copy output/render.mov
python <skill>/scripts/master_audio.py master-mp4 --input output/render.mov --output output/final.mp4
```

- **`--muted` is essential.** A part with sound is slightly longer than its picture, so each join would shift the frames after it.
- The bundle is a copy. After any change to code, plan or media, bundle again and render every affected part again.
- Render all parts with the same settings, or the join will fail or show.
- Use `.mov` for the joined file, because it holds the uncompressed sound until `master-mp4` encodes it once.
- Check the frame count (section 4 of [qa-and-verification.md](./qa-and-verification.md)).

### Subtitle file

```bash
python <skill>/scripts/write_srt.py --plan remotion/public/edit_plan.json --words work/words.json --out output/final.srt
```
This joins the short phrases into subtitles of about 1-3 s with at most 2 rows of 42 characters (`--width`, `--min-seconds`, `--max-seconds`). Words behind the speaker keep their spoken place. With `--words` it stops if any word differs from `words.json`. Run it again after every change to the plan. Do not burn it in or switch it on by default: the captions are already in the picture.

### Render settings

`remotion.config.ts` sets H.264, CRF 17, BT.709, JPEG frames at quality 92, one browser tab, and the graphics chip.

| Setting | Effect measured on a 4-core laptop |
|---|---|
| `--gl=angle` (in the config) | Blur-heavy transitions about 3-5 times faster than without the graphics chip. If it gives errors, use `--gl=swangle` |
| `--concurrency=1` (in the config) | Computer stays usable. 220 frames in about 2 min 10-25 s |
| `--concurrency=2` / `3` / `4` | 120 frames in 41 s / **28 s** / 37 s. All cores was slower than one fewer |
| `<Video>` from `@remotion/media` (in the starter) | Several times faster than `OffthreadVideo`, and keeps matte colours exact |

These are single runs, and other programs were partly active, so use them as a guide. On your computer, time 120 frames at two or three values before a long render: `--frames=300-419 --concurrency=3`.

---

## 11. Common problems

| Problem | Cause and fix |
|---|---|
| Words appear early or late | Text changed after alignment, or timing came straight from speech-to-text. Run `align_words.py` again. If everything is shifted, check that voice and footage start together |
| `edit_notes.json refers to word ids that do not exist`, or the wrong word is big | Ids moved after a text change. Update the notes |
| Phrases flash by | Very fast speech. Join words with `join_next`, or raise `min_phrase` in `settings` |
| Everything feels equally loud | Too many two-star words. Lower some to one star, or set `emphasis` to 1 |
| Key word became an accent | A stronger key word is within 60 frames. The builder prints which. Choose one, or force it in `words` |
| Burned-in text still shows | The region starts too late, ends too early, or its row is too low. Measure on consecutive frames and widen it |
| Picture jumps in size within a shot | A cut is missing from `cuts`, or a custom `camera` segment does not meet its neighbours |
| `no matte covers frames ...` | Create the matte for the printed range, name it `matte_<start>_<end>.webm`, and build again |
| Hair changes colour when a matte starts | The matte was played with `<OffthreadVideo transparent>`. Use `<Video>` from `@remotion/media`, as in the starter |
| Dark fringe or word visible through hair | Try a shorter range in one shot, or move the effect to a calmer moment. Do not mask it with blur |
| `Unknown sound effect` | The file is not in `public/sfx/manifest.json`. Add an entry |
| `Could not load public/edit_plan.json` | Build the plan first |
| Render waits, then fails on fonts | No internet, or Google Fonts is blocked. Run `doctor.py` |
| Old text or plan in the output | An old bundle was rendered. Bundle again |
| Frames shift after joining parts | A part was rendered without `--muted` |
| Final file too quiet or too loud | `limit-mp4` was used. Use `master-mp4` |
| Browser tab crashes | Lower `--concurrency`, close other programs, and render that part again |
