#!/usr/bin/env python3
"""Portrait video matting with Robust Video Matting (RVM) on CUDA fp16.

Prerequisite: local RobustVideoMatting code under work/models/rvm_code/ and
checkpoint weights (e.g. rvm_resnet50.pth) under work/models/.

Outputs:
  - work/speaker_alpha.webm : VP9 yuva420p alpha video (default)
  - work/speaker_alpha.mov  : (--prores) ProRes 4444 yuva444p10le
  - work/speaker_rgb.mp4 + work/speaker_mask.mp4 : (--dual) pixel-exact fallback
  - work/matting_qa/*.png   : (--qa-only) composited QA over #F4F2ED & #12161F + alpha
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from tqdm import tqdm

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_ROOT / "work" / "models"
RVM_CODE_DIR = MODELS_DIR / "rvm_code"

DEFAULT_INPUT = PROJECT_ROOT / "work" / "raw_cfr.mp4"
DEFAULT_WEBM = PROJECT_ROOT / "work" / "speaker_alpha.webm"
DEFAULT_PRORES = PROJECT_ROOT / "work" / "speaker_alpha.mov"
DEFAULT_RGB_MP4 = PROJECT_ROOT / "work" / "speaker_rgb.mp4"
DEFAULT_MASK_MP4 = PROJECT_ROOT / "work" / "speaker_mask.mp4"
DEFAULT_QA_DIR = PROJECT_ROOT / "work" / "matting_qa"

QA_LIGHT_HEX = (0xF4, 0xF2, 0xED)  # #F4F2ED off-white
QA_DARK_HEX = (0x12, 0x16, 0x1F)   # #12161F dark slate


def load_rvm_model(
    backbone: str,
    device: torch.device,
    use_fp16: bool,
    weights_path: Path | None = None,
) -> torch.nn.Module:
    """Load local RVM MattingNetwork weights with zero network calls."""
    if not RVM_CODE_DIR.exists():
        raise FileNotFoundError(f"Local RVM code directory not found: {RVM_CODE_DIR}")

    if str(RVM_CODE_DIR) not in sys.path:
        sys.path.insert(0, str(RVM_CODE_DIR))

    from model import MattingNetwork

    if weights_path is None:
        weights_path = MODELS_DIR / f"rvm_{backbone}.pth"
    if not weights_path.exists():
        raise FileNotFoundError(f"RVM weights not found: {weights_path}")

    model = MattingNetwork(backbone)
    state_dict = torch.load(str(weights_path), map_location="cpu", weights_only=True)
    model.load_state_dict(state_dict)
    model.eval().to(device)
    if use_fp16 and device.type == "cuda":
        model.half()
    return model


class ExposureStabilizer:
    """Gentle EMA luminance stabilizer computed strictly inside opaque foreground."""

    def __init__(self, ema_alpha: float = 0.05, max_shift: float = 0.06) -> None:
        self.ema_alpha = ema_alpha
        self.max_shift = max_shift
        self.ref_luma: float | None = None
        self.smooth_gain: float = 1.0

    def apply(self, rgb: torch.Tensor, pha: torch.Tensor) -> torch.Tensor:
        # rgb: [1, 3, H, W] float32 [0,1]; pha: [1, 1, H, W] float32 [0,1]
        mask = pha > 0.85
        count = int(mask.sum().item())
        if count < 500:
            return rgb
        luma = 0.2126 * rgb[:, 0:1] + 0.7152 * rgb[:, 1:2] + 0.0722 * rgb[:, 2:3]
        cur_luma = float(luma[mask].mean().item())
        if cur_luma < 1e-3:
            return rgb
        if self.ref_luma is None:
            self.ref_luma = cur_luma
            return rgb
        target_gain = max(1.0 - self.max_shift, min(1.0 + self.max_shift, self.ref_luma / cur_luma))
        self.smooth_gain = (1.0 - self.ema_alpha) * self.smooth_gain + self.ema_alpha * target_gain
        return (rgb * self.smooth_gain).clamp_(0.0, 1.0)


def refine_matte(
    src_f32: torch.Tensor,
    fgr_f32: torch.Tensor,
    pha_f32: torch.Tensor,
    noise_low: float = 0.03,
    noise_high: float = 0.97,
    orig_blend_start: float = 0.92,
    fill_interior: bool = True,
    prev_pha: torch.Tensor | None = None,
    alpha_ema: float = 0.0,
    stabilizer: ExposureStabilizer | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Post-process RVM fgr/pha for crisp edges, zero halo, and clean opaque interior.

    Returns (clean_rgb [1,3,H,W], refined_pha [1,1,H,W], next_prev_pha).
    """
    pha = pha_f32.clamp(0.0, 1.0)
    fgr = fgr_f32.clamp(0.0, 1.0)

    # Conservative interior hole protection (glasses/face/shirt dips only; outer wisps untouched).
    if fill_interior:
        solid = (pha > 0.65).float()
        closed = -F.max_pool2d(-F.max_pool2d(solid, kernel_size=9, stride=1, padding=4), kernel_size=9, stride=1, padding=4)
        interior = -F.max_pool2d(-closed, kernel_size=9, stride=1, padding=4)
        pha = torch.where(
            (interior > 0.5) & (pha > 0.25),
            torch.maximum(pha, closed * 0.98),
            pha,
        )

    # Smooth noise-floor clamp: alpha < 0.03 -> 0, alpha > 0.97 -> 1.
    denom = max(1e-4, noise_high - noise_low)
    pha = ((pha - noise_low) / denom).clamp_(0.0, 1.0)

    # Optional subtle temporal EMA only on semi-transparent edges (avoids hand ghosting).
    if alpha_ema > 0.0 and prev_pha is not None and prev_pha.shape == pha.shape:
        edge_zone = (pha > 0.05) & (pha < 0.95) & ((pha - prev_pha).abs() < 0.20)
        blended = prev_pha * alpha_ema + pha * (1.0 - alpha_ema)
        pha = torch.where(edge_zone, blended, pha)
    next_prev_pha = pha.detach()

    # Decontamination + interior sharpness blend:
    # - Hair & edges (pha <= orig_blend_start): 100% RVM predicted clean fgr (no white halo).
    # - Confident opaque interior (pha > orig_blend_start -> 1.0): blend smoothly into crisp original RGB.
    blend_denom = max(1e-4, 1.0 - orig_blend_start)
    orig_w = ((pha - orig_blend_start) / blend_denom).clamp_(0.0, 1.0)
    clean_rgb = (fgr * (1.0 - orig_w) + src_f32 * orig_w).clamp_(0.0, 1.0)

    if stabilizer is not None:
        clean_rgb = stabilizer.apply(clean_rgb, pha)

    # Zero invisible background RGB so VP9 alpha compression stays ultra clean.
    clean_rgb = torch.where(pha > 0.0, clean_rgb, torch.zeros_like(clean_rgb))
    return clean_rgb, pha, next_prev_pha


