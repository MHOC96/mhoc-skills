#!/usr/bin/env python3
"""Motion QA for the subtitles-fx mode: frame strips to look at, plus automatic checks.

    python qa_motion.py --project remotion --notes work/edit_notes.json --out work/qa

Renders three views of the composition (bundled once, one browser):
  full      consecutive frames around every hit, exit, transition and hidden
            region, laid out as labelled strips in contact sheets
  captions  captions alone, to measure size, position, blinking and jitter
  probe     a test pattern through the real camera and transitions, to prove
            that no edge and no hidden row is ever visible

Useful options:
  --range 300 520          only this part of the video
  --only full captions     only these views
  --kinds transition hit   only these strips
  --thorough               measure every single frame, not only key frames
  --reuse-bundle           skip bundling when only the edit plan has changed

Exit code 1 when a check fails. Needs numpy and Pillow; Node runs from the project folder.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

VIEWS = ("probe", "captions", "full")
KINDS = ("hit", "exit", "phrase", "transition", "hidden", "graphic", "scene", "flagged")
DOTS = ((0.30, 0.30), (0.70, 0.60))  # centres of the probe dots, as in SubtitlesFx.tsx

# Limits. Positions and sizes are in output pixels, brightness in 0-255.
SAFE_TOLERANCE = 4
FACE_TOLERANCE = 0.004      # share of the face box that settled captions may touch
JITTER = 7                  # one-frame jump of a settled caption
CAMERA_JUMP = 14            # one-frame jump of the picture outside planned moves
FLASH = 9                   # one-frame change in brightness
SETTLE = 7                  # frames until a word and its particles are at rest
EXIT = 6                    # longest exit animation

RENDERER = r"""
import {bundle} from "@remotion/bundler";
import {openBrowser, renderFrames, selectComposition} from "@remotion/renderer";
import {existsSync, mkdirSync, readFileSync, copyFileSync, writeFileSync} from "node:fs";
import path from "node:path";

