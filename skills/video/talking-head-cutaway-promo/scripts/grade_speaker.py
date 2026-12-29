#!/usr/bin/env python3
"""Color-analysis & look-dev script for a speaker cutout.

Everything it reports is measured from the given video: sample times follow the real
duration, the two comparison panels are the typical and the darkest sampled frames, and
the notes and corrections are computed from the samples.

Reads (defaults under <project>/work, see --project-root):
  - raw_cfr.mp4            (--samples evenly spaced frames, or --times)
  - speaker_alpha.webm     (VP9 yuva420p foreground cutout & alpha)
  - matting_qa/qa_*_alpha.png (optional read-only cross-check)

Writes (ONLY inside work/color/, or --out-dir):
  - grade_compare.jpg  (compact raw | A | B | C sheet on #EFEDE7 & #0D1016)
  - grade_spec.json    (drift stats, grade candidates, CSS + FFmpeg specs)
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
W, H = 1080, 1920  # replaced by the real size of the input in main()

BG_LIGHT = np.array([0xEF, 0xED, 0xE7], dtype=np.float32)  # #EFEDE7 warm studio
BG_DARK = np.array([0x0D, 0x10, 0x16], dtype=np.float32)   # #0D1016 matte charcoal

# FFmpeg/CSS-faithful candidate look definitions (applied in normalized [0, 1] sRGB).
# These are starting looks, not measurements. main() replaces the shadow balance of B with one
# that cancels the colour cast measured in the dark clothing.
GRADES = {
    "RAW": {
        "label": "RAW  (Ungraded)",
        "brightness": 1.00,
        "contrast": 1.00,
        "saturation": 1.00,
        "gamma": 1.00,
        "shadow_lift": 0.00,
        "s_curve": 0.00,
        "cb_s": (0.000, 0.000, 0.000),
        "cb_m": (0.000, 0.000, 0.000),
        "cb_h": (0.000, 0.000, 0.000),
    },
    "A": {
        "label": "A  Neutral Clean Studio",
        "brightness": 1.03,
        "contrast": 1.04,
        "saturation": 0.99,
        "gamma": 1.05,
        "shadow_lift": 0.014,
        "s_curve": 0.00,
        "cb_s": (-0.012, 0.000, 0.016),
        "cb_m": (-0.014, 0.002, 0.018),
        "cb_h": (-0.012, 0.000, 0.014),
    },
    "B": {
        "label": "B  Editorial Warm Film *",
        "brightness": 1.02,
        "contrast": 1.07,
        "saturation": 1.05,
        "gamma": 1.03,
        "shadow_lift": 0.008,
        "s_curve": 0.040,
        "cb_s": (0.000, 0.000, 0.000),    # set from the measured shadow cast
        "cb_m": (0.007, 0.000, -0.007),   # subtle warm midtones
        "cb_h": (-0.003, 0.001, 0.004),   # clean, natural specular highlights
    },
    "C": {
        "label": "C  Crisp High-Contrast",
        "brightness": 1.02,
        "contrast": 1.12,
        "saturation": 1.06,
        "gamma": 1.02,
        "shadow_lift": 0.008,
        "s_curve": 0.055,
        "cb_s": (-0.014, -0.002, 0.018),  # cool deep slate-neutral blacks
        "cb_m": (-0.004, 0.000, 0.006),   # crisp natural skin
        "cb_h": (-0.020, 0.002, 0.030),   # cooler clean commercial highlights
    },
}


def resolve_project_root(explicit: Path | None) -> Path:
    """--project-root, else the current folder, else a project the script was copied into."""
    if explicit is not None:
        return explicit.resolve()
    cwd = Path.cwd()
    if not (cwd / "work").is_dir():
        parent = SCRIPT_DIR.parent
        if (parent / "work").is_dir() and not (parent / "SKILL.md").exists():
            return parent
    return cwd


def probe(path: Path) -> dict:
    """Width, height, fps and duration of the video stream."""
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,duration,color_space:format=duration", "-of", "json", str(path)]
    )
    info = json.loads(out)
    stream = info["streams"][0]
    num, den = (float(v) for v in stream["avg_frame_rate"].split("/"))
    # WebM has no stream duration, so fall back to the container's.
    duration = float(stream.get("duration") or info["format"]["duration"])
    return {
        "width": stream["width"], "height": stream["height"], "fps": num / den if den else 30.0,
        "duration": duration, "color_space": stream.get("color_space", "unknown"),
    }


def pick_sample_times(duration: float, fps: float, count: int) -> list[float]:
    """Evenly spaced times from the first frame to a little before the last."""
    last = max(0.0, duration - max(2.0 / fps, 0.1))
    return [round(float(t), 3) for t in np.linspace(0.0, last, max(1, count))]


def grab_frame(path: Path, timestamp: float, vp9_alpha: bool = False) -> np.ndarray:
    """Extract one frame as uint8 numpy array via FFmpeg."""
    cmd = ["ffmpeg", "-loglevel", "error", "-ss", f"{timestamp:.3f}"]
    if vp9_alpha:
        cmd += ["-c:v", "libvpx-vp9"]
    pix_fmt = "rgba" if vp9_alpha else "rgb24"
    cmd += ["-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", pix_fmt, "pipe:1"]
    buf = subprocess.check_output(cmd)
    ch = 4 if vp9_alpha else 3
    arr = np.frombuffer(buf, dtype=np.uint8)
    expected = H * W * ch
    if arr.size != expected:
        raise RuntimeError(f"Unexpected frame size for {path} @{timestamp}s: {arr.size} != {expected}")
    return arr.reshape((H, W, ch))


def luma_709(rgb: np.ndarray) -> np.ndarray:
    """Rec.709 luminance for [..., 3] array in same scale as input."""
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def hsv_saturation(rgb_255: np.ndarray) -> np.ndarray:
    maxc = rgb_255.max(axis=-1)
    minc = rgb_255.min(axis=-1)
    return np.where(maxc > 1e-3, (maxc - minc) / (maxc + 1e-6), 0.0)


def apply_grade(rgb_u8: np.ndarray, params: dict) -> np.ndarray:
    """Apply faithful approximation of CSS + FFmpeg eq/colorbalance/curves grade."""
    x = rgb_u8.astype(np.float32) / 255.0

    # 1. Subtle shadow toe lift (preserves dark clothing fabric/buttons)
    lift = float(params["shadow_lift"])
    if lift > 0.0:
        x = x + lift * np.power(np.clip(1.0 - x, 0.0, 1.0), 2.2)

    # 2. Brightness multiplier (matches CSS brightness())
    x = x * float(params["brightness"])

    # 3. Gamma (matches FFmpeg eq=gamma, slightly lifting shirt/mid shadows)
    gamma = float(params["gamma"])
    if abs(gamma - 1.0) > 1e-4:
        x = np.power(np.clip(x, 0.0, 1.0), 1.0 / gamma)

    # 4. Contrast around 0.5 (matches FFmpeg eq=contrast / CSS contrast())
    contrast = float(params["contrast"])
    x = (x - 0.5) * contrast + 0.5

    # 5. Gentle film S-curve (sinusoidal mid-contrast, anchored endpoints)
    sc = float(params["s_curve"])
    if sc > 0.0:
        x_c = np.clip(x, 0.0, 1.0)
        x = x_c - sc * np.sin(2.0 * math.pi * x_c) * (x_c * (1.0 - x_c)) * 3.0

    x = np.clip(x, 0.0, 1.0)

    # 6. 3-way color balance (matches FFmpeg colorbalance rs/gs/bs, rm/gm/bm, rh/gh/bh)
    y = luma_709(x)[..., None]
    w_s = np.clip(1.0 - y * 2.0, 0.0, 1.0)
    w_s = w_s * w_s
    w_h = np.clip((y - 0.5) * 2.0, 0.0, 1.0)
    w_h = w_h * w_h
    w_m = np.clip(1.0 - np.abs(y - 0.5) * 2.0, 0.0, 1.0)

    cb_s = np.array(params["cb_s"], dtype=np.float32)
    cb_m = np.array(params["cb_m"], dtype=np.float32)
    cb_h = np.array(params["cb_h"], dtype=np.float32)
    x = x + w_s * cb_s + w_m * cb_m + w_h * cb_h

    # 7. Rec.709 saturation (matches CSS saturate() / FFmpeg eq=saturation)
    sat = float(params["saturation"])
    if abs(sat - 1.0) > 1e-4:
        y2 = luma_709(np.clip(x, 0.0, 1.0))[..., None]
        x = y2 + (x - y2) * sat

    return np.clip(x * 255.0, 0.0, 255.0)


def composite(fg_rgb: np.ndarray, alpha_u8: np.ndarray, bg_rgb: np.ndarray) -> np.ndarray:
    a = (alpha_u8.astype(np.float32) / 255.0)[..., None]
    return np.clip(fg_rgb * a + bg_rgb * (1.0 - a), 0.0, 255.0).astype(np.uint8)


def find_crop_box(alpha_u8: np.ndarray) -> tuple[int, int, int, int]:
    """Tightly frame the head and upper body."""
    ys, xs = np.where(alpha_u8 > 64)
    y_min = max(0, int(ys.min()) - 40)
    y_max = min(H, int(ys.max()) + 1)
    # Keep the upper 80% of the foreground
    fg_h = y_max - y_min
    crop_y1 = y_min
    crop_y2 = min(H, y_min + int(fg_h * 0.80))
    crop_h = crop_y2 - crop_y1
    cx = int(np.median(xs))
    crop_w = min(W, int(crop_h * 0.80))
    x1 = max(0, min(W - crop_w, cx - crop_w // 2))
    x2 = x1 + crop_w
    return (x1, crop_y1, x2, crop_y2)


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for fp in candidates:
        if Path(fp).exists():
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def summarize(values: list[float]) -> dict:
    arr = np.array(values, dtype=np.float64)
    return {
        "mean": round(float(arr.mean()), 2),
        "std": round(float(arr.std()), 2),
        "min": round(float(arr.min()), 2),
        "max": round(float(arr.max()), 2),
        "range": round(float(arr.max() - arr.min()), 2),
    }


def analyze_frames(raw_path: Path, webm_path: Path, times: list[float]) -> list[dict]:
    rows: list[dict] = []
    yy = np.arange(H)[:, None]

    for t in times:
        raw = grab_frame(raw_path, t, vp9_alpha=False).astype(np.float32)
        webm = grab_frame(webm_path, t, vp9_alpha=True)
        if (webm[..., 3] > 234).sum() < 500:
            print(f"[grade] Skipping {t:.2f}s: the cutout has no opaque speaker there", file=sys.stderr)
            continue

        # 1. raw video masked stats (exclude pure bright neutral background pixels)
        raw_y = luma_709(raw)
        raw_sat = hsv_saturation(raw)
        bright_bg_mask = (raw_y > 170.0) & (raw_sat < 0.22)
        non_wb = ~bright_bg_mask
        ry = raw_y[non_wb]
        rrgb = raw[non_wb].mean(axis=0)
        rsat = raw_sat[non_wb]

        # 2. cutout opaque foreground stats (alpha > 0.92)
        fg_rgb = webm[..., :3].astype(np.float32)
        alpha = webm[..., 3].astype(np.float32) / 255.0
        fg = alpha > 0.92
        fy = luma_709(fg_rgb)
        fsat = hsv_saturation(fg_rgb)
        fyg = fy[fg]
        frgb = fg_rgb[fg].mean(axis=0)

        # Skin tone patch inside opaque foreground
        r, g, b = fg_rgb[..., 0], fg_rgb[..., 1], fg_rgb[..., 2]
        skin = fg & (r > 85.0) & (r > g + 12.0) & (g > b + 8.0) & (fy > 65.0) & (fy < 225.0)
        skin_rgb = fg_rgb[skin].mean(axis=0) if skin.sum() > 500 else np.zeros(3, dtype=np.float32)
        skin_y = float(fy[skin].mean()) if skin.sum() > 500 else 0.0

        # Black clothing shadow stats (lower half dark pixels inside foreground)
        shirt = fg & (yy > 0.47 * H) & (fy < 75.0)
        shirt_rgb = fg_rgb[shirt].mean(axis=0) if shirt.sum() > 500 else np.zeros(3, dtype=np.float32)
        sp10, sp50 = (
            tuple(float(v) for v in np.percentile(fy[shirt], [10, 50]))
            if shirt.sum() > 500
            else (0.0, 0.0)
        )

        rows.append(
            {
                "t": t,
                "raw_non_wb_frac": round(float(non_wb.mean()), 3),
                "raw_luma_mean": round(float(ry.mean()), 2),
                "raw_luma_p5": round(float(np.percentile(ry, 5)), 2),
                "raw_luma_p50": round(float(np.percentile(ry, 50)), 2),
                "raw_luma_p95": round(float(np.percentile(ry, 95)), 2),
                "raw_r": round(float(rrgb[0]), 2),
                "raw_g": round(float(rrgb[1]), 2),
                "raw_b": round(float(rrgb[2]), 2),
                "raw_r_over_g": round(float(rrgb[0] / max(1e-3, rrgb[1])), 3),
                "raw_r_over_b": round(float(rrgb[0] / max(1e-3, rrgb[2])), 3),
                "raw_sat_mean": round(float(rsat.mean()), 3),
                "raw_sat_p50": round(float(np.percentile(rsat, 50)), 3),
                "raw_sat_p95": round(float(np.percentile(rsat, 95)), 3),
                "fg_luma_mean": round(float(fyg.mean()), 2),
                "fg_luma_p5": round(float(np.percentile(fyg, 5)), 2),
                "fg_luma_p50": round(float(np.percentile(fyg, 50)), 2),
                "fg_luma_p95": round(float(np.percentile(fyg, 95)), 2),
                "fg_r": round(float(frgb[0]), 2),
                "fg_g": round(float(frgb[1]), 2),
                "fg_b": round(float(frgb[2]), 2),
                "fg_sat_mean": round(float(fsat[fg].mean()), 3),
                "skin_r": round(float(skin_rgb[0]), 2),
                "skin_g": round(float(skin_rgb[1]), 2),
                "skin_b": round(float(skin_rgb[2]), 2),
                "skin_luma": round(skin_y, 2),
                "shirt_r": round(float(shirt_rgb[0]), 2),
                "shirt_g": round(float(shirt_rgb[1]), 2),
                "shirt_b": round(float(shirt_rgb[2]), 2),
                "shirt_p10": round(sp10, 2),
                "shirt_p50": round(sp50, 2),
            }
        )

    return rows


def check_qa_alphas(webm_path: Path, qa_dir: Path, duration: float) -> dict[str, float]:
    """Mean alpha difference against any matting QA frames that exist (qa_<seconds>s_alpha.png)."""
    diffs: dict[str, float] = {}
    for path in sorted(qa_dir.glob("qa_*s_alpha.png")) if qa_dir.is_dir() else []:
        m = re.fullmatch(r"qa_(\d+(?:\.\d+)?)s_alpha", path.stem)
        if not m or float(m[1]) >= duration:
            continue
        qa = np.array(Image.open(path).convert("L"), dtype=np.float32)
        if qa.shape != (H, W):
            continue
        alpha = grab_frame(webm_path, float(m[1]), vp9_alpha=True)[..., 3].astype(np.float32)
        diffs[f"{m[1]}s"] = round(float(np.abs(alpha - qa).mean()), 3)
    return diffs


def build_compare_sheet(
    panels: list[tuple[np.ndarray, str]], out_path: Path, label: str = "Speaker"
) -> None:
    """Create compact raw | A | B | C comparison sheet on #EFEDE7 (light) and #0D1016 (dark)."""
    order = ["RAW", "A", "B", "C"]
    tile_w, tile_h = 310, 360
    pad_x, pad_y = 10, 8
    header_h = 44
    section_h = 30
    left_label_w = 108

    cols = len(order)
    # Two panels (typical and darkest sampled frame), each with dedicated caption bar + column-header row + light #EFEDE7 row + dark #0D1016 row.
    caption_h = 26
    col_hdr_h = 26
    panel_h = caption_h + col_hdr_h + 2 * tile_h + 3 * pad_y
    canvas_w = left_label_w + cols * tile_w + (cols + 1) * pad_x
    canvas_h = header_h + len(panels) * panel_h + 18

    canvas = Image.new("RGB", (canvas_w, canvas_h), (24, 26, 32))
    draw = ImageDraw.Draw(canvas)
    font_title = load_font(17, bold=True)
    font_sub = load_font(13, bold=False)
    font_col = load_font(14, bold=True)
    font_row = load_font(13, bold=True)

    # Top title bar
    draw.text((16, 11), f"Speaker Color Grade Comparison  —  {label}", fill=(242, 240, 236), font=font_title)
    draw.text((canvas_w - 305, 14), "* B = Recommended editorial candidate", fill=(235, 194, 128), font=font_sub)

    cur_y = header_h
    for rgba, caption in panels:
        fg_rgb = rgba[..., :3]
        alpha = rgba[..., 3]
        crop_box = find_crop_box(alpha)

        # Dedicated caption banner (no overlap with column titles)
        draw.rectangle((0, cur_y, canvas_w, cur_y + caption_h), fill=(40, 44, 54))
        draw.text((16, cur_y + 5), caption, fill=(216, 222, 232), font=font_sub)
        cur_y += caption_h

        # Dedicated column-header row aligned cleanly over each image tile
        draw.rectangle((0, cur_y, canvas_w, cur_y + col_hdr_h), fill=(30, 33, 41))
        for ci, key in enumerate(order):
            tx = left_label_w + pad_x + ci * (tile_w + pad_x)
            col_fill = (242, 204, 138) if key == "B" else (228, 231, 237)
            draw.text((tx + 6, cur_y + 5), GRADES[key]["label"], fill=col_fill, font=font_col)
        cur_y += col_hdr_h

        for ri, (row_title, bg_hex, bg_arr, label_col) in enumerate([
            ("LIGHT\n#EFEDE7", "#EFEDE7", BG_LIGHT, (236, 233, 226)),
            ("DARK\n#0D1016", "#0D1016", BG_DARK, (186, 196, 214)),
        ]):
            ry = cur_y + pad_y + ri * (tile_h + pad_y)
            # Row badge
            draw.rectangle((10, ry, left_label_w - 2, ry + tile_h), fill=(32, 35, 43))
            swatch = tuple(int(v) for v in bg_arr)
            draw.rectangle((22, ry + tile_h // 2 - 42, 54, ry + tile_h // 2 - 14), fill=swatch, outline=(120, 126, 140), width=1)
            draw.text((22, ry + tile_h // 2 - 6), row_title, fill=label_col, font=font_row)

            for ci, key in enumerate(order):
                graded_fg = apply_grade(fg_rgb, GRADES[key])
                comp = composite(graded_fg, alpha, bg_arr)
                im = Image.fromarray(comp).crop(crop_box).resize((tile_w, tile_h), Image.Resampling.LANCZOS)
                tx = left_label_w + pad_x + ci * (tile_w + pad_x)
                canvas.paste(im, (tx, ry))
                if key == "B":
                    draw.rectangle((tx, ry, tx + tile_w - 1, ry + tile_h - 1), outline=(235, 194, 128), width=2)

        cur_y += 2 * tile_h + 3 * pad_y + 12

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=90, optimize=True)


def shadow_balance(rgb: np.ndarray, strength: float = 0.5, limit: float = 0.02) -> tuple[float, float, float]:
    """Balance that cancels part of the colour cast in a dark, supposedly neutral patch."""
    if rgb.max() <= 0.0:
        return (0.0, 0.0, 0.0)
    cast = (rgb - rgb.mean()) / 255.0
    return tuple(round(float(v), 3) + 0.0 for v in np.clip(-strength * cast, -limit, limit))


def css_filter(g: dict, brightness: float, contrast: float) -> str:
    return f"brightness({brightness:.2f}) contrast({contrast:.2f}) saturate({g['saturation']:.2f})"


def ffmpeg_filter(g: dict, brightness: float, contrast: float) -> str:
    # eq's brightness is an offset, not a multiplier: half the CSS change matches at mid grey.
    balance = ":".join(
        f"{ch}{zone}={g[key][i]:.3f}" for zone, key in (("s", "cb_s"), ("m", "cb_m"), ("h", "cb_h")) for i, ch in enumerate("rgb")
    )
    return (
        f"eq=brightness={(brightness - 1) * 0.5:.3f}:contrast={contrast:.2f}:"
        f"gamma={g['gamma']:.2f}:saturation={g['saturation']:.2f},colorbalance={balance}"
    )


def main() -> None:
    global W, H
    parser = argparse.ArgumentParser(description="Analyze speaker exposure/WB drift and generate look-dev sheet.")
    parser.add_argument("--project-root", type=Path, default=None, help="Folder holding work/ (default: current folder).")
    parser.add_argument("--raw", type=Path, default=None, help="Normalized CFR input MP4.")
    parser.add_argument("--webm", type=Path, default=None, help="VP9 alpha cutout WebM of the same video.")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory for grade_compare.jpg and grade_spec.json.")
    parser.add_argument("--qa-dir", type=Path, default=None, help="matte_rvm.py --qa-only output, for a cross-check.")
    parser.add_argument("--label", default="Speaker", help="Display label for the comparison sheet header.")
    parser.add_argument("--samples", type=int, default=17, help="Number of evenly spaced sample frames.")
    parser.add_argument("--times", default=None, help="Comma-separated sample times in seconds, instead of --samples.")
    args = parser.parse_args()
    root = resolve_project_root(args.project_root)
    raw_path = args.raw or root / "work" / "raw_cfr.mp4"
    webm_path = args.webm or root / "work" / "speaker_alpha.webm"
    out_dir = args.out_dir or root / "work" / "color"
    for path in (raw_path, webm_path):
        if not path.exists():
            sys.exit(f"[grade] Error: not found: {path}")

    info, cut = probe(raw_path), probe(webm_path)
    W, H = info["width"], info["height"]
    if (cut["width"], cut["height"]) != (W, H):
        sys.exit(f"[grade] Error: cutout is {cut['width']}x{cut['height']}, video is {W}x{H}")
    duration = min(info["duration"], cut["duration"])
    if abs(info["duration"] - cut["duration"]) > 0.5:
        print(
            f"[grade] Warning: video is {info['duration']:.2f}s but the cutout is {cut['duration']:.2f}s; "
            f"only the first {duration:.2f}s are compared. The cutout must start on the same frame.",
            file=sys.stderr,
        )
    if args.times:
        times = sorted({float(v) for v in args.times.split(",") if v.strip()})
        late = [t for t in times if t < 0 or t > duration - 1.0 / info["fps"]]
        if late:
            sys.exit(f"[grade] Error: --times outside the video (0 to {duration:.2f}s): {late}")
    else:
        times = pick_sample_times(duration, min(info["fps"], cut["fps"]), args.samples)

    out_dir.mkdir(parents=True, exist_ok=True)
    rows = analyze_frames(raw_path, webm_path, times)
    if not rows:
        sys.exit("[grade] Error: the cutout has no opaque speaker in any sampled frame.")
    qa_alpha_diffs = check_qa_alphas(webm_path, args.qa_dir or root / "work" / "matting_qa", duration)

    shirt_rgb = np.array([np.mean([r[k] for r in rows]) for k in ("shirt_r", "shirt_g", "shirt_b")])
    GRADES["B"]["cb_s"] = shadow_balance(shirt_rgb)

    by_luma = sorted(rows, key=lambda r: r["fg_luma_mean"])
    typical, darkest = by_luma[len(by_luma) // 2], by_luma[0]
    panels = [
        (
            grab_frame(webm_path, r["t"], vp9_alpha=True),
            f"FRAME  t = {r['t']:.2f}s  \u2014  {name}: speaker luma {r['fg_luma_mean']:.0f}, clothing shadow p10 {r['shirt_p10']:.0f}",
        )
        for name, r in (("typical exposure", typical), ("darkest sample", darkest))
    ]
    compare_path = out_dir / "grade_compare.jpg"
    build_compare_sheet(panels, compare_path, label=args.label)

    raw_luma_means = [r["raw_luma_mean"] for r in rows]
    raw_luma_p50s = [r["raw_luma_p50"] for r in rows]
    fg_luma_means = [r["fg_luma_mean"] for r in rows]
    fg_luma_p5s = [r["fg_luma_p5"] for r in rows]
    fg_luma_p95s = [r["fg_luma_p95"] for r in rows]
    shirt_p10s = [r["shirt_p10"] for r in rows]
    shirt_p50s = [r["shirt_p50"] for r in rows]
    skin_lum = [r["skin_luma"] for r in rows]
    raw_rb = [r["raw_r_over_b"] for r in rows]
    raw_rg = [r["raw_r_over_g"] for r in rows]
    raw_sat = [r["raw_sat_mean"] for r in rows]
    fg_sat = [r["fg_sat_mean"] for r in rows]

    raw_ev_drift = math.log2(max(raw_luma_means) / max(1e-3, min(raw_luma_means)))
    fg_ev_drift = math.log2(max(fg_luma_means) / max(1e-3, min(fg_luma_means)))

    # Compare the first, middle and last third of the samples.
    thirds = {name: [rows[i] for i in idx] for name, idx in zip(("early", "middle", "late"), np.array_split(np.arange(len(rows)), 3)) if len(idx)}

    def seg_mean(name: str, key: str) -> float:
        return round(float(np.mean([r[key] for r in thirds[name]])), 2)

    # Skin follows the light on the person better than the whole cutout, when enough was found.
    exposure_key = "skin_luma" if min(skin_lum) > 0 else "fg_luma_mean"
    exposure = {name: seg_mean(name, exposure_key) for name in thirds}
    third_ev = {name: round(math.log2(v / max(1e-3, exposure["early"])), 3) for name, v in exposure.items()}
    third_spread = max(third_ev.values()) - min(third_ev.values())
    late_ev = third_ev.get("late", 0.0)
    late_gain = round(min(1.10, max(0.90, 2.0 ** -late_ev)), 3)
    needs_segments = third_spread > 0.35
    offer_lift = abs(late_ev) > 0.10

    fg_rg = [r["fg_r"] / max(1e-3, r["fg_g"]) for r in rows]
    fg_rb = [r["fg_r"] / max(1e-3, r["fg_b"]) for r in rows]

    def rel_range(values: list[float]) -> float:
        return (max(values) - min(values)) / max(1e-3, float(np.mean(values)))

    wb_fg = rel_range(fg_rb) > 0.12 or rel_range(fg_rg) > 0.06
    wb_raw = rel_range(raw_rb) > 0.12 or rel_range(raw_rg) > 0.06
    shadow_name = "none measured"
    if shirt_rgb.max() > 0:
        cast = shirt_rgb - shirt_rgb.mean()
        strong = [name for name, c in zip(("red", "green", "blue"), cast) if c > 1.5]
        shadow_name = f"lean {' and '.join(strong)}" if strong else "neutral"

    look = GRADES["B"]
    # Deep blacks merge into a dark background, so lift more when the measured shadows are deep.
    p10 = float(np.mean([v for v in shirt_p10s if v > 0] or [30.0]))
    dark_brightness = round(look["brightness"] + 0.06 * min(1.0, max(0.0, (30.0 - p10) / 30.0)), 2)
    dark_contrast = round(look["contrast"] - 0.03, 2)

    spec = {
        "source_video": raw_path.name,
        "cutout_video": webm_path.name,
        "color_space": f"{info['color_space']}, {W}x{H} @ {info['fps']:.3f} fps, {info['duration']:.2f}s",
        "samples_sec": [r["t"] for r in rows],
        "sample_count": len(rows),
        "qa_alpha_mean_abs_diff_vs_webm": qa_alpha_diffs,
        "measured_stats": {
            "raw_bright_bg_excluded": {
                "mask_rule": "exclude pixels where Rec.709 Y > 170 and HSV saturation < 0.22",
                "luma_mean": summarize(raw_luma_means),
                "luma_p50": summarize(raw_luma_p50s),
                "luma_p5_avg": round(float(np.mean([r["raw_luma_p5"] for r in rows])), 2),
                "luma_p95_avg": round(float(np.mean([r["raw_luma_p95"] for r in rows])), 2),
                "rgb_mean": {
                    "r": round(float(np.mean([r["raw_r"] for r in rows])), 2),
                    "g": round(float(np.mean([r["raw_g"] for r in rows])), 2),
                    "b": round(float(np.mean([r["raw_b"] for r in rows])), 2),
                },
                "wb_ratio_r_over_g": summarize(raw_rg),
                "wb_ratio_r_over_b": summarize(raw_rb),
                "hsv_saturation_mean": summarize(raw_sat),
                "exposure_drift_ev": round(raw_ev_drift, 3),
            },
            "speaker_alpha_foreground": {
                "mask_rule": "cutout VP9 alpha > 0.92",
                "luma_mean": summarize(fg_luma_means),
                "luma_p5": summarize(fg_luma_p5s),
                "luma_p50_avg": round(float(np.mean([r["fg_luma_p50"] for r in rows])), 2),
                "luma_p95": summarize(fg_luma_p95s),
                "rgb_mean": {
                    "r": round(float(np.mean([r["fg_r"] for r in rows])), 2),
                    "g": round(float(np.mean([r["fg_g"] for r in rows])), 2),
                    "b": round(float(np.mean([r["fg_b"] for r in rows])), 2),
                },
                "hsv_saturation_mean": summarize(fg_sat),
                "exposure_drift_ev": round(fg_ev_drift, 3),
                "skin_rgb_mean": {
                    "r": round(float(np.mean([r["skin_r"] for r in rows])), 2),
                    "g": round(float(np.mean([r["skin_g"] for r in rows])), 2),
                    "b": round(float(np.mean([r["skin_b"] for r in rows])), 2),
                },
                "skin_luma": summarize(skin_lum),
                "shirt_shadow_rgb_mean": {
                    "r": round(float(np.mean([r["shirt_r"] for r in rows])), 2),
                    "g": round(float(np.mean([r["shirt_g"] for r in rows])), 2),
                    "b": round(float(np.mean([r["shirt_b"] for r in rows])), 2),
                },
                "shirt_luma_p10": summarize(shirt_p10s),
                "shirt_luma_p50": summarize(shirt_p50s),
            },
            "temporal_segments": {
                name: {
                    "from_sec": seg[0]["t"],
                    "to_sec": seg[-1]["t"],
                    **{k: seg_mean(name, k) for k in ("raw_luma_mean", "fg_luma_mean", "skin_luma", "shirt_p10", "raw_r_over_b")},
                }
                for name, seg in thirds.items()
            },
        },
        "drift_assessment": {
            "wb_drift_significant": bool(wb_fg),
            "background_wb_drift_significant": bool(wb_raw),
            "wb_note": (
                f"On the speaker, R/B varies by {rel_range(fg_rb):.0%} and R/G by {rel_range(fg_rg):.0%} of the mean; "
                f"in the whole frame by {rel_range(raw_rb):.0%} and {rel_range(raw_rg):.0%}. "
                + (
                    "That is visible. If the room lights change on purpose, keep it; otherwise correct each shot. "
                    if wb_fg
                    else "On the speaker that is steady enough for one grade. "
                )
                + f"Dark clothing shadows: {shadow_name}; candidate B's shadow balance is computed from them."
            ),
            "exposure_drift_recommendation": (
                f"Measured on {exposure_key}: spread between thirds {third_spread:.2f} EV, "
                f"last third {late_ev:+.2f} EV against the first. "
                + (
                    "Match the thirds before applying one look."
                    if needs_segments
                    else "One uniform grade is enough"
                    + (", with the optional brightness ramp below for the last third." if offer_lift else ".")
                )
            ),
            "exposure_ev_by_third": third_ev,
            "per_segment_normalization_needed": bool(needs_segments),
            "optional_tail_lift": {
                "window_sec": [thirds["late"][0]["t"], round(duration, 2)],
                "css_brightness_multiplier": late_gain,
            }
            if offer_lift and "late" in thirds
            else None,
        },
        "candidates": GRADES,
        "recommended_candidate": "B",
        "recommended_candidate_basis": "Editorial default look with a measured shadow correction. Choose by eye on grade_compare.jpg.",
        "recommended_grades": {
            "note": "Built from candidate B. The dark scene is brighter by an amount set from the measured shadow depth.",
            "light_scene": {
                "background_hex": "#EFEDE7",
                "css_filter": css_filter(look, look["brightness"], look["contrast"]),
                "ffmpeg_filter": ffmpeg_filter(look, look["brightness"], look["contrast"]),
            },
            "dark_scene": {
                "background_hex": "#0D1016",
                "measured_shadow_p10": round(p10, 1),
                "css_filter": css_filter(look, dark_brightness, dark_contrast),
                "ffmpeg_filter": ffmpeg_filter(look, dark_brightness, dark_contrast),
            },
        },
        "grounding_css_guidance": {
            "avoid": "No full-frame CSS `filter: drop-shadow(...)` on the 1080x1920 video layer (slow + muddy halo around the hair).",
            "light_scene_EFEDE7": {
                "ambient_floor_shadow_div": (
                    "Place a non-blurred or gently radial-gradient ellipse div BEHIND the speaker at the bottom edge: "
                    "position: 'absolute', bottom: -40, left: '50%', transform: 'translateX(-50%)', "
                    "width: 720, height: 180, borderRadius: '50%', "
                    "background: 'radial-gradient(ellipse at center, rgba(28,24,18,0.16) 0%, rgba(28,24,18,0.06) 45%, rgba(28,24,18,0) 75%)', "
                    "pointerEvents: 'none'."
                ),
                "backdrop_key_bounce_div": (
                    "Subtle warm key-wall falloff behind shoulders (zero filter cost): "
                    "radial-gradient(ellipse 52% 42% at 50% 48%, rgba(255,252,244,0.45) 0%, rgba(239,237,231,0) 72%)."
                ),
                "rim_light": (
                    "Light room needs almost zero rim light — use a whisper-thin soft edge glow behind the head/shoulders "
                    "if needed: radial-gradient(ellipse 38% 36% at 50% 34%, rgba(255,250,240,0.28) 0%, transparent 70%)."
                ),
            },
            "dark_scene_0D1016": {
                "edge_separation_backlight_div": (
                    "Separates dark clothing and hair from #0D1016 with zero drop-shadow overhead: "
                    "position: 'absolute', inset: 0, pointerEvents: 'none', "
                    "background: 'radial-gradient(ellipse 46% 40% at 50% 42%, rgba(92,118,162,0.16) 0%, rgba(44,58,86,0.07) 42%, rgba(13,16,22,0) 72%)'."
                ),
                "shoulder_rim_accent_div": (
                    "Subtle dual-side cool/neutral rim wash matching studio softboxes (behind speaker z-index): "
                    "background: 'radial-gradient(ellipse 26% 32% at 22% 58%, rgba(140,170,215,0.11) 0%, transparent 70%), "
                    "radial-gradient(ellipse 24% 28% at 78% 55%, rgba(232,198,150,0.08) 0%, transparent 68%)'."
                ),
                "ambient_floor_vignette_div": (
                    "Anchors torso at bottom frame edge into the room: "
                    "linear-gradient(to top, rgba(6,8,12,0.58) 0%, rgba(6,8,12,0.18) 14%, rgba(6,8,12,0) 32%)."
                ),
            },
        },
        "per_frame_samples": rows,
    }

    spec_path = out_dir / "grade_spec.json"
    spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

    # Compact console summary for verification
    print(f"Wrote {compare_path} ({compare_path.stat().st_size // 1024} KB)")
    print(f"Wrote {spec_path}")
    print(f"RAW wb-excluded luma mean: {spec['measured_stats']['raw_bright_bg_excluded']['luma_mean']}, EV drift={raw_ev_drift:.3f}")
    print(f"RAW wb ratios R/G={spec['measured_stats']['raw_bright_bg_excluded']['wb_ratio_r_over_g']['mean']}, R/B={spec['measured_stats']['raw_bright_bg_excluded']['wb_ratio_r_over_b']['mean']} (range {spec['measured_stats']['raw_bright_bg_excluded']['wb_ratio_r_over_b']['range']})")
    print(f"FG webm luma mean: {spec['measured_stats']['speaker_alpha_foreground']['luma_mean']}, EV drift={fg_ev_drift:.3f}")
    print(f"FG shirt RGB mean: {spec['measured_stats']['speaker_alpha_foreground']['shirt_shadow_rgb_mean']}, p10 range: {spec['measured_stats']['speaker_alpha_foreground']['shirt_luma_p10']}")
    print(f"FG skin RGB mean: {spec['measured_stats']['speaker_alpha_foreground']['skin_rgb_mean']}, luma: {spec['measured_stats']['speaker_alpha_foreground']['skin_luma']}")
    print(f"QA alpha diff vs webm: {qa_alpha_diffs}")


if __name__ == "__main__":
    main()