def frame_to_tensor(rgb_np: np.ndarray, device: torch.device) -> torch.Tensor:
    """Convert uint8 HxWx3 numpy frame to float32 [1,3,H,W] tensor in [0,1]."""
    t = torch.from_numpy(rgb_np).to(device=device, non_blocking=True)
    return t.permute(2, 0, 1).unsqueeze(0).contiguous().float().mul_(1.0 / 255.0)


class FFmpegPipe:
    """Subprocess wrapper around FFmpeg stdin pipe with async stderr draining."""

    def __init__(self, cmd: list[str], label: str) -> None:
        self.label = label
        self.cmd = cmd
        self._stderr_lines: list[str] = []
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self._drain_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._drain_thread.start()

    def _drain_stderr(self) -> None:
        assert self.proc.stderr is not None
        for raw in self.proc.stderr:
            text = raw.decode("utf-8", errors="replace").rstrip()
            if text:
                self._stderr_lines.append(text)
                if len(self._stderr_lines) > 80:
                    self._stderr_lines.pop(0)

    def write(self, data: bytes | memoryview) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(data)

    def close(self) -> None:
        if self.proc.stdin is not None:
            self.proc.stdin.close()
        rc = self.proc.wait()
        self._drain_thread.join(timeout=5.0)
        if rc != 0:
            tail = "\n".join(self._stderr_lines[-20:])
            raise RuntimeError(f"FFmpeg [{self.label}] exited with code {rc}:\n{tail}")