const job = JSON.parse(readFileSync(process.env.QA_JOB, "utf8"));
if (job.reuse && existsSync(path.join(job.bundle, "index.html"))) {
  copyFileSync(path.join("public", job.planFile), path.join(job.bundle, "public", job.planFile));
  console.log("[qa] Reusing the bundle; the edit plan is refreshed.");
} else {
  console.log("[qa] Bundling once...");
  await bundle({entryPoint: path.resolve(job.entry), publicDir: path.resolve("public"), outDir: job.bundle});
}
// A browser tab can crash on a busy computer. Frames already on disk are kept
// and only the rest is rendered again, up to three attempts per view.
const chromiumOptions = {gl: job.gl};
let browser = await openBrowser("chrome", {chromiumOptions});
let failed = 0;
for (const pass of job.passes) {
  const inputProps = {planFile: job.planFile, view: pass.view, hiddenRegions: job.hidden};
  const file = (frame) => path.join(pass.dir, `${frame}.${pass.format}`);
  mkdirSync(pass.dir, {recursive: true});
  const t0 = Date.now();
  let done = 0;
  for (let attempt = 1; attempt <= 3 && !failed; attempt++) {
    try {
      const composition = await selectComposition({serveUrl: job.bundle, id: job.composition, inputProps, puppeteerInstance: browser});
      const frames = pass.frames.filter((f) => f < composition.durationInFrames && !existsSync(file(f)));
      if (frames.length === 0) break;
      await renderFrames({
        composition, inputProps, serveUrl: job.bundle, puppeteerInstance: browser, frames,
        imageFormat: pass.format, ...(pass.format === "jpeg" ? {jpegQuality: 90} : {}), scale: job.scale,
        concurrency: job.concurrency, chromiumOptions, muted: true, outputDir: null, timeoutInMilliseconds: 120000,
        onStart: () => undefined,
        onFrameUpdate: () => undefined,
        onFrameBuffer: (buffer, frame) => {
          writeFileSync(file(frame), buffer);
          done += 1;
          if (done % 50 === 0 || done === pass.frames.length) {
            console.log(`[qa] ${pass.view}: ${done}/${pass.frames.length} frames, ${((Date.now() - t0) / 1000).toFixed(0)} s`);
          }
        },
      });
      break;
    } catch (err) {
      console.error(`[qa] Attempt ${attempt} on the ${pass.view} view stopped: ${err?.message ?? err}`);
      if (attempt === 3) failed = 1;
      await browser.close({silent: true}).catch(() => undefined);
      if (!failed) browser = await openBrowser("chrome", {chromiumOptions});
    }
  }
}
await browser.close({silent: true}).catch(() => undefined);
process.exit(failed);
"""


class Findings:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, level: str, frame: int, check: str, message: str) -> None:
        self.items.append({"level": level, "frame": int(frame), "check": check, "message": message})

    def error(self, frame: int, check: str, message: str) -> None:
        self.add("error", frame, check, message)

    def note(self, frame: int, check: str, message: str) -> None:
        """Expected behaviour, listed so it can be looked at."""
        self.add("note", frame, check, message)

    def warn(self, frame: int, check: str, message: str) -> None:
        self.add("warning", frame, check, message)


def runs(frames: list[int]) -> list[tuple[int, int]]:
    """[3,4,5,9] -> [(3,5),(9,9)]"""
    out: list[list[int]] = []
    for f in sorted(set(frames)):
        if out and f == out[-1][1] + 1:
            out[-1][1] = f
        else:
            out.append([f, f])
    return [(a, b) for a, b in out]


def span(a: int, b: int) -> str:
    return f"frame {a}" if a == b else f"frames {a}-{b}"


# ---------------------------------------------------------------- what to render


def settle(phrase: dict) -> int:
    """A cascade spreads its letters over up to 8 frames, then the last one still has to land."""
    return 12 if phrase["style"] == "cascade" else SETTLE


def hero(phrase: dict) -> dict:
    return max(phrase["words"], key=lambda w: w["emphasis"])


def strips(plan: dict, regions: list[dict], samples: int) -> list[dict]:
    out = []

    def add(kind: str, title: str, frames) -> None:
        out.append({"kind": kind, "title": title, "frames": list(frames)})

    for p in plan["phrases"]:
        if p["style"] != "pop":
            word = hero(p)
            h = word["startFrame"]
            add("hit", f"{p['id']} {p['style']} '{word['text']}'", range(h - 3, h + 9))
            add("exit", f"{p['id']} {p['style']} exit", range(p["endFrame"] - 8, p["endFrame"] + 4))
    pops = [p for p in plan["phrases"] if p["style"] == "pop"]
    step = max(1, math.ceil(len(pops) / samples)) if samples else 0
    for p in pops[::step] if step else []:
        text = " ".join(w["text"] for w in p["words"])
        a, b = p["startFrame"], p["endFrame"]
        frames = range(a - 1, b + 1) if b - a <= 11 else [*range(a - 1, a + 6), *range(b - 4, b + 1)]
        add("phrase", f"{p['id']} pop '{text}'", frames)
    for t in plan["transitions"]:
        add("transition", f"{t['type']} at cut {t['frame']}", range(t["frame"] - 6, t["frame"] + 6))
    for r in regions:
        a, b = r["startFrame"], r["endFrame"]
        add("hidden", f"hidden region {a}-{b}: first frames", range(a - 6, a + 6))
        add("hidden", f"hidden region {a}-{b}: last frames", range(b - 6, b + 6))
    for s in plan.get("scenes", []):
        a, b = s["startFrame"], s["endFrame"]
        moments = {f for beat in s["beats"] for f in (beat, beat + 6, beat + 14) if a + 9 < f < b - 9}
        add("scene", f"{s['id']} {s['kind']}", [*range(a - 1, a + 9), *sorted(moments), *range(b - 8, b + 2)])
    for g in plan.get("graphics", []):
        a, b = g["startFrame"], g["endFrame"]
        moments = sorted({f for beat in g["beats"] if a < beat < b for f in (beat, beat + 4, beat + 10) if f < b})
        add("graphic", f"{g['id']} {g['kind']}", [*range(a, min(a + 12, b)), *moments, *range(max(a, b - 10), b + 2)])
    end = plan["video"]["durationInFrames"]
    for s in out:
        s["frames"] = [f for f in s["frames"] if 0 <= f < end]
    return out


def caption_frames(plan: dict, thorough: bool) -> list[int]:
    end = plan["video"]["durationInFrames"]
    out: set[int] = set()
    for p in plan["phrases"]:
        a, b = p["startFrame"], p["endFrame"]
        if thorough:
            out |= set(range(a - 1, b + 1))
            continue
        out |= {a - 1, a + 1, b - 1, b}
        if p["style"] != "pop":
            h = hero(p)["startFrame"]
            out |= set(range(max(a, h - 2), min(h + 3, b))) | set(range(max(a, b - 5), b))
        rest = max(w["startFrame"] for w in p["words"]) + settle(p)
        # Three neighbours in the middle of the hold show jitter; first and last show drift.
        middle = (rest + b - EXIT) // 2
        for f in (rest, middle - 1, middle, middle + 1, b - EXIT - 1):
            if a < f < b:
                out.add(f)
    return sorted(f for f in out if 0 <= f < end)


def probe_frames(plan: dict, regions: list[dict], thorough: bool) -> list[int]:
    end = plan["video"]["durationInFrames"]
    if thorough:
        return list(range(end))
    out: set[int] = set()
    for r in regions:
        # Every frame of a hidden region counts, however long it is.
        out |= set(range(r["startFrame"] - 1, r["endFrame"] + 1))
    for t in plan["transitions"]:
        reach = t["durationInFrames"] // 2 + 2
        out |= set(range(t["frame"] - reach, t["frame"] + reach + 1))
    for i in plan["impacts"]:
        out |= set(range(i["frame"] - 1, i["frame"] + 12))
    for c in plan["camera"]:
        for edge in (c["startFrame"], c["endFrame"]):
            out |= set(range(edge - 2, edge + 3))
    return sorted(f for f in out if 0 <= f < end)


# ---------------------------------------------------------------- checks


def camera_scale(plan: dict, frame: int) -> tuple[float, float, float]:
    for c in plan["camera"]:
        if c["startFrame"] <= frame < c["endFrame"]:
            return max(c["fromScale"], c["toScale"]), c["originX"], c["originY"]
    return 1.0, 50.0, 50.0


def face_on_screen(plan: dict, frame: int) -> tuple[float, float, float, float]:
    """Face box after the camera zoom, at the segment's largest size."""
    f, (scale, ox, oy) = plan["faceBox"], camera_scale(plan, frame)
    px, py = ox / 100 * plan["video"]["width"], oy / 100 * plan["video"]["height"]
    return (px + (f["x"] - px) * scale, py + (f["y"] - py) * scale,
            px + (f["x"] + f["w"] - px) * scale, py + (f["y"] + f["h"] - py) * scale)


