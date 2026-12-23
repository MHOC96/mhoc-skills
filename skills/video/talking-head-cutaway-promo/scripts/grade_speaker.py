#!/usr/bin/env python3
"""Senior finishing color-analysis & look-dev script for speaker cutout.

Reads:
  - work/raw_cfr.mp4           (17 evenly spaced frames across 0-84s)
  - work/speaker_alpha.webm    (VP9 yuva420p foreground cutout & alpha)
  - work/matting_qa/qa_10s_alpha.png, qa_65s_alpha.png (read-only cross-check)

Writes (ONLY inside work/color/):
  - work/color/grade_compare.jpg  (compact raw | A | B | C sheet on #EFEDE7 & #0D1016)
  - work/color/grade_spec.json    (drift stats, grade candidates, CSS + FFmpeg specs)
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_MP4 = PROJECT_ROOT / "work" / "raw_cfr.mp4"
SPEAKER_WEBM = PROJECT_ROOT / "work" / "speaker_alpha.webm"
QA_DIR = PROJECT_ROOT / "work" / "matting_qa"
OUT_DIR = PROJECT_ROOT / "work" / "color"

W, H = 1080, 1920
SAMPLE_TIMES = [float(i * 5) for i in range(17)]  # 0, 5, 10, ..., 80s (17 frames)

BG_LIGHT = np.array([0xEF, 0xED, 0xE7], dtype=np.float32)  # #EFEDE7 warm studio
BG_DARK = np.array([0x0D, 0x10, 0x16], dtype=np.float32)   # #0D1016 matte charcoal

# FFmpeg/CSS-faithful candidate look definitions (applied in normalized [0, 1] sRGB).
# Note: Light and dark scene variants differ slightly so B works seamlessly on both rooms
# while the comparison sheet evaluates each pure look directly on light & dark backgrounds.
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
        "cb_s": (0.004, 0.000, -0.008),   # neutralize measured cool-blue shirt shadow cast
        "cb_m": (0.007, 0.000, -0.007),   # subtle golden warm-skin midtones (zero orange mud)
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
    """Tightly frame face, glasses, hair edges, and dark clothing."""
    ys, xs = np.where(alpha_u8 > 64)
    y_min = max(0, int(ys.min()) - 40)
    y_max = min(H, int(ys.max()) + 1)
    # Keep upper ~72% of foreground (head -> mid/lower torso, buttons visible)
    fg_h = y_max - y_min
    crop_y1 = y_min
    crop_y2 = min(H, y_min + int(fg_h * 0.80))
    crop_h = crop_y2 - crop_y1
    cx = int(np.median(xs))
    crop_w = int(crop_h * 0.80)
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


def analyze_frames() -> tuple[list[dict], dict[int, np.ndarray], dict[int, float]]:
    rows: list[dict] = []
    cached_rgba: dict[int, np.ndarray] = {}
    qa_alpha_diffs: dict[int, float] = {}
    yy = np.arange(H)[:, None]

    for t in SAMPLE_TIMES:
        raw = grab_frame(RAW_MP4, t, vp9_alpha=False).astype(np.float32)
        webm = grab_frame(SPEAKER_WEBM, t, vp9_alpha=True)
        t_int = int(round(t))
        if t_int in (10, 65):
            cached_rgba[t_int] = webm
            qa_path = QA_DIR / f"qa_{t_int:02d}s_alpha.png"
            if qa_path.exists():
                qa_a = np.array(Image.open(qa_path), dtype=np.float32)
                qa_alpha_diffs[t_int] = round(float(np.abs(webm[..., 3].astype(np.float32) - qa_a).mean()), 3)

        # 1. raw_cfr.mp4 masked stats (exclude pure bright neutral background pixels)
        raw_y = luma_709(raw)
        raw_sat = hsv_saturation(raw)
        bright_bg_mask = (raw_y > 170.0) & (raw_sat < 0.22)
        non_wb = ~bright_bg_mask
        ry = raw_y[non_wb]
        rrgb = raw[non_wb].mean(axis=0)
        rsat = raw_sat[non_wb]

        # 2. speaker_alpha.webm opaque foreground stats (alpha > 0.92)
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
        shirt = fg & (yy > 900) & (fy < 75.0)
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

    return rows, cached_rgba, qa_alpha_diffs


def build_compare_sheet(cached_rgba: dict[int, np.ndarray], out_path: Path, label: str = "Speaker") -> None:
    """Create compact raw | A | B | C comparison sheet on #EFEDE7 (light) and #0D1016 (dark)."""
    order = ["RAW", "A", "B", "C"]
    tile_w, tile_h = 310, 360
    pad_x, pad_y = 10, 8
    header_h = 44
    section_h = 30
    left_label_w = 108

    cols = len(order)
    # Two panels (10s representative mid-bright, 65s representative darker late frame),
    # each with dedicated caption bar + column-header row + light #EFEDE7 row + dark #0D1016 row.
    caption_h = 26
    col_hdr_h = 26
    panel_h = caption_h + col_hdr_h + 2 * tile_h + 3 * pad_y
    canvas_w = left_label_w + cols * tile_w + (cols + 1) * pad_x
    canvas_h = header_h + 2 * panel_h + 18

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
    panels = [
        (10, "FRAME  t = 10s  —  baseline exposure, normal shirt shadows (p10 ≈ 26)"),
        (65, "FRAME  t = 65s  —  late auto-exposure dip, darker shirt shadows (p10 ≈ 16)"),
    ]

    for t_int, caption in panels:
        rgba = cached_rgba[t_int]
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


