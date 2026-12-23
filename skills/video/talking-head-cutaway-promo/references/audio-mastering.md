# Audio Sourcing, Mastering & Dynamic Mixing

Complete audio pipeline specification for `talking-head-cutaway-promo`. Use [master_audio.py](../scripts/master_audio.py) for FFmpeg-only processing — never synthesize music beds in Python.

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

### Cue Spacing Rule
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

## 5. Final Platform-Safe True-Peak Pass

Even when voice, SFX, and BGM stems are individually safe, summed transients can exceed `-1.0 dBTP` and distort after Instagram/TikTok/Shorts AAC re-encoding. Always run a lossless-video limiter pass (~2 seconds):

```bash
python ./scripts/master_audio.py limit-mp4 \
  --input output/promo.mp4 \
  --output output/promo_final.mp4
```

Equivalent direct FFmpeg command:
```bash
ffmpeg -y -i output/promo.mp4 -c:v copy \
  -af "alimiter=limit=0.87:attack=3:release=50:level=false" \
  -c:a aac -b:a 256k -ar 48000 -movflags +faststart \
  output/promo_tmp.mp4
```
Replace the original only after verifying `ffprobe` + `loudnorm` pass (`-13.5` to `-14.5 LUFS`, `<= -1.0 dBTP`).
