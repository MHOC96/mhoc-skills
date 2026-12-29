# Scenes

Full-frame animated backgrounds behind the cut-out speaker. One component per `kind`, listed in `scenes` in the plan. A scene paints an opaque 1080x1920 picture on every frame of its range; the scene layer does the reveal, the return, the matte and the camera.

- `beats` are absolute frames. A move starts on its beat.
- The head covers about x 285-715, y 180-800, so the action is at the sides and above the head.
- Text comes from the spoken words only. Never invent findings, numbers, names or logos.

## research

A dark library. Good length 80-120 frames.

| beat | what happens |
| --- | --- |
| 0 | Fast flight between the shelves. Pages fly in from depth on both sides; the large one passes his head and settles after about 14 frames |
| 1 | A highlighter sweeps across one line in 12 frames, passing behind his head. It appears 7 frames earlier. Default: beat 0 + 36 |

`labels[0]` is the heading of the large page: one short word, 6-9 letters. The hair hides the lower middle part of it. Without a label the heading is plain bars.

## battery

A battery wider than his shoulders. Good length 55-90 frames.

| beat | what happens |
| --- | --- |
| 0 | Battery rises, full, in yellow light. It is settled after about 10 frames |
| 1 | The fourth of five bars breaks; the last one pulses in red alarm light. Default: beat 0 + 48 |

Bars break at four equal steps from beat 0 to beat 1; good places for hit sounds. The light goes yellow, orange, red, and cracks in dry earth spread. Leave at least 12 frames after beat 1.

## habits

Four panels around him and a ring that closes one quarter per panel. The order is fixed.

| beat | panel | place | light |
| --- | --- | --- | --- |
| 0 | plate and fork | top left | amber |
| 1 | dumbbell | top right | pink |
| 2 | shoe | lower left | orange-red |
| 3 | moon | lower right | blue night with stars |

A panel lands about 4 frames after its beat and gets its tick 10 frames after it. Leave at least 25 frames after beat 3; with less, the last tick comes sooner. Start the scene about 8 frames before beat 0 so that the ring can open.

## fire

Good length 45-90 frames.

| beat | what happens |
| --- | --- |
| 0 | Embers and a low glow in the dark |
| 1 | A wall of flame surges up; it passes his head after about 4 frames. Default: beat 0 + 20 |

## heatice

Good length 70-100 frames. The top stays calm, so a giant `behind` word on beat 1 works well.

| beat | what happens |
| --- | --- |
| 0 | Rings of heat pulse from behind his head and swell |
| 1 | A cold front freezes the picture piece by piece, then snow crystals grow at the sides. Default: beat 0 + 43 |

## water

Good length 40-80 frames.

| beat | what happens |
| --- | --- |
| 0 | Waves rise at both sides, crash behind his head and swallow the camera |
| 1 | Under water; glowing + and - ions float up. Default: beat 0 + 18 |

## GlassSweat

Not a scene: set by `glass_sweat` in edit_notes.json. Drops pop up on the lens and a few run down. Good length 45-90 frames. The area kept clear of drops is made for a centred face; change it in `GlassSweat.tsx` if the speaker sits elsewhere.