def _build_encoders(
    width: int,
    height: int,
    fps_str: str,
    webm_out: Path | None,
    prores_out: Path | None,
    dual_rgb_out: Path | None,
    dual_mask_out: Path | None,
) -> dict[str, FFmpegPipe]:
    encoders: dict[str, FFmpegPipe] = {}
    base_in = ["-y", "-f", "rawvideo", "-s", f"{width}x{height}", "-r", fps_str]

    if webm_out is not None:
        webm_out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", *base_in, "-pix_fmt", "rgba", "-i", "-",
            "-c:v", "libvpx-vp9",
            "-pix_fmt", "yuva420p",
            "-b:v", "6M",
            "-crf", "24",
            "-auto-alt-ref", "0",
            "-row-mt", "1",
            "-threads", "0",
            "-metadata:s:v:0", "alpha_mode=1",
            "-an",
            str(webm_out),
        ]
        encoders["webm"] = FFmpegPipe(cmd, "webm")

    if prores_out is not None:
        prores_out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", *base_in, "-pix_fmt", "rgba", "-i", "-",
            "-c:v", "prores_ks",
            "-profile:v", "4444",
            "-pix_fmt", "yuva444p10le",
            "-an",
            str(prores_out),
        ]
        encoders["prores"] = FFmpegPipe(cmd, "prores")

    if dual_rgb_out is not None and dual_mask_out is not None:
        dual_rgb_out.parent.mkdir(parents=True, exist_ok=True)
        dual_mask_out.parent.mkdir(parents=True, exist_ok=True)
        rgb_cmd = [
            "ffmpeg", *base_in, "-pix_fmt", "rgb24", "-i", "-",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-crf", "17",
            "-preset", "medium",
            "-movflags", "+faststart",
            "-an",
            str(dual_rgb_out),
        ]
        mask_cmd = [
            "ffmpeg", *base_in, "-pix_fmt", "gray", "-i", "-",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-crf", "17",
            "-preset", "medium",
            "-movflags", "+faststart",
            "-an",
            str(dual_mask_out),
        ]
        encoders["rgb"] = FFmpegPipe(rgb_cmd, "dual-rgb")
        encoders["mask"] = FFmpegPipe(mask_cmd, "dual-mask")

    return encoders


def _composite_over(rgb_u8: np.ndarray, alpha_f32: np.ndarray, bg_rgb: tuple[int, int, int]) -> np.ndarray:
    bg = np.array(bg_rgb, dtype=np.float32).reshape(1, 1, 3)
    comp = rgb_u8.astype(np.float32) * alpha_f32 + bg * (1.0 - alpha_f32)
    return np.clip(np.round(comp), 0, 255).astype(np.uint8)


def _save_qa_frame(
    qa_dir: Path,
    timestamp_sec: float,
    orig_rgb: np.ndarray,
    clean_rgb: np.ndarray,
    alpha_u8: np.ndarray,
) -> None:
    qa_dir.mkdir(parents=True, exist_ok=True)
    alpha_f32 = (alpha_u8.astype(np.float32) / 255.0)[..., None]
    light_img = _composite_over(clean_rgb, alpha_f32, QA_LIGHT_HEX)
    dark_img = _composite_over(clean_rgb, alpha_f32, QA_DARK_HEX)
    alpha_rgb = np.repeat(alpha_u8[..., None], 3, axis=2)

    stem = f"qa_{int(round(timestamp_sec)):02d}s"
    Image.fromarray(light_img).save(qa_dir / f"{stem}_light.png")
    Image.fromarray(dark_img).save(qa_dir / f"{stem}_dark.png")
    Image.fromarray(alpha_u8, mode="L").save(qa_dir / f"{stem}_alpha.png")

    # Side-by-side 4-panel comparison scaled to 540x960 per panel (2160x960 total).
    panel_size = (540, 960)
    panels = [
        Image.fromarray(orig_rgb).resize(panel_size, Image.Resampling.BILINEAR),
        Image.fromarray(light_img).resize(panel_size, Image.Resampling.BILINEAR),
        Image.fromarray(dark_img).resize(panel_size, Image.Resampling.BILINEAR),
        Image.fromarray(alpha_rgb).resize(panel_size, Image.Resampling.BILINEAR),
    ]
    sheet = Image.new("RGB", (panel_size[0] * len(panels), panel_size[1]))
    for idx, panel in enumerate(panels):
        sheet.paste(panel, (idx * panel_size[0], 0))
    sheet.save(qa_dir / f"{stem}_compare.png")


