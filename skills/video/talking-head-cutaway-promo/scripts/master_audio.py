#!/usr/bin/env python3
"""FFmpeg-only audio mastering CLI for vertical talking-head promos.

Subcommands:
  bgm       : Vocal-pocket EQ, fades, two-pass loudnorm (auto-retries TP=-2.0
              if lossy MP3 decode exceeds -1.0 dBTP), 48 kHz stereo 256 kbps MP3.
  sfx       : Trim window, short fades, peak-normalize to target dBFS,
              48 kHz stereo 16-bit PCM WAV.
  audition  : Build a 20s intro + 0.4s silence + 20s mid preview MP3.
  limit-mp4 : Lossless-video (-c:v copy) platform-safe true-peak limiter pass
              plus +faststart and post-encode loudness verification.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys


def _probe_json(path: pathlib.Path) -> dict:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        text=True,
    )
    return json.loads(out)


def _measure_loudnorm(path: pathlib.Path, af_prefix: str = "", target_i: float = -14.0, target_tp: float = -1.0, lra: float = 11.0) -> dict:
    af = f"loudnorm=I={target_i}:TP={target_tp}:LRA={lra}:print_format=json"
    if af_prefix:
        af = f"{af_prefix},{af}"
    proc = subprocess.run(
        ["ffmpeg", "-y", "-i", str(path), "-af", af, "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    match = re.search(r'\{[^{}]*"input_i"[^{}]*\}', proc.stderr, re.S)
    if not match:
        raise RuntimeError(f"Could not parse loudnorm JSON from FFmpeg:\n{proc.stderr[-1000:]}")
    return json.loads(match.group(0))


def cmd_bgm(args: argparse.Namespace) -> int:
    src = pathlib.Path(args.input)
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    probe_in = _probe_json(src)
    dur = float(probe_in["format"]["duration"])
    fade_out_start = round(max(0.0, dur - args.fade_out), 3)
    base_af = (
        f"equalizer=f={args.eq_freq}:t=q:w={args.eq_q}:g={args.eq_gain},"
        f"afade=t=in:st=0:d={args.fade_in},"
        f"afade=t=out:st={fade_out_start}:d={args.fade_out}"
    )

    ln1 = _measure_loudnorm(src, af_prefix=base_af, target_i=args.target_lufs, target_tp=-1.5, lra=args.lra)

    def render_with_tp(tp_target: float) -> dict:
        ln_filter = (
            f"{base_af},"
            f"loudnorm=I={args.target_lufs}:TP={tp_target}:LRA={args.lra}:"
            f"measured_I={ln1['input_i']}:measured_TP={ln1['input_tp']}:"
            f"measured_LRA={ln1['input_lra']}:measured_thresh={ln1['input_thresh']}:"
            f"offset={ln1['target_offset']}:linear=true:print_format=summary"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(src),
                "-af", ln_filter,
                "-ar", "48000", "-ac", "2",
                "-c:a", "libmp3lame", "-b:a", f"{args.bitrate_kbps}k",
                str(out),
            ],
            check=True,
        )
        return _measure_loudnorm(out, target_i=args.target_lufs, target_tp=-1.0, lra=args.lra)

    tp_used = -1.5
    stats = render_with_tp(tp_used)
    if float(stats["input_tp"]) > -1.0:
        tp_used = -2.0
        stats = render_with_tp(tp_used)

    report = {
        "output": str(out),
        "duration_s": round(float(_probe_json(out)["format"]["duration"]), 3),
        "tp_target_used": tp_used,
        "measured_lufs": stats["input_i"],
        "measured_true_peak_dbtp": stats["input_tp"],
        "measured_lra": stats["input_lra"],
    }
    print(json.dumps(report, indent=2))
    return 0


def cmd_sfx(args: argparse.Namespace) -> int:
    src = pathlib.Path(args.input)
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    trim_parts = []
    if args.end is not None:
        trim_parts.append(f"atrim=start={args.start}:end={args.end}")
        dur = max(0.001, args.end - args.start)
    else:
        trim_parts.append(f"atrim=start={args.start}")
        dur = max(0.001, float(_probe_json(src)["format"]["duration"]) - args.start)
    trim_parts.append("asetpts=PTS-STARTPTS")
    trim_parts.append(f"afade=t=in:st=0:d={args.fade_in}")
    fo_start = round(max(0.0, dur - args.fade_out), 4)
    trim_parts.append(f"afade=t=out:st={fo_start}:d={args.fade_out}")
    trim_af = ",".join(trim_parts)

    vd1 = subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-af", f"aresample=48000,{trim_af},volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vd1.stderr)
    if not m_max:
        raise RuntimeError(f"volumedetect failed:\n{vd1.stderr[-500:]}")
    gain_db = round(args.peak_db - float(m_max.group(1)), 2)

    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src),
            "-af", f"aresample=48000,{trim_af},volume={gain_db}dB",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(out),
        ],
        check=True,
    )

    vd2 = subprocess.run(
        ["ffmpeg", "-y", "-i", str(out), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    peak = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vd2.stderr)
    mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vd2.stderr)
    print(
        json.dumps(
            {
                "output": str(out),
                "duration_s": round(float(_probe_json(out)["format"]["duration"]), 4),
                "gain_applied_db": gain_db,
                "peak_dbfs": float(peak.group(1)) if peak else None,
                "mean_dbfs": float(mean.group(1)) if mean else None,
            },
            indent=2,
        )
    )
    return 0


def cmd_audition(args: argparse.Namespace) -> int:
    src = pathlib.Path(args.input)
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    mid_end = args.mid_start + args.clip_sec
    fc = (
        f"[0:a]atrim=0:{args.clip_sec},afade=t=out:st={args.clip_sec - 0.8:.2f}:d=0.8,asetpts=PTS-STARTPTS[a];"
        f"aevalsrc=0:d=0.4:s=48000:c=stereo[g];"
        f"[0:a]atrim={args.mid_start}:{mid_end},afade=t=in:st=0:d=0.4,afade=t=out:st={args.clip_sec - 0.8:.2f}:d=0.8,asetpts=PTS-STARTPTS[b];"
        f"[a][g][b]concat=n=3:v=0:a=1[o]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src),
            "-filter_complex", fc, "-map", "[o]",
            "-ar", "48000", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "192k",
            str(out),
        ],
        check=True,
    )
    print(json.dumps({"output": str(out), "bytes": out.stat().st_size}, indent=2))
    return 0


def cmd_limit_mp4(args: argparse.Namespace) -> int:
    src = pathlib.Path(args.input)
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.mp4")

    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src),
            "-c:v", "copy",
            "-af", f"alimiter=limit={args.limit}:attack=3:release=50:level=false",
            "-c:a", "aac", "-b:a", f"{args.bitrate_kbps}k", "-ar", "48000",
            "-movflags", "+faststart",
            str(tmp),
        ],
        check=True,
    )
    tmp.replace(out)

    stats = _measure_loudnorm(out, target_i=-14.0, target_tp=-1.0, lra=11.0)
    print(
        json.dumps(
            {
                "output": str(out),
                "bytes": out.stat().st_size,
                "measured_lufs": stats["input_i"],
                "measured_true_peak_dbtp": stats["input_tp"],
                "measured_lra": stats["input_lra"],
            },
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FFmpeg-only audio mastering CLI for promos.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bgm = sub.add_parser("bgm", help="Master background music with EQ + two-pass loudnorm.")
    p_bgm.add_argument("--input", required=True)
    p_bgm.add_argument("--output", required=True)
    p_bgm.add_argument("--eq-freq", type=int, default=2200)
    p_bgm.add_argument("--eq-q", type=float, default=1.0)
    p_bgm.add_argument("--eq-gain", type=float, default=-3.0)
    p_bgm.add_argument("--fade-in", type=float, default=0.08)
    p_bgm.add_argument("--fade-out", type=float, default=2.0)
    p_bgm.add_argument("--target-lufs", type=float, default=-13.0)
    p_bgm.add_argument("--lra", type=float, default=11.0)
    p_bgm.add_argument("--bitrate-kbps", type=int, default=256)
    p_bgm.set_defaults(func=cmd_bgm)

    p_sfx = sub.add_parser("sfx", help="Trim and peak-normalize an organic foley SFX clip.")
    p_sfx.add_argument("--input", required=True)
    p_sfx.add_argument("--output", required=True)
    p_sfx.add_argument("--start", type=float, default=0.0)
    p_sfx.add_argument("--end", type=float, default=None)
    p_sfx.add_argument("--fade-in", type=float, default=0.005)
    p_sfx.add_argument("--fade-out", type=float, default=0.03)
    p_sfx.add_argument("--peak-db", type=float, default=-1.5)
    p_sfx.set_defaults(func=cmd_sfx)

    p_aud = sub.add_parser("audition", help="Create intro + mid preview MP3 for quick review.")
    p_aud.add_argument("--input", required=True)
    p_aud.add_argument("--output", required=True)
    p_aud.add_argument("--mid-start", type=float, default=36.0)
    p_aud.add_argument("--clip-sec", type=float, default=20.0)
    p_aud.set_defaults(func=cmd_audition)

    p_lim = sub.add_parser("limit-mp4", help="Run lossless-video alimiter + faststart pass.")
    p_lim.add_argument("--input", required=True)
    p_lim.add_argument("--output", required=True)
    p_lim.add_argument("--limit", type=float, default=0.87)
    p_lim.add_argument("--bitrate-kbps", type=int, default=256)
    p_lim.set_defaults(func=cmd_limit_mp4)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
