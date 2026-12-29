# Audio Sourcing, Mastering & Dynamic Mixing

Complete audio pipeline specification for `talking-head-cutaway-promo`. Use [master_audio.py](../scripts/master_audio.py) for FFmpeg-only processing — never synthesize music beds in Python.

**Which sections apply**

| | Cutaway promo | Subtitles FX |
|---|---|---|
| Music | sections 1, 2, 4 | none |
| Voice | cleaned voice from Stage 1 | section 6 |
| Effects | section 3 | section 6 |
| Final pass | section 5 | section 5 (`master-mp4`) |

`python ./scripts/master_audio.py measure --input <file>` prints loudness, true peak and LRA of any file.

---

## 1. Soundtrack Sourcing & Screening

Match music genre directly to the target audience and emotional arc. Avoid defaulting to flat ambient, dark tech, or monotonous trap beds for energetic or uplifting promos.

Search commercial-licensed free libraries (such as Mixkit Free Stock Music) across uplifting categories:
- `pop`, `uplifting`, `inspirational`, `motivational`, `indie-pop`, `upbeat`, `happy`, `corporate`

### Candidate Screening Gates (Probe 5–8 Tracks)
1. **Duration `>= videoDurationSec`** — prevents awkward mid-video loops.
2. **BGM dynamic range `LRA >= 4.0`** — alive momentum and contrast.
   > **Important:** `LRA >= 4.0` applies to the **standalone BGM track**, not the final speech-dominated mix (compressed voiceover pulls final video `LRA` down to `~2.5-3.0 LU`, which is normal).
3. **Zero distracting vocals** across the spoken window (`0..speechEndSec`).
4. **Energy arc** — bonus if a natural breakdown or riser lands right before the dramatic pivot / scarcity beat.
5. **Save top 3 audition clips** (`20s intro + 0.4s silence + 20s mid`, `48 kHz` stereo `192 kbps` MP3):
   ```bash
   python ./scripts/master_audio.py audition \
     --input raw_track.mp3 --mid-start 36 --output work/audio/audition/1_track.mp3
   ```

---

## 2. BGM Mastering (FFmpeg Two-Pass `loudnorm`)

Apply a gentle vocal pocket cut at `2200 Hz`, short fade-in, smooth `2.0s` fade-out, and two-pass `loudnorm`:

```text
equalizer=f=2200:t=q:w=1.0:g=-3.0,
afade=t=in:st=0:d=0.08,
afade=t=out:st=<duration-2.0>:d=2.0
→ loudnorm=I=-13:TP=-1.5:LRA=11  (auto-retry TP=-2.0 if decoded MP3 exceeds -1.0 dBTP)
→ 48 kHz stereo 256 kbps MP3
```

Command:
```bash
python ./scripts/master_audio.py bgm \
  --input raw_track.mp3 \
  --output remotion/public/audio/bgm_promo.mp3
```

Lossy MP3 encoding introduces inter-sample peak overshoot, so `master_audio.py` automatically measures the encoded MP3 and re-renders at `TP=-2.0` if needed to guarantee decoded peak `<= -1.0 dBTP`.

---

## 3. Organic Foley SFX

Use only real recorded organic SFX (no harsh electronic beeps or chimes):
- Soft air whoosh (scene shifts)
- Fast arrow/whip whoosh (sharp cutaway snaps)
- Marker/pen swipe (slash/underline beats)
- Page turn (book/card fan series)
- Camera shutter click (real proof/review reveals)
- Deep bass impact (pivot/scarcity and outro hits)
- 1 soft organic light-pop (centroid `< 1 kHz`, tight ~`0.15-0.16s` trim) for key reveal/caption accents

Master each SFX to `48 kHz` stereo `pcm_s16le`, peak `-1.5 dBFS`:
```bash
python ./scripts/master_audio.py sfx \
  --input raw_pop.wav \
  --output remotion/public/audio/sfx_soft_pop.wav \
  --start 0.008 --end 0.165 --fade-in 0.003 --fade-out 0.030 --peak-db -1.5
```

`sfx` measures the peak after converting to stereo, so mono sources reach the requested level too.

### Cue Spacing Rule (cutaway promo only)
Calm promos need air between effects. Subtitles FX has its own spacing rules in section 6.
- Keep **`>= 1.0s` start-to-start clearance** between non-burst SFX cues.
- Only intentional rapid bursts may sit closer (for example: 3 rapid page flips `0.50s` apart, or 2 consecutive shutter clicks `0.43s` apart).
- Shift an overlapping accent cue slightly (or drop it) if it lands `< 1.0s` after a whoosh or boom.
- Record source URLs, licenses, trim windows, gain, duration, and measured peaks in `credits.json`.

---

## 4. Pause- & Transition-Aware Mix (in Remotion)