def _probe_video(video_path: Path) -> tuple[int, int, Fraction, float, int]:
    with av.open(str(video_path)) as container:
        stream = container.streams.video[0]
        width = stream.codec_context.width
        height = stream.codec_context.height
        fps_rate = stream.average_rate or stream.guessed_rate or Fraction(30, 1)
        if container.duration is not None:
            duration = float(container.duration / 1_000_000.0)
        elif stream.duration is not None and stream.time_base is not None:
            duration = float(stream.duration * stream.time_base)
        else:
            duration = 0.0
        total_frames = int(stream.frames or round(duration * float(fps_rate)))
    return width, height, fps_rate, duration, total_frames


def _seek_and_iter_rgb(container: av.container.InputContainer, start_sec: float):
    stream = container.streams.video[0]
    stream.thread_type = "AUTO"
    if start_sec > 0.0 and stream.time_base is not None:
        target_ts = int(start_sec / float(stream.time_base))
        container.seek(target_ts, stream=stream, backward=True, any_frame=False)
    for frame in container.decode(video=0):
        t = float(frame.pts * frame.time_base) if frame.pts is not None and frame.time_base is not None else 0.0
        if start_sec > 0.0 and t + 1e-3 < start_sec:
            continue
        yield t, frame.to_ndarray(format="rgb24")


@torch.inference_mode()
def run_qa_only(
    args: argparse.Namespace,
    model: torch.nn.Module,
    device: torch.device,
    use_fp16: bool,
) -> None:
    width, height, fps_rate, duration, _ = _probe_video(args.input)
    fps = float(fps_rate)
    timestamps = [float(x.strip()) for x in args.qa_times.split(",") if x.strip()]
    warmup_sec = max(0.0, args.qa_warmup_frames / max(1.0, fps))

    print(
        f"[matte-qa] Input: {args.input} ({width}x{height} @ {fps:.3f} fps, {duration:.2f}s) | "
        f"Timestamps: {timestamps}",
        flush=True,
    )

    saved = 0
    for ts in timestamps:
        if duration > 0.0 and ts > duration - 0.05:
            print(f"[matte-qa] Skipping {ts:.2f}s (beyond duration {duration:.2f}s)", flush=True)
            continue

        run_start = max(0.0, ts - warmup_sec)
        rec = [None, None, None, None]
        prev_pha = None
        last_orig = None
        last_clean = None
        last_alpha = None
        last_t = run_start

        with av.open(str(args.input)) as container:
            for t, rgb_np in _seek_and_iter_rgb(container, run_start):
                src_f32 = frame_to_tensor(rgb_np, device)
                src_in = src_f32.half() if (use_fp16 and device.type == "cuda") else src_f32
                fgr, pha, *rec = model(src_in, *rec, downsample_ratio=args.downsample_ratio)
                clean_rgb, refined_pha, prev_pha = refine_matte(
                    src_f32=src_f32,
                    fgr_f32=fgr.float(),
                    pha_f32=pha.float(),
                    noise_low=args.noise_low,
                    noise_high=args.noise_high,
                    orig_blend_start=args.orig_blend_start,
                    fill_interior=not args.no_fill_interior,
                    prev_pha=prev_pha,
                    alpha_ema=args.alpha_ema,
                    stabilizer=None,
                )
                last_orig = rgb_np
                last_clean = (
                    clean_rgb.squeeze(0).permute(1, 2, 0).mul(255.0).round().clamp(0, 255).byte().cpu().numpy()
                )
                last_alpha = (
                    refined_pha.squeeze(0).squeeze(0).mul(255.0).round().clamp(0, 255).byte().cpu().numpy()
                )
                last_t = t
                if t >= ts - (0.5 / max(1.0, fps)):
                    break

        if last_orig is not None and last_clean is not None and last_alpha is not None:
            _save_qa_frame(args.qa_dir, ts, last_orig, last_clean, last_alpha)
            saved += 1
            print(f"[matte-qa] Saved QA frame for target={ts:.2f}s (actual={last_t:.2f}s)", flush=True)

    print(f"[matte-qa] Done: saved {saved} timestamp sets into {args.qa_dir}", flush=True)