def check_captions(plan: dict, folder: Path, frames: list[int], scale: float, found: Findings, phrases: list[dict] | None = None) -> None:
    safe, video = plan["safe"], plan["video"]
    box: dict[int, tuple | None] = {}
    area: dict[int, int] = {}
    face_hit: dict[int, float] = {}
    for frame in frames:
        path = folder / f"{frame}.png"
        if not path.is_file():
            continue
        alpha = np.asarray(Image.open(path).convert("RGBA"))[:, :, 3]
        solid = alpha > 200  # letters and outline, not the soft shadow
        area[frame] = int(solid.sum())
        if area[frame] < 30:
            box[frame] = None
            continue
        ys, xs = np.flatnonzero(solid.any(1)), np.flatnonzero(solid.any(0))
        box[frame] = (xs[0] / scale, ys[0] / scale, (xs[-1] + 1) / scale, (ys[-1] + 1) / scale)
        x0, y0, x1, y1 = (max(0, round(v * scale)) for v in face_on_screen(plan, frame))
        face_hit[frame] = float((alpha[y0:y1, x0:x1] > 100).mean()) if y1 > y0 and x1 > x0 else 0.0
    names = ("left", "top", "right", "bottom")
    for p in plan["phrases"] if phrases is None else phrases:
        if p["style"] == "behind":
            continue  # drawn inside the footage; checked by eye in the strips
        a, b = p["startFrame"], p["endFrame"]
        limits = (safe["left"], safe["top"], video["width"] - safe["right"], video["height"] - p.get("safeBottom", safe["bottom"]))
        label = f"{p['id']} '{' '.join(w['text'] for w in p['words'])}'"
        seen = [f for f in range(a + 1, b) if f in box]
        blank = [f for f in seen if box[f] is None]
        if seen and len(blank) == len(seen):
            found.error(a + 1, "missing caption", f"{label} is not drawn")
            continue
        for x, y in runs(blank):
            if x > a + 1 and y < b - EXIT:
                found.error(x, "blink", f"{label} disappears on {span(x, y)} in the middle of the phrase")
        rest = max(w["startFrame"] for w in p["words"]) + settle(p)
        still = [f for f in seen if rest <= f < b - EXIT and box[f]]
        report = found.error
        if not still:
            # Too short to come to rest: judge the calmest frame, and only warn.
            still, report = [f for f in seen if rest - 4 <= f < b - 2 and box[f]][-1:], found.warn
        worst: dict[str, tuple[float, int]] = {}
        for f in still:
            for i, name in enumerate(names):
                over = (limits[i] - box[f][i]) if i < 2 else (box[f][i] - limits[i])
                if over > SAFE_TOLERANCE and over > worst.get(name, (0, 0))[0]:
                    worst[name] = (over, f)
        for name, (over, f) in worst.items():
            report(f, "safe area", f"{label} is {over:.0f} px outside the {name} safe line")
        moving = [f for f in range(a, b) if f not in still and box.get(f)]
        crossing = [f for f in moving if any(((limits[i] - box[f][i]) if i < 2 else (box[f][i] - limits[i])) > SAFE_TOLERANCE for i in range(4))]
        if crossing:
            found.note(crossing[0], "safe area in motion", f"{label} ({p['style']}) crosses a safe line while moving on {len(crossing)} of {len(moving)} checked moving frames")
        # The face must stay clear on every frame, moving or not.
        touching = [f for f in range(a, b) if box.get(f) and face_hit[f] > FACE_TOLERANCE]
        if touching:
            top = max(touching, key=lambda f: face_hit[f])
            found.error(top, "face", f"{label} covers {face_hit[top] * 100:.1f}% of the face box ({len(touching)} frames)")
        for f in still:
            if f - 1 in still and f + 1 in still:
                jump = max(abs(box[f][i] - (box[f - 1][i] + box[f + 1][i]) / 2) for i in range(4))
                if jump > JITTER:
                    found.error(f, "jitter", f"{label} jumps {jump:.0f} px for one frame while it should be still")
        nxt = next((q["startFrame"] for q in plan["phrases"] if q["startFrame"] >= b and q["style"] != "behind"), None)
        if b in area and area[b] >= 30 and nxt != b:
            found.error(b, "leftover", f"{label} is still visible on its end frame")


