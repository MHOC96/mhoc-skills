#!/usr/bin/env python3
"""Portrait video matting with Robust Video Matting (RVM), on an NVIDIA GPU or a plain CPU.

Two engines, picked automatically (--engine auto):
  - torch : CUDA fp16. Needs the RVM code in <models>/rvm_code/ and rvm_<backbone>.pth.
  - onnx  : onnxruntime on the CPU, about 1-2 s per 1080p frame. The .onnx weights are
            downloaded on first use, checked against a pinned SHA-256 and cached.
RVM code and weights are GPL-3.0: they are fetched on demand and never bundled here.

Two jobs:
  1. Cut the speaker out of the whole video, to place on new backgrounds (default).
       matte_rvm.py --input work/raw_cfr.mp4
  2. Matte a few seconds, to put a giant word BEHIND the speaker in the same footage.
       matte_rvm.py --input media/speaker.mp4 --range 177:267 --crop-bottom 1088 \\
                    --out remotion/public/media/matte_177.webm
     --range is [start, end) in frames, and frame 0 of the output is frame <start> of the
     input. Pixels keep their ORIGINAL colour (--rgb source), so laying the matte over the
     footage changes nothing except where a graphic sits between the two.
     In Remotion play it with <Video> from @remotion/media. In 4.0.552, <OffthreadVideo
     transparent> darkens a WebM's shadows, so dark hair visibly changes when it appears.

What the matte covers: the person, plus objects in front of the torso such as a microphone,
because a word behind the person must be behind those too. Parts of a stand that stick out
beyond the body are not covered, so keep the word clear of them.

  3. Cut out the person and chosen props for a few seconds, to replace the whole room.
       matte_rvm.py --input media/speaker.mp4 --range 122:177 --rgb clean \\
                    --body-points points.json --hair-line 780 \\
                    --prop-mask mic.png --prop-mask cable.png --prop-frame 122 --out full_122.webm

Outputs (defaults under <project>/work, see --project-root):
  - speaker_alpha.webm : VP9 yuva420p alpha video (default)
  - speaker_alpha.mov  : (--prores) ProRes 4444 yuva444p10le
  - speaker_rgb.mp4 + speaker_mask.mp4 : (--dual) pixel-exact fallback
  - matting_qa/*.png   : (--qa-only) composited QA over #F4F2ED & #12161F + alpha
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import threading
import time
import urllib.request
from fractions import Fraction
from pathlib import Path
from typing import Iterator

import av
import cv2
import numpy as np
from av.video.reformatter import Interpolation
from PIL import Image
from tqdm import tqdm

# torch is imported only when the torch engine is used, so CPU-only setups do not need it.
torch = None
F = None

SCRIPT_DIR = Path(__file__).resolve().parent
RVM_RELEASE = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/"
ONNX_SHA256 = {
    "rvm_mobilenetv3_fp32.onnx": "88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828",
    "rvm_resnet50_fp32.onnx": "25db300fcb6ee27f941a1b52c97856e8d1f13c7f35817f81a612f89af0e8a85c",
}

SAM2_REPO = "facebook/sam2.1-hiera-small"
SAM2_REVISION = "ee5bba1d82bb8749febdf90f45e84b687142ba03"

QA_LIGHT_HEX = (0xF4, 0xF2, 0xED)  # #F4F2ED off-white
QA_DARK_HEX = (0x12, 0x16, 0x1F)   # #12161F dark slate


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


def find_model(root: Path, name: str) -> Path | None:
    for d in (root / "models", root / "work" / "models"):
        for hit in (d / name, d / "rvm" / name):
            if hit.exists():
                return hit
    return None


def fetch_onnx(root: Path, backbone: str) -> Path:
    name = f"rvm_{backbone}_fp32.onnx"
    hit = find_model(root, name)
    if hit is not None:
        return hit
    base = root / "models" if (root / "models").is_dir() else root / "work" / "models"
    dest = base / "rvm" / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[matte] Downloading {RVM_RELEASE}{name} (GPL-3.0)", flush=True)
    with urllib.request.urlopen(RVM_RELEASE + name, timeout=120) as r:
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    if got != ONNX_SHA256[name]:
        raise RuntimeError(f"Checksum mismatch for {name}: {got}")
    dest.write_bytes(data)
    return dest


def import_torch() -> None:
    global torch, F
    if torch is None:
        import torch as _torch
        import torch.nn.functional as _F

        torch, F = _torch, _F


def load_rvm_model(
    root: Path,
    backbone: str,
    device: torch.device,
    use_fp16: bool,
    weights_path: Path | None = None,
) -> torch.nn.Module:
    """Load local RVM MattingNetwork weights with zero network calls."""
    code_dir = find_model(root, "rvm_code")
    if code_dir is None:
        raise FileNotFoundError(
            f"Local RVM code not found: expected {root / 'work' / 'models' / 'rvm_code'} "
            "(github.com/PeterL1n/RobustVideoMatting, GPL-3.0). Use --engine onnx to run without it."
        )
    if str(code_dir) not in sys.path:
        sys.path.insert(0, str(code_dir))

    from model import MattingNetwork

    if weights_path is None:
        weights_path = find_model(root, f"rvm_{backbone}.pth")
    if weights_path is None or not weights_path.exists():
        raise FileNotFoundError(f"RVM weights not found: {weights_path or f'rvm_{backbone}.pth'}")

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
    interior_margin: int = 9,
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
        interior = -F.max_pool2d(-closed, kernel_size=interior_margin, stride=1, padding=interior_margin // 2)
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


def refine_matte_np(
    src: np.ndarray,
    fgr: np.ndarray,
    pha: np.ndarray,
    args: argparse.Namespace,
    prev_pha: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray]:
    """NumPy/OpenCV twin of refine_matte. HxWx3 and HxW float32 in, same out."""
    pha = np.clip(pha, 0.0, 1.0)
    if not args.no_fill_interior:
        k = np.ones((9, 9), np.uint8)
        closed = cv2.morphologyEx((pha > 0.65).astype(np.uint8), cv2.MORPH_CLOSE, k)
        margin = np.ones((args.interior_margin, args.interior_margin), np.uint8)
        interior = cv2.erode(closed, margin, borderValue=1)
        pha = np.where((interior > 0) & (pha > 0.25), np.maximum(pha, 0.98), pha)
    pha = np.clip((pha - args.noise_low) / max(1e-4, args.noise_high - args.noise_low), 0.0, 1.0)
    if args.alpha_ema > 0.0 and prev_pha is not None:
        edge = (pha > 0.05) & (pha < 0.95) & (np.abs(pha - prev_pha) < 0.20)
        pha = np.where(edge, prev_pha * args.alpha_ema + pha * (1.0 - args.alpha_ema), pha)
    pha = pha.astype(np.float32)
    if args.rgb == "source":
        return src, pha
    w = np.clip((pha - args.orig_blend_start) / max(1e-4, 1.0 - args.orig_blend_start), 0.0, 1.0)[..., None]
    return np.clip(fgr, 0.0, 1.0) * (1.0 - w) + src * w, pha


def to_u8(x: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(x * 255.0), 0, 255).astype(np.uint8)


def blank_far_background(rgb: np.ndarray, alpha: np.ndarray, margin: int = 24) -> np.ndarray:
    """Zero RGB the viewer can never see, but keep a margin of true colour outside the edge.

    Cutting to black exactly at the edge would let chroma subsampling and VP9 smear a dark
    line into the visible hair.
    """
    k = np.ones((2 * margin + 1, 2 * margin + 1), np.uint8)
    return np.where(cv2.dilate((alpha > 0).astype(np.uint8), k)[..., None] > 0, rgb, 0).astype(np.uint8)


class OnnxEngine:
    """RVM through onnxruntime on the CPU."""

    def __init__(self, args: argparse.Namespace, root: Path) -> None:
        import onnxruntime as ort

        weights = args.weights or fetch_onnx(root, args.backbone)
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        if args.threads > 0:
            opts.intra_op_num_threads = args.threads
        self.session = ort.InferenceSession(str(weights), opts, providers=["CPUExecutionProvider"])
        self.args = args
        self.label = f"onnx/cpu {Path(weights).name}"
        self.reset()

    def reset(self) -> None:
        self.rec = [np.zeros((1, 1, 1, 1), np.float32)] * 4
        self.prev_pha: np.ndarray | None = None
        self.gain = 1.0
        self.ref_luma: float | None = None

    def process(self, rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        src = rgb.astype(np.float32) / 255.0
        fgr, pha, *self.rec = self.session.run(
            ["fgr", "pha", "r1o", "r2o", "r3o", "r4o"],
            {
                "src": src.transpose(2, 0, 1)[None],
                **{f"r{i + 1}i": r for i, r in enumerate(self.rec)},
                "downsample_ratio": np.array([self.args.downsample_ratio], np.float32),
            },
        )
        out, self.prev_pha = refine_matte_np(src, fgr[0].transpose(1, 2, 0), pha[0, 0], self.args, self.prev_pha)
        if self.args.stabilize_exposure:
            out = self._stabilize(out, self.prev_pha)
        alpha = to_u8(self.prev_pha)
        if self.args.rgb == "source":
            return blank_far_background(rgb, alpha), alpha
        return to_u8(np.where(self.prev_pha[..., None] > 0.0, out, 0.0)), alpha

    def _stabilize(self, rgb: np.ndarray, pha: np.ndarray) -> np.ndarray:
        """Same rule as ExposureStabilizer."""
        mask = pha > 0.85
        luma = float((rgb[mask] @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean()) if mask.sum() >= 500 else 0.0
        if luma < 1e-3:
            return rgb
        if self.ref_luma is None:
            self.ref_luma = luma
            return rgb
        self.gain = 0.95 * self.gain + 0.05 * min(1.06, max(0.94, self.ref_luma / luma))
        return np.clip(rgb * self.gain, 0.0, 1.0)


class TorchEngine:
    """RVM through PyTorch: CUDA fp16, or CPU when asked for."""

    def __init__(self, args: argparse.Namespace, root: Path, device: torch.device) -> None:
        self.args = args
        self.device = device
        self.half = (not args.fp32) and device.type == "cuda"
        self.model = load_rvm_model(root, args.backbone, device, self.half, args.weights)
        self.label = f"torch/{device.type} {args.backbone} fp16={self.half}"
        self.reset()

    def reset(self) -> None:
        self.rec = [None] * 4
        self.prev_pha = None
        self.stabilizer = ExposureStabilizer() if self.args.stabilize_exposure else None

    def process(self, rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        args = self.args
        with torch.inference_mode():
            src = frame_to_tensor(rgb, self.device)
            fgr, pha, *self.rec = self.model(
                src.half() if self.half else src, *self.rec, downsample_ratio=args.downsample_ratio
            )
            clean, pha, self.prev_pha = refine_matte(
                src_f32=src,
                fgr_f32=fgr.float(),
                pha_f32=pha.float(),
                noise_low=args.noise_low,
                noise_high=args.noise_high,
                orig_blend_start=args.orig_blend_start,
                fill_interior=not args.no_fill_interior,
                interior_margin=args.interior_margin,
                prev_pha=self.prev_pha,
                alpha_ema=args.alpha_ema,
                stabilizer=self.stabilizer,
            )
            rgba = torch.cat([clean, pha], dim=1)[0].permute(1, 2, 0).mul(255.0).round().clamp(0, 255)
            out = rgba.byte().contiguous().cpu().numpy()
        if args.rgb == "source":
            return blank_far_background(rgb, out[..., 3]), out[..., 3]
        return out[..., :3], out[..., 3]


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
    crf: int = 24,
    bitrate: str = "6M",
    cpu_used: int = 1,
) -> dict[str, FFmpegPipe]:
    encoders: dict[str, FFmpegPipe] = {}
    base_in = ["-y", "-f", "rawvideo", "-s", f"{width}x{height}", "-r", fps_str]

    if webm_out is not None:
        webm_out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", *base_in, "-pix_fmt", "rgba", "-i", "-",
            # Convert with the BT.709 matrix and say so: FFmpeg would otherwise use BT.601
            # and the matte would not match the footage underneath it.
            # WebM stores whole milliseconds. Round them DOWN: 66.67 ms stored as 67 is later
            # than frame 2 is due, and a player may then show frame 1 again.
            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuva420p,"
            f"settb=1/1000,setpts=floor(N*1000/({fps_str}))",
            "-fps_mode", "passthrough", "-enc_time_base", "1:1000",
            "-c:v", "libvpx-vp9",
            "-b:v", bitrate,
            "-crf", str(crf),
            "-deadline", "good",
            "-cpu-used", str(cpu_used),
            "-g", "30",
            "-auto-alt-ref", "0",
            "-row-mt", "1",
            "-threads", "0",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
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

    whole = abs(timestamp_sec - round(timestamp_sec)) < 0.005
    stem = f"qa_{int(round(timestamp_sec)):02d}s" if whole else f"qa_{timestamp_sec:05.2f}s"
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


def iter_frames(
    path: Path, start: int, end: int, fps: float, crop_bottom: int, exact_color: bool = False
) -> Iterator[tuple[int, np.ndarray]]:
    """Yield (frame index, RGB) for [start, end), exact to the frame after a keyframe seek.

    exact_color rounds the YUV to RGB conversion properly; the fast default is one level darker,
    which counts when the result is laid over the same footage.
    """
    flags = Interpolation.BICUBIC | Interpolation.ACCURATE_RND | Interpolation.FULL_CHR_H_INT
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        origin = stream.start_time or 0
        if start > 0:
            container.seek(origin + int(start / fps / float(stream.time_base)), stream=stream, backward=True)
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            n = round(float((frame.pts - origin) * stream.time_base) * fps)
            if n < start:
                continue
            if n >= end:
                break
            rgb = frame.to_ndarray(format="rgb24", interpolation=flags) if exact_color else frame.to_ndarray(format="rgb24")
            yield n, rgb[:crop_bottom] if crop_bottom else rgb


def iter_with_warmup(
    args: argparse.Namespace, start: int, end: int, fps: float
) -> Iterator[tuple[int, np.ndarray, bool]]:
    """Yield (index, RGB, keep). Frames with keep=False only settle RVM's recurrent memory.

    mirror: play the first frames of the range backwards, then forwards. The range usually
            starts on a cut, and this never shows the network the previous shot.
    before: use the real frames before the range.
    """
    n = max(0, args.warmup_frames)
    if n and args.warmup == "before":
        for i, rgb in iter_frames(args.input, max(0, start - n), end, fps, args.crop_bottom, args.rgb == "source"):
            yield i, rgb, i >= start
        return
    source = iter_frames(args.input, start, end, fps, args.crop_bottom, args.rgb == "source")
    if n:
        lead = [f for _, f in zip(range(min(n + 1, end - start)), source)]
        for i, rgb in reversed(lead[1:]):
            yield i, rgb, False
        for i, rgb in lead:
            yield i, rgb, True
    for i, rgb in source:
        yield i, rgb, True


def shadow_lift(rgb: np.ndarray) -> np.ndarray:
    """Brighten shadows, so black clothing separates from a black chair."""
    return (np.power(rgb.astype(np.float32) / 255.0, 0.45) * 255.0).astype(np.uint8)


def segment_body(args: argparse.Namespace, root: Path, start: int, end: int, fps: float) -> np.ndarray:
    """Per-frame body logits from SAM 2.1, guided by points clicked on the first frame.

    RVM keeps whatever touches the person, such as a chair. SAM 2 can be told what is not body.
    """
    cache = args.body_cache
    points = json.loads(args.body_points.read_text(encoding="utf-8"))
    if cache and cache.exists():
        logits = np.load(cache)
        if len(logits) == end - start:
            return logits.astype(np.float32)
        raise ValueError(f"{cache} holds {len(logits)} frames, the range has {end - start}: delete it")
    import_torch()
    from transformers import Sam2VideoModel, Sam2VideoProcessor

    if args.threads > 0:
        torch.set_num_threads(args.threads)
    source = find_model(root, "sam2") or SAM2_REPO
    revision = {} if isinstance(source, Path) else {"revision": SAM2_REVISION}
    model = Sam2VideoModel.from_pretrained(source, **revision).eval()
    processor = Sam2VideoProcessor.from_pretrained(source, **revision)
    keys = sorted({*range(0, end - start, max(1, args.body_step)), end - start - 1})
    wanted = set(keys)
    frames = iter_frames(args.input, start, end, fps, args.crop_bottom)
    video = [shadow_lift(rgb) for i, rgb in frames if i - start in wanted]
    session = processor.init_video_session(video=video, inference_device="cpu", dtype=torch.float32)
    body, other = points["body"], points.get("not_body", [])
    processor.add_inputs_to_inference_session(
        inference_session=session,
        frame_idx=0,
        obj_ids=1,
        input_points=[[[[float(x), float(y)] for x, y in body + other]]],
        input_labels=[[[1] * len(body) + [0] * len(other)]],
    )
    out = []
    with torch.inference_mode():
        for i in tqdm(range(len(video)), unit="frame", desc="SAM2"):
            out.append(model(inference_session=session, frame_idx=i).pred_masks[0, 0].float().numpy())
    logits = np.stack(out)
    if len(keys) < end - start:
        # Blend between key frames. Hands that move in between are caught by combine().
        at = np.interp(np.arange(end - start), keys, np.arange(len(keys)))
        low = np.floor(at).astype(int)
        high = np.minimum(low + 1, len(keys) - 1)
        part = (at - low)[:, None, None].astype(np.float32)
        logits = np.clip(logits, -8, 8)
        logits = logits[low] * (1 - part) + logits[high] * part
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, logits.astype(np.float16))
    return logits


def gradient(rgb: np.ndarray) -> np.ndarray:
    grey = cv2.cvtColor(shadow_lift(rgb), cv2.COLOR_RGB2GRAY).astype(np.float32)
    grey = cv2.GaussianBlur(grey, (0, 0), 1.0)
    return cv2.magnitude(cv2.Sobel(grey, cv2.CV_32F, 1, 0), cv2.Sobel(grey, cv2.CV_32F, 0, 1))


class PropTracker:
    """Moves hand-drawn masks of things like a microphone arm with small shifts of the picture."""

    def __init__(self, args: argparse.Namespace, start: int, end: int, fps: float, reach: int = 16) -> None:
        self.masks = []
        for path in args.prop_mask:
            mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            if mask is None:
                raise FileNotFoundError(f"Cannot read prop mask {path}")
            self.masks.append(mask)
        # A median over a few frames around the reference frame hides hands and noise.
        near = [rgb for _, rgb in iter_frames(args.input, args.prop_frame, args.prop_frame + 24, fps, 0)][::4]
        ref = gradient(np.median(np.stack(near), axis=0).astype(np.uint8))
        found = [[] for _ in self.masks]
        for _, rgb in iter_frames(args.input, start, end, fps, 0):
            grad = gradient(rgb)
            for k, mask in enumerate(self.masks):
                x, y, w, h = cv2.boundingRect((mask > 20).astype(np.uint8))
                x0, y0 = max(reach, x), max(reach, y)
                x1, y1 = min(mask.shape[1] - reach, x + w), min(mask.shape[0] - reach, y + h)
                score = cv2.matchTemplate(
                    grad[y0 - reach : y1 + reach, x0 - reach : x1 + reach],
                    ref[y0:y1, x0:x1],
                    cv2.TM_CCORR_NORMED,
                    mask=(cv2.dilate(mask, np.ones((5, 5), np.uint8))[y0:y1, x0:x1] > 20).astype(np.float32),
                )
                _, best, _, (px, py) = cv2.minMaxLoc(score)

                def peak(a: float, b: float, c: float) -> float:
                    return 0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c < 0 else 0.0

                sx = peak(*score[py, px - 1 : px + 2]) if 0 < px < 2 * reach else 0.0
                sy = peak(*score[py - 1 : py + 2, px]) if 0 < py < 2 * reach else 0.0
                found[k].append((px - reach + sx, py - reach + sy, best))
        self.shifts = []
        for path, track in zip(args.prop_mask, found):
            t = np.array(track)
            pad = np.pad(t[:, :2], ((4, 4), (0, 0)), mode="edge")
            smooth = np.stack([np.median(pad[i : i + 9], axis=0) for i in range(len(t))])
            pad = np.pad(smooth, ((3, 3), (0, 0)), mode="edge")
            smooth = np.stack([pad[i : i + 7].mean(axis=0) for i in range(len(t))])
            self.shifts.append(smooth)
            print(
                f"[matte] Prop {path.name}: shift x {smooth[:, 0].min():.1f}..{smooth[:, 0].max():.1f}, "
                f"y {smooth[:, 1].min():.1f}..{smooth[:, 1].max():.1f} px, match {t[:, 2].min():.2f}+",
                flush=True,
            )

    def mask(self, i: int) -> np.ndarray:
        out = np.zeros(self.masks[0].shape, np.float32)
        for mask, shift in zip(self.masks, self.shifts):
            m = np.float32([[1, 0, shift[i][0]], [0, 1, shift[i][1]]])
            # Replicated borders keep a prop that leaves the frame attached to the frame edge.
            moved = cv2.warpAffine(mask, m, (mask.shape[1], mask.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            out = np.maximum(out, moved.astype(np.float32) / 255.0)
        return out


def smoothstep(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def body_gate(
    logits: np.ndarray, rgb: np.ndarray, prop: np.ndarray | None, points: dict
) -> np.ndarray:
    """SAM 2's coarse mask, brought to full size, cleaned up and fitted to the picture's edges."""
    h, w = rgb.shape[:2]
    gate = cv2.resize(logits, (w, h), interpolation=cv2.INTER_CUBIC)
    solid = (gate > 0).astype(np.uint8)
    if prop is not None:
        # The prop hides part of the body: bridge the slit it leaves.
        near = cv2.dilate((prop > 0.5).astype(np.uint8), np.ones((31, 31), np.uint8))
        joined = cv2.morphologyEx(solid | (prop > 0.5).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        solid = np.where(near > 0, joined, solid)
    solid_boxes = points.get("solid", [])
    for x0, y0, x1, y1 in solid_boxes:
        solid[y0:y1, x0:x1] = 1
    n, labels, stats, centres = cv2.connectedComponentsWithStats(1 - solid)
    small = [
        i for i in range(1, n)
        if stats[i, cv2.CC_STAT_AREA] < 2500
        # Clothing seen between fingers: a hole beside or inside a solid box.
        or any(x0 - 40 < centres[i][0] < x1 + 80 and y0 < centres[i][1] < y1 for x0, y0, x1, y1 in solid_boxes)
        and stats[i, cv2.CC_STAT_AREA] < 40000
    ]
    solid[np.isin(labels, small)] = 1
    n, labels, stats, _ = cv2.connectedComponentsWithStats(solid)
    if n > 2:
        big = stats[1:, cv2.CC_STAT_AREA].max()
        solid[np.isin(labels, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] < 0.01 * big])] = 0
    mask = cv2.GaussianBlur(solid.astype(np.float32), (0, 0), 2.5)
    # Guided filter: slide the edge onto the nearest edge in the picture.
    guide = shadow_lift(rgb).astype(np.float32).mean(axis=2) / 255.0
    box = lambda x: cv2.blur(x, (17, 17))
    mg, mm = box(guide), box(mask)
    a = (box(guide * mask) - mg * mm) / (box(guide * guide) - mg * mg + 4e-4)
    return smoothstep(box(a) * guide + box(mm - a * mg), 0.25, 0.75).astype(np.float32)


def apply_clear(alpha: np.ndarray, rgb: np.ndarray, points: dict) -> np.ndarray:
    """Remove the hand-drawn areas that are never body."""
    for key in ("clear", "clear_dark"):
        if not points.get(key):
            continue
        cut = np.zeros(alpha.shape, np.uint8)
        for polygon in points[key]:
            cv2.fillPoly(cut, [np.array(polygon, np.int32)], 255)
        cut = cv2.GaussianBlur(cut, (0, 0), 2.0).astype(np.float32) / 255.0
        alpha = alpha * (1.0 - cut * (1.0 if key == "clear" else 1.0 - bright_pixels(rgb)))
    return alpha.astype(np.float32)


def bright_pixels(rgb: np.ndarray) -> np.ndarray:
    """1 for lit skin, 0 for black clothing and furniture."""
    return smoothstep(cv2.blur(rgb.max(axis=2).astype(np.float32), (5, 5)), 70.0, 115.0)


def combine(
    alpha: np.ndarray, gate: np.ndarray, rgb: np.ndarray, prop: np.ndarray | None, hair_line: int, points: dict,
    reach: int = 19,
) -> np.ndarray:
    """RVM's fine edge where it found one, the body gate where RVM kept furniture, props on top."""
    if points.get("solid"):
        # RVM can also lose things inside the body, such as a white stripe beside the microphone.
        sure = np.zeros(alpha.shape, np.float32)
        for x0, y0, x1, y1 in points["solid"]:
            sure[y0:y1, x0:x1] = 1.0
        alpha = np.maximum(alpha, cv2.GaussianBlur(sure, (0, 0), 3))
    seen = cv2.GaussianBlur(cv2.dilate((alpha < 0.5).astype(np.float32), np.ones((25, 25), np.uint8)), (0, 0), 4)
    wide = cv2.GaussianBlur(cv2.dilate(gate, np.ones((reach, reach), np.uint8)), (0, 0), 3)
    # Just outside the gate, trust RVM for bright pixels (skin, blurred fingers) but not for
    # dark ones: next to dark clothing those are usually the chair, and would show as a spur.
    tight = gate + np.maximum(wide - gate, 0.0) * bright_pixels(rgb)
    rows = np.arange(alpha.shape[0], dtype=np.float32)[:, None]
    hair = 1.0 - smoothstep(rows, hair_line - 30, hair_line)
    wide = hair + tight * (1.0 - hair)
    seen = np.maximum(seen, hair)
    inner = tight if reach > 19 else gate
    out = np.minimum(alpha, wide) * seen + np.minimum(alpha, inner) * (1.0 - seen)
    out = apply_clear(out, rgb, points)
    return out if prop is None else np.maximum(out, prop)