@torch.inference_mode()
def run_full_matting(
    args: argparse.Namespace,
    model: torch.nn.Module,
    device: torch.device,
    use_fp16: bool,
) -> None:
    width, height, fps_rate, duration, total_frames = _probe_video(args.input)
    fps_str = f"{fps_rate.numerator}/{fps_rate.denominator}"

    webm_out = args.out if args.out is not None else DEFAULT_WEBM
    prores_out = args.prores_out if args.prores else None
    dual_rgb_out = args.dual_rgb_out if args.dual else None
    dual_mask_out = args.dual_mask_out if args.dual else None

    if args.no_webm:
        webm_out = None
    if webm_out is None and prores_out is None and dual_rgb_out is None:
        raise ValueError("No outputs enabled. Remove --no-webm or enable --prores / --dual.")

    expected_frames = total_frames
    if args.start_sec > 0.0 and expected_frames > 0:
        expected_frames = max(0, expected_frames - int(round(args.start_sec * float(fps_rate))))
    if args.max_frames > 0:
        expected_frames = min(expected_frames, args.max_frames) if expected_frames > 0 else args.max_frames

    print(
        f"[matte] Input: {args.input} ({width}x{height} @ {float(fps_rate):.3f} fps, {duration:.2f}s) | "
        f"backbone={args.backbone}, downsample={args.downsample_ratio}, fp16={use_fp16}",
        flush=True,
    )

    encoders = _build_encoders(
        width=width,
        height=height,
        fps_str=fps_str,
        webm_out=webm_out,
        prores_out=prores_out,
        dual_rgb_out=dual_rgb_out,
        dual_mask_out=dual_mask_out,
    )

    rec = [None, None, None, None]
    prev_pha = None
    stabilizer = ExposureStabilizer() if args.stabilize_exposure else None
    processed = 0

    try:
        with av.open(str(args.input)) as container:
            pbar = tqdm(total=expected_frames or None, unit="frame", desc="RVM")
            try:
                for _, rgb_np in _seek_and_iter_rgb(container, args.start_sec):
                    src_f32 = frame_to_tensor(rgb_np, device)
                    src_in = src_f32.half() if (use_fp16 and device.type == "cuda") else src_f32
                    fgr, pha, *rec = model(src_in, *rec, downsample_ratio=args.downsample_ratio)
                    clean_rgb, refined_pha, prev_pha = refine_matte(
                        src_f32=src_f32,
                        fgr_f32=fgr.float(),
                        pha_f32=pha.float(),
                        noise_low=args.noise_low,
                        noise_high=args.noise_high,
                        orig_blend_start=args.orig_blend_start,
                        fill_interior=not args.no_fill_interior,
                        prev_pha=prev_pha,
                        alpha_ema=args.alpha_ema,
                        stabilizer=stabilizer,
                    )

                    need_rgba = ("webm" in encoders) or ("prores" in encoders)
                    if need_rgba:
                        rgba_u8 = (
                            torch.cat([clean_rgb, refined_pha], dim=1)
                            .squeeze(0)
                            .permute(1, 2, 0)
                            .mul(255.0)
                            .round()
                            .clamp(0, 255)
                            .byte()
                            .contiguous()
                            .cpu()
                            .numpy()
                        )
                        rgba_bytes = memoryview(rgba_u8)
                        if "webm" in encoders:
                            encoders["webm"].write(rgba_bytes)
                        if "prores" in encoders:
                            encoders["prores"].write(rgba_bytes)

                    if "rgb" in encoders:
                        rgb_u8 = (
                            clean_rgb.squeeze(0)
                            .permute(1, 2, 0)
                            .mul(255.0)
                            .round()
                            .clamp(0, 255)
                            .byte()
                            .contiguous()
                            .cpu()
                            .numpy()
                        )
                        mask_u8 = (
                            refined_pha.squeeze(0)
                            .squeeze(0)
                            .mul(255.0)
                            .round()
                            .clamp(0, 255)
                            .byte()
                            .contiguous()
                            .cpu()
                            .numpy()
                        )
                        encoders["rgb"].write(memoryview(rgb_u8))
                        encoders["mask"].write(memoryview(mask_u8))

                    processed += 1
                    pbar.update(1)
                    if processed % 60 == 0 and device.type == "cuda":
                        mem_mb = torch.cuda.memory_allocated() / (1024 ** 2)
                        pbar.set_postfix(vram_mb=f"{mem_mb:.0f}")
                    if args.max_frames > 0 and processed >= args.max_frames:
                        break
            finally:
                pbar.close()
    finally:
        first_err: BaseException | None = None
        for name, enc in encoders.items():
            try:
                enc.close()
            except BaseException as exc:
                print(f"[matte] Error closing encoder '{name}': {exc}", file=sys.stderr, flush=True)
                if first_err is None:
                    first_err = exc
        if first_err is not None:
            raise first_err

    outputs = [str(p) for p in (webm_out, prores_out, dual_rgb_out, dual_mask_out) if p is not None]
    print(f"[matte] Done: {processed} frames -> {', '.join(outputs)}", flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run RVM portrait matting on raw_cfr.mp4.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Input CFR video path.")
    parser.add_argument("--out", type=Path, default=DEFAULT_WEBM, help="Primary VP9 WebM alpha path.")
    parser.add_argument("--prores", action="store_true", help="Also emit ProRes 4444 .mov.")
    parser.add_argument("--prores-out", type=Path, default=DEFAULT_PRORES)
    parser.add_argument(
        "--dual",
        action="store_true",
        help="Also emit dual H.264 RGB + grayscale alpha mask MP4s.",
    )
    parser.add_argument("--dual-rgb-out", type=Path, default=DEFAULT_RGB_MP4)
    parser.add_argument("--dual-mask-out", type=Path, default=DEFAULT_MASK_MP4)
    parser.add_argument("--no-webm", action="store_true", help="Skip primary WebM output.")
    parser.add_argument(
        "--backbone",
        choices=("resnet50", "mobilenetv3"),
        default="resnet50",
        help="RVM backbone. Default: resnet50.",
    )
    parser.add_argument("--weights", type=Path, default=None, help="Override weights .pth path.")
    parser.add_argument(
        "--downsample-ratio",
        type=float,
        default=0.35,
        help="RVM downsample ratio tuned for 1080x1920 portrait on 4 GB VRAM. Default: 0.35.",
    )
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--fp32", action="store_true", help="Disable CUDA fp16 inference.")
    parser.add_argument("--start-sec", type=float, default=0.0, help="Start offset in seconds.")
    parser.add_argument("--max-frames", type=int, default=0, help="Limit frame count (0 = all).")
    parser.add_argument("--noise-low", type=float, default=0.03)
    parser.add_argument("--noise-high", type=float, default=0.97)
    parser.add_argument("--orig-blend-start", type=float, default=0.92)
    parser.add_argument("--alpha-ema", type=float, default=0.0, help="Optional edge alpha EMA (0 = off).")
    parser.add_argument("--no-fill-interior", action="store_true")
    parser.add_argument("--stabilize-exposure", action="store_true")
    parser.add_argument(
        "--qa-only",
        action="store_true",
        help="Save composited QA PNGs (#F4F2ED light, #12161F dark, alpha) instead of encoding video.",
    )
    parser.add_argument("--qa-times", default="2,10,28,45,65,78")
    parser.add_argument("--qa-dir", type=Path, default=DEFAULT_QA_DIR)
    parser.add_argument("--qa-warmup-frames", type=int, default=15)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.input.exists():
        print(f"[matte] Error: input video not found: {args.input}", file=sys.stderr)
        return 1

    if args.device == "cpu":
        device = torch.device("cpu")
    elif args.device == "cuda":
        if not torch.cuda.is_available():
            print("[matte] Error: CUDA requested but not available.", file=sys.stderr)
            return 1
        device = torch.device("cuda")
    else:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    use_fp16 = (not args.fp32) and device.type == "cuda"
    model = load_rvm_model(
        backbone=args.backbone,
        device=device,
        use_fp16=use_fp16,
        weights_path=args.weights,
    )

    if args.qa_only:
        run_qa_only(args, model, device, use_fp16)
    else:
        run_full_matting(args, model, device, use_fp16)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