def dot_centre(mask: np.ndarray, x: float, y: float, reach: int) -> tuple[float, float] | None:
    x0, y0 = max(0, int(x - reach)), max(0, int(y - reach))
    part = mask[y0:int(y + reach), x0:int(x + reach)]
    if part.sum() < 40:
        return None
    ys, xs = np.nonzero(part)
    return x0 + xs.mean(), y0 + ys.mean()


def check_probe(plan: dict, folder: Path, frames: list[int], scale: float, cuts: set[int], found: Findings) -> None:
    edges, leaks, places = [], [], {}
    for frame in frames:
        path = folder / f"{frame}.png"
        if not path.is_file():
            continue
        rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        empty = (r - g > 60) & (b - g > 60)
        # Black counts only along the border: a colour split turns the dots partly black.
        dark = rgb.max(2) < 60
        dark[3:-3, 3:-3] = False
        empty |= dark
        red = (r - g > 60) & (r - b > 60)
        if empty.sum() > 20:
            edges.append(frame)
        if red.sum() > 20:
            leaks.append((frame, int(np.flatnonzero(red.any(1))[0] / scale), int(red.any(1).sum() / scale)))
        h, w = r.shape
        blue = (b - g > 60) & (b - r > 60)
        spots = [dot_centre(blue, dx * w, dy * h, int(0.2 * w)) for dx, dy in DOTS]
        if all(spots):
            places[frame] = tuple(v / scale for s in spots for v in s)
    for a, b in runs(edges):
        found.error(a, "edge", f"the picture does not fill the screen on {span(a, b)}")
    for a, b in runs([f for f, _, _ in leaks]):
        rows = max(n for f, _, n in leaks if a <= f <= b)
        found.error(a, "hidden region", f"a hidden region shows ({rows} px tall) on {span(a, b)}")
    moving: set[int] = set(cuts) | {c - 1 for c in cuts}
    for t in plan["transitions"]:
        moving |= set(range(t["frame"] - t["durationInFrames"], t["frame"] + t["durationInFrames"] + 1))
    for i in plan["impacts"]:
        moving |= set(range(i["frame"] - 1, i["frame"] + 17))
    for c in plan["camera"]:
        if c["type"] == "punch":
            moving |= set(range(c["startFrame"] - 1, c["startFrame"] + 16))
    for f in places:
        if f in moving or f - 1 not in places or f - 1 in moving:
            continue
        jump = max(abs(x - y) for x, y in zip(places[f], places[f - 1]))
        if jump > CAMERA_JUMP:
            found.error(f, "camera jump", f"the picture jumps {jump:.0f} px and the plan has no move here")