def pull_edge_color(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Give soft edge pixels the colour of the nearest solid pixel, so no room light rides along."""
    solid = (alpha > 0.97).astype(np.uint8)
    core = cv2.erode(solid, np.ones((5, 5), np.uint8))
    # Things too thin to have an inside, such as a cable, supply their own colour.
    core |= solid & (1 - cv2.dilate(core, np.ones((7, 7), np.uint8)))
    if not core.any():
        return rgb
    _, labels = cv2.distanceTransformWithLabels(1 - core, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    table = np.zeros((labels.max() + 1, 3), np.float32)
    table[labels[core > 0]] = cv2.blur(rgb, (3, 3))[core > 0]
    pulled = cv2.GaussianBlur(table[labels], (0, 0), 1.5)
    w = (1.0 - smoothstep(alpha, 0.75, 1.0))[..., None]
    return np.clip(np.rint(rgb * (1.0 - w) + pulled * w), 0, 255).astype(np.uint8)


def run_qa_only(args: argparse.Namespace, engine: OnnxEngine | TorchEngine) -> None:
    width, height, fps_rate, duration, total = _probe_video(args.input)
    fps = float(fps_rate)
    if args.qa_times != "auto":
        timestamps = [float(x.strip()) for x in args.qa_times.split(",") if x.strip()]
    elif args.frame_range:
        a, b = args.frame_range
        timestamps = [int(n) / fps for n in np.linspace(a, b - 1, 4)]
    else:
        timestamps = [round(float(t), 2) for t in np.linspace(0.03, 0.97, 6) * duration]
    print(
        f"[matte-qa] Input: {args.input} ({width}x{height} @ {fps:.3f} fps, {duration:.2f}s) | "
        f"{engine.label} | Timestamps: {[round(t, 2) for t in timestamps]}",
        flush=True,
    )

    saved = 0
    for ts in timestamps:
        if duration > 0.0 and ts > duration - 0.05:
            print(f"[matte-qa] Skipping {ts:.2f}s (beyond duration {duration:.2f}s)", flush=True)
            continue
        target = min(total - 1, round(ts * fps))
        engine.reset()
        last = None
        for i, rgb in iter_frames(args.input, max(0, target - args.qa_warmup_frames), target + 1, fps, args.crop_bottom, args.rgb == "source"):
            last = (i, rgb, *engine.process(rgb))
        if last is not None:
            i, orig, clean, alpha = last
            _save_qa_frame(args.qa_dir, ts, orig, clean, alpha)
            saved += 1
            print(f"[matte-qa] Saved QA frame for target={ts:.2f}s (frame {i})", flush=True)

    print(f"[matte-qa] Done: saved {saved} timestamp sets into {args.qa_dir}", flush=True)


def partial(path: Path | None) -> Path | None:
    """Name to encode under until the file is complete: matte.webm -> matte.partial.webm"""
    return None if path is None else path.with_name(f"{path.stem}.partial{path.suffix}")


def run_full_matting(args: argparse.Namespace, engine: OnnxEngine | TorchEngine) -> None:
    width, height, fps_rate, duration, total = _probe_video(args.input)
    fps = float(fps_rate)
    if args.frame_range:
        start, end = args.frame_range
        if end > total:
            raise ValueError(f"--range {start}:{end} runs past the last frame ({total} frames)")
    else:
        start = int(np.ceil(max(0.0, args.start_sec) * fps - 1e-2))
        end = total + 1  # tolerate a frame count that is one short in the container header
        if args.max_frames > 0:
            end = min(end, start + args.max_frames)

    webm_out = None if args.no_webm else args.out
    prores_out = args.prores_out if args.prores else None
    dual_rgb_out = args.dual_rgb_out if args.dual else None
    dual_mask_out = args.dual_mask_out if args.dual else None
    if webm_out is None and prores_out is None and dual_rgb_out is None:
        raise ValueError("No outputs enabled. Remove --no-webm or enable --prores / --dual.")

    print(
        f"[matte] Input: {args.input} ({width}x{height} @ {fps:.3f} fps, {duration:.2f}s) | {engine.label} | "
        f"frames [{start}, {min(end, total)}) | downsample={args.downsample_ratio} | rgb={args.rgb} | "
        f"warm-up={args.warmup_frames} ({args.warmup})",
        flush=True,
    )

    gates = segment_body(args, args.root, start, end, fps) if args.body_points else None
    props = PropTracker(args, start, end, fps) if args.prop_mask else None
    points = json.loads(args.body_points.read_text(encoding="utf-8")) if args.body_points else {}

    encoders = _build_encoders(
        width=width,
        height=height,
        fps_str=f"{fps_rate.numerator}/{fps_rate.denominator}",
        webm_out=partial(webm_out),
        prores_out=partial(prores_out),
        dual_rgb_out=partial(dual_rgb_out),
        dual_mask_out=partial(dual_mask_out),
        crf=args.crf,
        bitrate=args.bitrate,
        cpu_used=args.cpu_used,
    )
    pad = height - args.crop_bottom if args.crop_bottom else 0
    processed = 0
    expected = start
    infer, seen = 0.0, 0
    t0 = time.time()
    failed = False
    try:
        with tqdm(total=max(0, min(end, total) - start) or None, unit="frame", desc="RVM") as pbar:
            for i, rgb_np, keep in iter_with_warmup(args, start, end, fps):
                t1 = time.time()
                rgb, alpha = engine.process(rgb_np)
                infer += time.time() - t1
                seen += 1
                if not keep:
                    continue
                if args.frame_range and i != expected:
                    raise RuntimeError(f"Expected frame {expected}, decoded {i}. Convert the input to constant fps first.")
                expected += 1
                if gates is not None or props is not None:
                    prop = props.mask(processed)[: rgb.shape[0]] if props is not None else None
                    fine = alpha.astype(np.float32) / 255.0
                    if gates is not None:
                        fine = combine(fine, body_gate(gates[processed], rgb_np, prop, points), rgb_np, prop, args.hair_line, points, 19 if args.body_step == 1 else 121)
                    else:
                        fine = np.maximum(fine, prop)
                    # RVM's own colour estimate is best in hair; elsewhere pull colour from inside.
                    pulled = pull_edge_color(rgb_np, fine)
                    rows = np.arange(rgb.shape[0], dtype=np.float32)[:, None, None]
                    low = smoothstep(rows, args.hair_line - 30, args.hair_line)
                    rgb = to_u8((rgb * (1.0 - low) + pulled * low) / 255.0)
                    alpha = to_u8(fine)
                    rgb = np.where(alpha[..., None] > 0, rgb, 0).astype(np.uint8)
                if args.crop_bottom:
                    # Fade out over the last rows so the crop line can never show as a hard edge.
                    fade = min(48, args.crop_bottom)
                    ramp = np.linspace(1.0, 0.0, fade, dtype=np.float32)[:, None]
                    alpha = alpha.copy()
                    alpha[-fade:] = (alpha[-fade:] * ramp).astype(np.uint8)
                    rgb = np.pad(rgb, ((0, pad), (0, 0), (0, 0)))
                    alpha = np.pad(alpha, ((0, pad), (0, 0)))
                rgba = memoryview(np.ascontiguousarray(np.dstack([rgb, alpha])))
                for name, enc in encoders.items():
                    if name == "rgb":
                        enc.write(memoryview(np.ascontiguousarray(rgb)))
                    elif name == "mask":
                        enc.write(memoryview(np.ascontiguousarray(alpha)))
                    else:
                        enc.write(rgba)
                processed += 1
                pbar.update(1)
    except BaseException:
        failed = True
        raise
    finally:
        first_err: BaseException | None = None
        for name, enc in encoders.items():
            try:
                enc.close()
            except BaseException as exc:
                print(f"[matte] Error closing encoder '{name}': {exc}", file=sys.stderr, flush=True)
                if first_err is None:
                    first_err = exc
        if first_err is not None and not failed:
            raise first_err

    if args.frame_range and processed != end - start:
        raise RuntimeError(f"Wrote {processed} frames, expected {end - start}")
    # Only a complete file ever appears under the final name.
    for path in (webm_out, prores_out, dual_rgb_out, dual_mask_out):
        if path is not None:
            partial(path).replace(path)
    secs = time.time() - t0
    outputs = [str(p) for p in (webm_out, prores_out, dual_rgb_out, dual_mask_out) if p is not None]
    print(
        f"[matte] Done: {processed} frames -> {', '.join(outputs)} | {secs:.0f}s in total, "
        f"{secs / max(1, processed) * fps:.0f}s per second of video "
        f"({infer / max(1, seen):.2f}s matting per frame, warm-up included)",
        flush=True,
    )


def parse_range(text: str) -> tuple[int, int]:
    try:
        a, b = (int(v) for v in text.split(":"))
    except ValueError:
        raise argparse.ArgumentTypeError("expected startFrame:endFrame, for example 177:267") from None
    if a < 0 or b <= a:
        raise argparse.ArgumentTypeError("endFrame must be greater than startFrame, and both >= 0")
    return a, b


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project-root", type=Path, default=None, help="Folder holding work/ (default: current folder).")
    parser.add_argument("--input", type=Path, default=None, help="Input CFR video. Default: work/raw_cfr.mp4")
    parser.add_argument("--out", type=Path, default=None, help="Primary VP9 WebM alpha path.")
    parser.add_argument("--prores", action="store_true", help="Also emit ProRes 4444 .mov.")
    parser.add_argument("--prores-out", type=Path, default=None)
    parser.add_argument("--dual", action="store_true", help="Also emit dual H.264 RGB + grayscale alpha mask MP4s.")
    parser.add_argument("--dual-rgb-out", type=Path, default=None)
    parser.add_argument("--dual-mask-out", type=Path, default=None)
    parser.add_argument("--no-webm", action="store_true", help="Skip primary WebM output.")
    parser.add_argument("--engine", choices=("auto", "torch", "onnx"), default="auto")
    parser.add_argument("--backbone", choices=("resnet50", "mobilenetv3"), default="resnet50")
    parser.add_argument("--weights", type=Path, default=None, help="Override the .pth (torch) or .onnx path.")
    parser.add_argument(
        "--downsample-ratio", type=float, default=None,
        help="Size of RVM's coarse pass. Default: 0.4 on the CPU, 0.35 on CUDA (fits 4 GB).",
    )
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--threads", type=int, default=0, help="CPU threads (0 = all cores).")
    parser.add_argument("--fp32", action="store_true", help="Disable CUDA fp16 inference.")
    parser.add_argument(
        "--range", dest="frame_range", type=parse_range, default=None, metavar="START:END",
        help="Matte only frames [START, END); output frame 0 is START. Keep a range inside one shot.",
    )
    parser.add_argument("--start-sec", type=float, default=0.0, help="Start offset in seconds.")
    parser.add_argument("--max-frames", type=int, default=0, help="Limit frame count (0 = all).")
    parser.add_argument("--warmup-frames", type=int, default=None, help="Unsaved lead-in frames. Default: 12 with --range, else 0.")
    parser.add_argument("--warmup", choices=("mirror", "before"), default="mirror")
    parser.add_argument(
        "--crop-bottom", type=int, default=0, metavar="Y",
        help="Process only rows above Y and leave the rest transparent. Faster; use when graphics stay above Y.",
    )
    parser.add_argument(
        "--rgb", choices=("auto", "source", "clean"), default="auto",
        help="source: original pixels, for laying over the same footage. clean: background colour removed "
        "from the edges, for new backgrounds. auto: source with --range, else clean.",
    )
    parser.add_argument(
        "--body-points", type=Path, default=None, metavar="JSON",
        help='Remove furniture RVM keeps. {"body": [[x,y],..], "not_body": [[x,y],..]} on the first frame of '
        'the range, 6-12 points in all; optional "solid": [[x0,y0,x1,y1],..] boxes that are body in every frame, '
        '"clear": [[[x,y],..],..] polygons that never are, and "clear_dark" where only dark pixels are not. '
        " Uses SAM 2.1 small (Apache-2.0, 184 MB, needs torch, torchvision and transformers), "
        "about 5-9 s per frame on a CPU.",
    )
    parser.add_argument("--body-cache", type=Path, default=None, help="Keep SAM 2's result here (.npy) for re-runs.")
    parser.add_argument(
        "--body-step", type=int, default=8,
        help="Run SAM 2 on every Nth frame and blend between; bright moving skin is then taken from RVM. "
        "1 = every frame, slow. Default: 8.",
    )
    parser.add_argument("--hair-line", type=int, default=0, metavar="Y", help="Above row Y trust RVM alone (hair). Default: 0.")
    parser.add_argument(
        "--prop-mask", type=Path, action="append", default=[], metavar="PNG",
        help="Full-size grey mask of a fixed prop to keep, such as a microphone arm. Repeat for parts that "
        "can shift separately; each is tracked by itself.",
    )
    parser.add_argument("--prop-frame", type=int, default=0, help="Frame the prop masks were drawn on.")
    parser.add_argument("--noise-low", type=float, default=None, help="Alpha at or below this becomes 0. Default: 0.15 with --range, else 0.03")
    parser.add_argument("--noise-high", type=float, default=None, help="Alpha at or above this becomes 1. Default: 0.80 with --range, else 0.97")
    parser.add_argument("--orig-blend-start", type=float, default=0.92)
    parser.add_argument("--alpha-ema", type=float, default=0.0, help="Optional edge alpha EMA (0 = off).")
    parser.add_argument("--no-fill-interior", action="store_true")
    parser.add_argument("--stabilize-exposure", action="store_true")
    parser.add_argument("--crf", type=int, default=None, help="VP9 quality. Default: 16 with --range, else 24.")
    parser.add_argument("--bitrate", default=None, help="VP9 -b:v ceiling. Default: 0 (none) with --range, else 6M.")
    parser.add_argument("--cpu-used", type=int, default=None, help="VP9 speed 0-5. Default: 4 with --range, else 1.")
    parser.add_argument(
        "--qa-only", action="store_true",
        help="Save composited QA PNGs (#F4F2ED light, #12161F dark, alpha) instead of encoding video.",
    )
    parser.add_argument("--qa-times", default="auto", help="Comma-separated seconds. Default: spread over the video or range.")
    parser.add_argument("--qa-dir", type=Path, default=None)
    parser.add_argument("--qa-warmup-frames", type=int, default=15)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.root = resolve_project_root(args.project_root)
    work = root / "work"
    args.input = args.input or work / "raw_cfr.mp4"
    args.out = args.out or work / "speaker_alpha.webm"
    args.prores_out = args.prores_out or work / "speaker_alpha.mov"
    args.dual_rgb_out = args.dual_rgb_out or work / "speaker_rgb.mp4"
    args.dual_mask_out = args.dual_mask_out or work / "speaker_mask.mp4"
    args.qa_dir = args.qa_dir or work / "matting_qa"
    if not args.input.exists():
        print(f"[matte] Error: input video not found: {args.input}", file=sys.stderr)
        return 1

    ranged = args.frame_range is not None
    if (args.body_points or args.prop_mask) and not ranged:
        print("[matte] Error: --body-points and --prop-mask need --range", file=sys.stderr)
        return 1
    if args.rgb == "auto":
        args.rgb = "source" if ranged else "clean"
    for name, with_range, without in (
        ("warmup_frames", 12, 0),
        ("crf", 16, 24),
        ("bitrate", "0", "6M"),
        ("cpu_used", 4, 1),
        # A graphic showing faintly through dark hair looks wrong, so harden the alpha more.
        ("noise_low", 0.15, 0.03),
        ("noise_high", 0.80, 0.97),
    ):
        if getattr(args, name) is None:
            setattr(args, name, with_range if ranged else without)

    # Filling holes right up to the hairline leaves a blocky step in soft hair, which a bright
    # word behind it reveals. Over the same footage, fill only well inside the body.
    args.interior_margin = 65 if args.rgb == "source" else 9

    engine_name = args.engine
    weights_kind = args.weights.suffix.lower() if args.weights else ""
    cuda = False
    if engine_name != "onnx" and weights_kind != ".onnx" and args.device != "cpu":
        try:
            import_torch()
            cuda = torch.cuda.is_available()
        except ImportError:
            pass
    if args.device == "cuda" and not cuda:
        print("[matte] Error: CUDA requested but not available.", file=sys.stderr)
        return 1
    if engine_name == "auto":
        engine_name = "torch" if cuda or weights_kind in (".pth", ".pt") else "onnx"
    if engine_name == "torch":
        import_torch()
        args.downsample_ratio = args.downsample_ratio or 0.35
        if args.threads > 0:
            torch.set_num_threads(args.threads)
        engine = TorchEngine(args, root, torch.device("cuda" if cuda else "cpu"))
    else:
        args.downsample_ratio = args.downsample_ratio or 0.4
        engine = OnnxEngine(args, root)

    if args.qa_only:
        run_qa_only(args, engine)
    else:
        run_full_matting(args, engine)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