Compute BGM volume per frame **in dB** (perceptually linear) before converting via `Math.pow(10, db / 20)`:
- **Speech bed:** `-14.5 dB`
- **Outro swell:** `-4.5 dB` interpolated across `[outroStart - 0.45s, outroStart + 0.55s]`
- **Master fades:** `0.45s` `outCubic` fade-in, `1.0s` `inOutCubic` fade-out
- **Speech-gap lifts:** Precompute gaps `>= 0.35s` between consecutive transcript words and smoothly lift `+2.8 dB` (`0.14s` attack, `0.22s` release, `inOutCubic`).
- **Transition lifts:** Lift `+2.6 dB` across `[sceneStart - 0.18s, sceneStart + 0.26s]` on major section entries.
- **Pre-drop tension dip:** Before the main pivot/scarcity bass hit, dip `-4.5 dB` over `[pivotStart - 0.65s, pivotStart + 0.22s]` with full hold across `[pivotStart - 0.45s, pivotStart - 0.0833s]`.
- Yield gap/transition lifts cleanly by multiplying by `(1 - dipFactor) * (1 - swellProgress)` so there is zero pumping.

---

## 5. Final Loudness & True-Peak Pass

Even when voice, SFX, and BGM stems are individually safe, summed transients can exceed `-1.0 dBTP` and distort after Instagram/TikTok/Shorts AAC re-encoding. Finish every render with `master-mp4`:

```bash
python ./scripts/master_audio.py master-mp4 \
  --input output/promo.mp4 \
  --output output/promo_final.mp4
```

It sets the gain for `-14 LUFS`, limits true peaks at 192 kHz, encodes AAC, measures the **encoded** audio, and repeats until it passes. The video stream is copied and its checksum compared. It prints the measured values and exits with code 1 if loudness is more than `0.5 LU` off, the true peak is above `-1.0 dBTP`, or the video changed.

If `largest_peak_reduction_db` is above about `4`, the limiter is working hard: lower the loudest effects and render again.

`limit-mp4` is the older pass. It only limits peaks and does **not** correct loudness; use it when the loudness is already right.

> `alimiter` delays audio by its attack time unless `latency=1` is set. Both commands set it. Add it to any limiter you write by hand.

---

## 6. Subtitles FX Mode: Voice + Punchy Effects

### Voice
```bash
python ./scripts/master_audio.py voice \
  --input source.mp4 --output remotion/public/media/voice.wav
```
Writes 48 kHz stereo at `-16 LUFS` with peaks at `-4 dBTP`: a 30 Hz rumble filter, 2:1 compression and light limiting. That leaves room for effects before the final pass. Duration is unchanged and there is no time shift.

- Do not add a denoiser by habit. Measure the gap between speech and pauses first; above about 30 dB, leave the voice alone.
- `afftdn` delays audio by about 25 ms. If you add any filter, cross-correlate the result with the source and correct the shift.
- A 70 Hz high-pass visibly alters the waveform of a low voice for almost no gain in cleanliness.

### Effect files and the manifest
`public/sfx/manifest.json` holds one entry per file. Lay each file out so its audible hit falls on an exact frame: `hitFrames / fps` seconds from the start.

| Field | Meaning |
|---|---|
| `hitFrames` | Frames from file start to the hit |
| `peakDb`, `loudnessDb` | Peak, and K-weighted loudness of the loudest 100 ms |
| `suggestedGainDb` | Starting gain, set against the voice level |
| `duckDb` | How far the effect drops while a word is spoken |
| `origin`, `sources` | `cc0`, `generated` or `recorded+generated`, and what it was made from |

A cue is `{frame, file, gainDb}`. **`frame` is the frame where the hit is heard**, the same frame as the visual hit. The sound layer starts the file `hitFrames` earlier, so never subtract the offset in the plan.

### Spacing and stacking
The 1.0 s rule does not apply here. Use these limits instead:

| Situation | Rule |
|---|---|
| Two separate effects | at least 6 frames (0.2 s) between hits |
| Big effects (`impact`, `sub_drop`, `whoosh_heavy`, `riser_short`) | about one every 3-5 s, on key words or cuts only |
| Layers meant as one hit | same frame, at most 3 files, e.g. `riser_short` + `impact` + `sub_drop` |
| Letter-by-letter ticks | at least 4 frames apart (closer ones are dropped as duplicates), 4 dB under the suggested gain |
| Normal words | no effect; a sound on every word is tiring |

The sound layer enforces the worst cases: hits within 3 frames count as one stack (second hit -3 dB, third -6 dB, the rest dropped), a duplicate file in a stack is dropped, a tail drops 6 dB when the next effect hits, and no effect peaks above `-8 dBFS`.

### Effects and speech
Never pump the voice. The effect keeps full level from one frame before its hit to two frames after, then fades down by `duckDb` over 3 frames while words are spoken. Keep gain steps under about 2 dB per frame: Remotion holds volume constant within a frame, so larger steps can click.

### Sources
- Use sounds whose licence page clearly allows commercial use without an account; prefer CC0. Record file URL, licence page, author and checksum in `credits.json`.
- Two that worked with scripted downloads: the sounds at `remotion.dev/docs/sfx` whose page says "Creative Commons 0" (several others there are memes with no stated licence: skip them), and the sounds in the `KenneyNL` starter kits on GitHub.
- Respect a site that blocks scripts or asks automated tools to stay away. Ask the user to download from it instead.
- Generating noise whooshes, sub drops, risers and glitches is fine. Label them `generated`.

### Checks
1. Subtract `voice.wav` from the rendered mix. What remains is the effects alone: confirm each hit's frame and that the rest is silent.
2. Look at a spectrogram of every effect: one clear onset, no hard edge at start or end.
3. Run `master-mp4` and confirm it passes.
4. Listen once on a phone speaker. Measurements cannot judge tone or taste, and deep subs are nearly silent on phones.