def brightness(path: Path) -> tuple[float, np.ndarray]:
    grey = np.asarray(Image.open(path).convert("L").resize((54, 96), Image.Resampling.BOX)).astype(np.float32)
    return float(grey.mean()), grey


def check_flicker(plan: dict, folder: Path, frames: list[int], cuts: set[int], found: Findings) -> None:
    """A single frame brighter or darker than both neighbours, away from planned effects."""
    explained: set[int] = set()
    for t in plan["transitions"]:
        explained |= set(range(t["frame"] - t["durationInFrames"], t["frame"] + t["durationInFrames"] + 1))
    for cut in cuts:
        explained |= {cut - 1, cut}
    values = {f: brightness(folder / f"{f}.jpeg") for f in frames if (folder / f"{f}.jpeg").is_file()}
    for f, (mean, grey) in values.items():
        if mean < 2:
            found.error(f, "black frame", "the whole frame is black")
        if f in explained or f - 1 not in values or f + 1 not in values:
            continue
        before, after = values[f - 1], values[f + 1]
        spike = mean - (before[0] + after[0]) / 2
        same_side = (mean - before[0]) * (mean - after[0]) > 0
        # Most of the picture must take part, so a bright word landing does not count.
        change = np.abs(grey - (before[1] + after[1]) / 2)
        if same_side and abs(spike) > FLASH and float((change > FLASH).mean()) > 0.5:
            found.error(f, "flicker", f"one frame is {abs(spike):.0f} levels {'brighter' if spike > 0 else 'darker'} than its neighbours")


# ---------------------------------------------------------------- sheets


