# Graphics

Small illustrations of what is being said. One component per `kind`, listed in `graphics` in the plan.

- `x`, `y` = centre in output px. `size` = full width of the box. Allow about 5% outside it while a move overshoots.
- `beats` are absolute frames. A move starts on its beat.
- `endFrame` is the first empty frame. Every kind here collapses over the last 6 frames, so keep the last beat at least 15 frames before it.
- Text comes from the spoken words only. Never invent findings, numbers, names or logos.

## paper

A research page, then a second one on top. Good size 230-340 px, at least 60 frames.

| beat | what happens |
| --- | --- |
| 0 | Page 1 slides in from the nearer side edge, tilts, settles in about 12 frames |
| 1 | A marker highlights one line in 9 frames. The pen appears 5 frames earlier |
| 2 | Page 2 falls on top; contact is 4 frames later (put the hit sound there) |
| 3 | Optional: the marker highlights a line on page 2 |

`labels[0]` and `labels[1]` are the page headings: 1-2 words each at 240 px. Without a label the heading is plain bars.

## scale

A bathroom scale. No numbers. Good size 240-340 px.

| beat | what happens |
| --- | --- |
| 0 | Scale drops in; contact is 5 frames later (hit sound), and the needle jumps to heavy |
| 1 | A water drop leaves, the needle swings down, yellow down arrow |
| 2 | A water drop falls back in; 5 frames later it lands, the needle swings up, pink up arrow |

A beat before `startFrame` is a state already reached. To show the scale again later, repeat the first two beats: it drops in with the needle already down. Leave out beat 2 if the weight does not return in this range.

## battery

Good size 240-320 px.

| beat | what happens |
| --- | --- |
| 0 | Battery pops in and fills up in about 7 frames |
| 1 | Starts to drain. Three bars go one by one, evenly spaced up to beat 2 |
| 2 | Only the red bar is left, pulsing. Default: beat 1 + 24 frames |

It shivers for about the last 20 frames.

## checklist

Four icon tiles, one per beat, always in this order: plate (calorie deficit), dumbbell (resistance training), shoe (daily steps), moon (sleep). Each tile gets its tick 9 frames after its beat.

Optional extra field `layout` in the plan entry. `size` is always the width.

| layout | height | use |
| --- | --- | --- |
| `grid` (default) | 1 x size | 2 x 2; best from 240 px |
| `column` | 4.27 x size | narrow strip beside the head; best at 150-190 px |
| `row` | 0.25 x size | under the captions; best from 600 px |

## sweat, flame, splash

Size 240-420 px. The exit takes about 6 frames.

| kind | beat 0 | beat 1 (optional) | length |
| --- | --- | --- | --- |
| `sweat` | Drops burst out, three cling and run down | - | 40 frames or more |
| `flame` | Lights small, or at full size if there is no beat 1 | Blazes up | 15 or more after the blaze |
| `splash` | A water crown bursts | Bubbles with + and - rise | 40 or more with bubbles |

These three look like stickers next to a real scene. Prefer `glass_sweat`, `fire` and `water` where a cut-out is possible.