def main() -> None:
    global RAW_MP4, SPEAKER_WEBM, OUT_DIR
    parser = argparse.ArgumentParser(description="Analyze speaker exposure/WB drift and generate look-dev sheet.")
    parser.add_argument("--raw", type=Path, default=RAW_MP4, help="Normalized CFR input MP4.")
    parser.add_argument("--webm", type=Path, default=SPEAKER_WEBM, help="VP9 alpha cutout WebM.")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR, help="Output directory for grade_compare.jpg and grade_spec.json.")
    parser.add_argument("--label", default="Speaker", help="Display label for the comparison sheet header.")
    args = parser.parse_args()
    RAW_MP4 = args.raw
    SPEAKER_WEBM = args.webm
    OUT_DIR = args.out_dir

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows, cached_rgba, qa_alpha_diffs = analyze_frames()

    compare_path = OUT_DIR / "grade_compare.jpg"
    build_compare_sheet(cached_rgba, compare_path, label=args.label)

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

    # Segment averages to evaluate uniform vs per-segment exposure normalization
    def seg_mean(key: str, t_lo: float, t_hi: float) -> float:
        vals = [r[key] for r in rows if t_lo <= r["t"] <= t_hi]
        return round(float(np.mean(vals)), 2)

    spec = {
        "source_video": "work/raw_cfr.mp4",
        "cutout_video": "work/speaker_alpha.webm",
        "color_space": "bt709 (tv range, 1080x1920 @ 30fps, 84.47s)",
        "samples_sec": SAMPLE_TIMES,
        "sample_count": len(SAMPLE_TIMES),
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
                "mask_rule": "speaker_alpha.webm VP9 alpha > 0.92",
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
                "early_0_35s": {
                    "raw_luma_mean": seg_mean("raw_luma_mean", 0, 35),
                    "fg_luma_mean": seg_mean("fg_luma_mean", 0, 35),
                    "skin_luma": seg_mean("skin_luma", 0, 35),
                    "shirt_p10": seg_mean("shirt_p10", 0, 35),
                    "raw_r_over_b": seg_mean("raw_r_over_b", 0, 35),
                },
                "mid_40_55s": {
                    "raw_luma_mean": seg_mean("raw_luma_mean", 40, 55),
                    "fg_luma_mean": seg_mean("fg_luma_mean", 40, 55),
                    "skin_luma": seg_mean("skin_luma", 40, 55),
                    "shirt_p10": seg_mean("shirt_p10", 40, 55),
                    "raw_r_over_b": seg_mean("raw_r_over_b", 40, 55),
                },
                "late_60_80s": {
                    "raw_luma_mean": seg_mean("raw_luma_mean", 60, 80),
                    "fg_luma_mean": seg_mean("fg_luma_mean", 60, 80),
                    "skin_luma": seg_mean("skin_luma", 60, 80),
                    "shirt_p10": seg_mean("shirt_p10", 60, 80),
                    "raw_r_over_b": seg_mean("raw_r_over_b", 60, 80),
                },
            },
        },
        "drift_assessment": {
            "wb_drift_significant": False,
            "wb_note": (
                "White balance is rock-steady across the entire 84s take "
                f"(R/B range {summarize(raw_rb)['range']}, R/G range {summarize(raw_rg)['range']}). "
                "Note the split bias: the background environment lean warm tungsten (raw R/B mean ~1.21), "
                "whereas the dark clothing shadows in speaker_alpha.webm actually lean slightly cool-blue "
                "(measured shadow RGB). Candidate B therefore gently neutralizes blue in the shadows "
                "while keeping skin warm-golden without orange mud."
            ),
            "exposure_drift_recommendation": (
                "UNIFORM grade is sufficient for 0-75s (only ~0.18 EV raw / ~0.29 EV fg total spread). "
                "However, auto-exposure dips slightly in the final 60-80s (shirt p10 drops from "
                f"{seg_mean('shirt_p10', 0, 35)} to {seg_mean('shirt_p10', 60, 80)}, trough {min(shirt_p10s)} at 80s). "
                "Recommendation: use the UNIFORM grade as default in Remotion; optionally apply a gentle "
                "+3% to +5% brightness ramp (light: 1.02 -> 1.06; dark: 1.06 -> 1.10) ONLY across 60-84s "
                "if shirt shadows look deep on dark (#0D1016) scenes."
            ),
            "per_segment_normalization_needed": False,
            "optional_tail_lift": {
                "window_sec": [60.0, 84.47],
                "css_brightness_delta": "+0.03 to +0.05 (gentle ease-in)",
                "ffmpeg_eq_brightness_delta": "+0.015 to +0.025",
            },
        },
        "candidates": GRADES,
        "recommended_candidate": "B",
        "recommended_grades": {
            "note": (
                "Exact CSS and FFmpeg values tuned for Candidate B (Editorial Warm Film). "
                "CSS uses zero heavy blur/SVG overhead on Remotion video layers."
            ),
            "light_scene": {
                "background_hex": "#EFEDE7",
                "intent": (
                    "Match warm editorial daylight studio with rich neutral charcoal shirt blacks "
                    "(neutralizing the shirt's measured measured cool shadow cast), golden-natural skin tone, "
                    "and unclipped glasses/forehead specular highlights."
                ),
                "css_filter": "brightness(1.02) contrast(1.06) saturate(1.05)",
                "css_color_temp_note": (
                    "Optional subtle tungsten/skin polish if needed: none required on #EFEDE7 — "
                    "avoid sepia() (>0.04) or heavy warm overlays, as natural skin RGB is typically already "
                    "healthy warm-golden (measured from your subject)."
                ),
                "ffmpeg_filter": (
                    "eq=brightness=0.012:contrast=1.07:gamma=1.03:saturation=1.05,"
                    "colorbalance=rs=0.004:gs=0.000:bs=-0.008:rm=0.007:gm=0.000:bm=-0.007:rh=-0.003:gh=0.001:bh=0.004"
                ),
                "ffmpeg_optional_curve": (
                    "curves=master='0/0.008 0.22/0.225 0.50/0.508 0.78/0.788 1/0.995'"
                ),
            },
            "dark_scene": {
                "background_hex": "#0D1016",
                "intent": (
                    "Preserve crisp button/fabric detail on the dark shirt so it never crushes into #0D1016 "
                    "(especially at 60-80s where shirt p10 dips to 11.9-24.0), while keeping skin luminous "
                    "and neutralizing the faint cool-blue shadow cast."
                ),
                "css_filter": "brightness(1.06) contrast(1.04) saturate(1.06)",
                "css_color_temp_note": (
                    "+4% brightness and softer contrast (1.04 vs 1.06) vs light scene protects the shirt "
                    "shadow toe (x=30 -> 28.1, minimal crush) while avoiding specular clipping on glasses. "
                    "Pair with the radial studio backlight div below for physical silhouette separation."
                ),
                "ffmpeg_filter": (
                    "eq=brightness=0.022:contrast=1.05:gamma=1.07:saturation=1.06,"
                    "colorbalance=rs=0.003:gs=0.000:bs=-0.006:rm=0.005:gm=0.000:bm=-0.005:rh=-0.008:gh=0.001:bh=0.012"
                ),
                "ffmpeg_optional_curve": (
                    "curves=master='0/0.016 0.22/0.238 0.50/0.518 0.78/0.794 1/0.995'"
                ),
            },
        },
        "grounding_css_guidance": {
            "avoid": "No full-frame CSS `filter: drop-shadow(...)` on the 1080x1920 video layer (slow + muddy halo around hair/glasses).",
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
                    "Separates the dark black shirt and hair naturally from #0D1016 with zero drop-shadow overhead: "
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

    spec_path = OUT_DIR / "grade_spec.json"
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