def font(size: int):
    # Fonts with Sinhala letters first, so that labels are readable in either script.
    for name in ("Nirmala.ttc", "Nirmala.ttf", "NotoSansSinhala-Regular.ttf", "Arial Unicode.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow older than 10.1
        return ImageFont.load_default()


def make_sheets(todo: list[dict], folder: Path, out: Path, flagged: dict[int, str], per_sheet: int = 4) -> list[Path]:
    """Same look as render_stills.mjs: dark sheet, frame number under every picture."""
    for old in out.glob("sheet_*.jpg"):
        old.unlink()
    cols, tw, th, gap, pad, label, title = 12, 216, 384, 6, 24, 26, 34
    made = []
    for kind in KINDS:
        group = [s for s in todo if s["kind"] == kind and any((folder / f"{f}.jpeg").is_file() for f in s["frames"])]
        for n in range(0, len(group), per_sheet):
            chunk = group[n:n + per_sheet]
            heights = [title + math.ceil(len(s["frames"]) / cols) * (th + label + gap) for s in chunk]
            sheet = Image.new("RGB", (pad * 2 + cols * tw + (cols - 1) * gap, pad * 2 + sum(heights)), (18, 20, 26))
            draw = ImageDraw.Draw(sheet)
            y = pad
            for s, height in zip(chunk, heights):
                draw.text((pad, y + 4), f"{kind}: {s['title']}", fill=(255, 214, 10), font=font(20))
                for i, frame in enumerate(s["frames"]):
                    path = folder / f"{frame}.jpeg"
                    x, top = pad + i % cols * (tw + gap), y + title + i // cols * (th + label + gap)
                    if path.is_file():
                        sheet.paste(Image.open(path).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS), (x, top))
                    bad = flagged.get(frame)
                    draw.rectangle([x, top + th, x + tw, top + th + label], fill=(150, 30, 30) if bad else (30, 34, 44))
                    draw.text((x + 8, top + th + 4), f"{frame}  {bad or ''}", fill=(235, 240, 248), font=font(15))
                    if bad:
                        draw.rectangle([x, top, x + tw, top + th], outline=(255, 60, 60), width=4)
                y += height
            path = out / f"sheet_{kind}_{n // per_sheet + 1:02d}.jpg"
            sheet.save(path, "JPEG", quality=90)
            made.append(path)
    return made


# ---------------------------------------------------------------- run


def render(project: Path, job: dict, work: Path) -> None:
    job_file = work / "job.json"
    job_file.write_text(json.dumps(job), encoding="utf-8")
    node = shutil.which("node")
    if not node:
        raise SystemExit("[qa] ERROR: node was not found on PATH")
    import os
    code = subprocess.run([node, "--input-type=module", "-"], input=RENDERER, text=True, encoding="utf-8",
                          cwd=project, env={**os.environ, "QA_JOB": str(job_file)}).returncode
    if code:
        raise SystemExit("[qa] ERROR: rendering failed, see the message above")


def main() -> int:
    ap = argparse.ArgumentParser(description="Render motion strips and check them.")
    ap.add_argument("--project", type=Path, default=Path("remotion"), help="Remotion folder (has package.json, src, public)")
    ap.add_argument("--plan-file", default="edit_plan.json", help="plan, relative to the project's public/ folder")
    ap.add_argument("--notes", type=Path, help="edit_notes.json, for cuts and hidden regions")
    ap.add_argument("--out", type=Path, default=Path("work/qa"))
    ap.add_argument("--entry", default="src/index.ts")
    ap.add_argument("--composition", default="SubtitlesFx")
    ap.add_argument("--only", nargs="+", choices=VIEWS, default=list(VIEWS), help="views to render")
    ap.add_argument("--kinds", nargs="+", choices=KINDS[:-1], default=list(KINDS[:-1]), help="strips to render")
    ap.add_argument("--range", nargs=2, type=int, metavar=("FROM", "TO"))
    ap.add_argument("--samples", type=int, default=6, help="how many normal phrases get a strip")
    ap.add_argument("--thorough", action="store_true", help="measure captions and camera on every frame")
    ap.add_argument("--scale", type=float, default=0.5)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--gl", default="angle", help="browser graphics mode; try swangle if angle gives errors")
    ap.add_argument("--reuse-bundle", action="store_true")
    ap.add_argument("--analyse-only", action="store_true", help="check frames that are already rendered")
    args = ap.parse_args()

    project, out = args.project.resolve(), args.out.resolve()
    plan_path = project / "public" / args.plan_file
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        notes = json.loads(args.notes.read_text(encoding="utf-8-sig")) if args.notes else {}
    except (OSError, json.JSONDecodeError) as err:
        print(f"[qa] ERROR: cannot read the plan or notes: {err}", file=sys.stderr)
        return 1
    regions = notes.get("hidden_regions", [])
    size = plan["video"]
    boxes = [r if "hideBelowY" not in r else {
        "startFrame": r["startFrame"], "endFrame": r["endFrame"], "x": 0, "y": r["hideBelowY"],
        "w": size["width"], "h": size["height"] - r["hideBelowY"]} for r in regions]
    cuts = {c if isinstance(c, int) else c["frame"] for c in notes.get("cuts", [])} | {t["frame"] for t in plan["transitions"]}
    low, high = args.range or (0, plan["video"]["durationInFrames"])

    # Phrases are always measured whole, even when the range cuts through them.
    part = {**plan, "phrases": [p for p in plan["phrases"] if p["startFrame"] < high and p["endFrame"] > low]}
    todo = [s for s in strips(plan, regions, args.samples) if s["kind"] in args.kinds]
    todo = [s for s in todo if any(low <= f < high for f in s["frames"])]
    wanted = {
        "full": sorted({f for s in todo for f in s["frames"]}),
        "captions": caption_frames(part, args.thorough),
        "probe": [f for f in probe_frames(plan, regions, args.thorough) if low <= f < high],
    }
    dirs = {view: out / "frames" / view for view in VIEWS}
    views = [v for v in VIEWS if v in args.only and wanted[v]]
    out.mkdir(parents=True, exist_ok=True)
    if not args.analyse_only:
        for view in views:
            for old in dirs[view].glob("*.*"):  # frames of an earlier run
                old.unlink()
        started = time.time()
        render(project, {
            "entry": args.entry, "composition": args.composition, "planFile": args.plan_file,
            "bundle": str(out / "bundle"), "reuse": args.reuse_bundle, "scale": args.scale,
            "concurrency": args.concurrency, "gl": args.gl, "hidden": boxes,
            "passes": [{"view": v, "dir": str(dirs[v]), "frames": wanted[v],
                        "format": "jpeg" if v == "full" else "png"} for v in views],
        }, out)
        print(f"[qa] Rendered {sum(len(wanted[v]) for v in views)} frames in {time.time() - started:.0f} s")

    found = Findings()
    if "probe" in views:
        check_probe(plan, dirs["probe"], wanted["probe"], args.scale, cuts, found)
    if "captions" in views:
        check_captions(plan, dirs["captions"], wanted["captions"], args.scale, found, part["phrases"])
    if "full" in views:
        check_flicker(plan, dirs["full"], wanted["full"], cuts, found)
        flagged = {i["frame"]: i["check"] for i in found.items if i["level"] != "note"}
        for path in make_sheets(todo, dirs["full"], out, flagged):
            print(f"[qa] Sheet {path}")
    found.items.sort(key=lambda i: (i["level"], i["frame"]))
    for i in found.items:
        print(f"[qa] {i['level'].upper():8s} frame {i['frame']:>5}  {i['check']}: {i['message']}")
    errors, warnings, notes_n = (sum(i["level"] == level for i in found.items) for level in ("error", "warning", "note"))
    checked = {v: len(wanted[v]) for v in views}
    (out / "report.json").write_text(json.dumps(
        {"plan": args.plan_file, "checked_frames": checked, "findings": found.items}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print(f"[qa] {'FAILED' if errors else 'OK'}: {errors} errors, {warnings} warnings, {notes_n} notes; "
          f"checked {', '.join(f'{n} {v}' for v, n in checked.items()) or 'nothing'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
