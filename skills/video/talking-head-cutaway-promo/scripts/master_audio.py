#!/usr/bin/env python3
"""FFmpeg-only audio mastering CLI for vertical talking-head promos.

Subcommands:
  bgm       : Vocal-pocket EQ, fades, two-pass loudnorm (auto-retries TP=-2.0
              if lossy MP3 decode exceeds -1.0 dBTP), 48 kHz stereo 256 kbps MP3.
  sfx       : Trim window, short fades, peak-normalize to target dBFS,
              48 kHz stereo 16-bit PCM WAV.
  audition  : Build a 20s intro + 0.4s silence + 20s mid preview MP3.
  limit-mp4 : Lossless-video (-c:v copy) platform-safe true-peak limiter pass
              plus +faststart and post-encode loudness verification. Does not
              change loudness; use master-mp4 to reach a loudness target.
  voice     : Turn a raw recording (or the source video) into a 48 kHz stereo
              voice track: high-pass, gentle compression, loudness target and
              headroom for effects. Same duration, no time shift.
  master-mp4: Bring a rendered MP4 to -14 LUFS / -1.0 dBTP. Video is copied,
              the encoded AAC is measured and corrected until it passes.
  measure   : Print integrated loudness, true peak and LRA of any file.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
import tempfile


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
        encoding="utf-8",
        errors="replace",
    )
    return json.loads(out)


def _measure_loudnorm(path: pathlib.Path, af_prefix: str = "", target_i: float = -14.0, target_tp: float = -1.0, lra: float = 11.0) -> dict:
    af = f"loudnorm=I={target_i}:TP={target_tp}:LRA={lra}:print_format=json"
    if af_prefix:
        af = f"{af_prefix},{af}"
    proc = subprocess.run(
        ["ffmpeg", "-y", "-i", str(path), "-af", af, "-f", "null", "-"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    match = re.search(r'\{[^{}]*"input_i"[^{}]*\}', proc.stderr, re.S)
    if not match:
        raise RuntimeError(f"Could not parse loudnorm JSON from FFmpeg:\n{proc.stderr[-1000:]}")
    return json.loads(match.group(0))


def _measure_ebur128(path: pathlib.Path, af_prefix: str = "") -> dict:
    """Integrated loudness, true peak and LRA of the first audio stream, as floats."""
    af = f"{af_prefix}," if af_prefix else ""
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
         "-af", f"{af}ebur128=peak=true:framelog=quiet", "-f", "null", "-"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    summary = proc.stderr[proc.stderr.rfind("Summary:"):]
    found = {
        "lufs": re.search(r"I:\s*(-?[\d.]+|-inf|nan) LUFS", summary),
        "lra": re.search(r"LRA:\s*(-?[\d.]+|nan) LU", summary),
        "true_peak_dbtp": re.search(r"Peak:\s*(-?[\d.]+|-?inf) dBFS", summary),
    }
    if proc.returncode or not all(found.values()):
        raise RuntimeError(f"Could not measure loudness of {path}:\n{proc.stderr[-1000:]}")
    stats = {k: float(m.group(1)) for k, m in found.items()}
    if not stats["lufs"] > -69.0:
        raise RuntimeError(f"{path} is silent or too quiet to master ({stats['lufs']} LUFS)")
    return stats


def _tp_limiter(ceiling_db: float, attack_ms: float = 2.0, release_ms: float = 80.0) -> str:
    """True-peak limiter: runs at 192 kHz and compensates its own look-ahead delay."""
    return (
        f"aresample=192000,alimiter=limit={10 ** (ceiling_db / 20):.5f}:attack={attack_ms}:"
        f"release={release_ms}:level=false:latency=1,aresample=48000"
    )


def _video_md5(path: pathlib.Path) -> str:
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "md5", "-"],
        encoding="utf-8",
    ).strip()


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
    # Upmix first: FFmpeg's mono-to-stereo conversion lowers the level by 3 dB, so
    # measuring before it left mono sources 3 dB under --peak-db.
    fmt = "aresample=48000,aformat=channel_layouts=stereo"

    vd1 = subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-af", f"{fmt},{trim_af},volumedetect", "-f", "null", "-"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vd1.stderr)
    if not m_max:
        raise RuntimeError(f"volumedetect failed:\n{vd1.stderr[-500:]}")
    gain_db = round(args.peak_db - float(m_max.group(1)), 2)

    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src),
            "-af", f"{fmt},{trim_af},volume={gain_db}dB",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(out),
        ],
        check=True,
    )

    vd2 = subprocess.run(
        ["ffmpeg", "-y", "-i", str(out), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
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
            "-af", f"alimiter=limit={args.limit}:attack=3:release=50:level=false:latency=1",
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


def cmd_voice(args: argparse.Namespace) -> int:
    src = pathlib.Path(args.input)
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    before = _measure_ebur128(src)
    # Bring speech to a known level first, so the compressor settings mean the same
    # thing for a quiet and a loud recording.
    pre = (
        f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"highpass=f={args.highpass},volume={-18.0 - before['lufs']:.3f}dB,"
        f"acompressor=threshold={args.threshold}dB:ratio={args.ratio}:attack=10:release=150:knee=6"
    )
    gain = args.target_lufs - _measure_ebur128(src, pre)["lufs"]
    for _ in range(5):
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:a:0", "-af",
             f"{pre},volume={gain:.3f}dB,{_tp_limiter(args.peak_db)}",
             "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le", str(out)],
            check=True,
        )
        after = _measure_ebur128(out)
        error = args.target_lufs - after["lufs"]
        if abs(error) <= 0.1:
            break
        gain += error
    ok = abs(error) <= 0.3 and after["true_peak_dbtp"] <= args.peak_db + 0.3
    print(json.dumps({
        "output": str(out), "before": before, "after": after,
        "duration_s": round(float(_probe_json(out)["format"]["duration"]), 4), "passed": ok,
    }, indent=2))
    return 0 if ok else 1


def cmd_master_mp4(args: argparse.Namespace) -> int:
    src = pathlib.Path(args.input)
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    before = _measure_ebur128(src)
    gain = args.target_lufs - before["lufs"]
    ceiling = args.true_peak - 0.3  # AAC encoding adds a little overshoot
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp_dir:
        aac = pathlib.Path(tmp_dir) / "audio.m4a"
        for attempt in range(1, 9):
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:a:0", "-af",
                 f"aresample=48000,volume={gain:.3f}dB,{_tp_limiter(ceiling)}",
                 "-c:a", "aac", "-b:a", f"{args.bitrate_kbps}k", "-ar", "48000", "-ac", "2", str(aac)],
                check=True,
            )
            after = _measure_ebur128(aac)
            error = args.target_lufs - after["lufs"]
            over = after["true_peak_dbtp"] - args.true_peak
            if abs(error) <= 0.1 and over <= 0:
                break
            gain += error
            if over > 0:
                ceiling -= over + 0.05
        tmp_mp4 = pathlib.Path(tmp_dir) / "final.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-i", str(aac),
             "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(tmp_mp4)],
            check=True,
        )
        final = _measure_ebur128(tmp_mp4)
        same_video = _video_md5(src) == _video_md5(tmp_mp4)
        ok = (abs(final["lufs"] - args.target_lufs) <= args.tolerance
              and final["true_peak_dbtp"] <= args.true_peak and same_video)
        tmp_mp4.replace(out)
    print(json.dumps({
        "output": str(out), "before": before, "after": final,
        "gain_applied_db": round(gain, 2), "limiter_ceiling_db": round(ceiling, 2),
        "largest_peak_reduction_db": round(max(0.0, before["true_peak_dbtp"] + gain - ceiling), 2),
        "attempts": attempt, "video_stream_unchanged": same_video, "passed": ok,
    }, indent=2))
    return 0 if ok else 1


def cmd_measure(args: argparse.Namespace) -> int:
    print(json.dumps({"input": args.input, **_measure_ebur128(pathlib.Path(args.input))}, indent=2))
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

    p_voice = sub.add_parser("voice", help="Voice track with headroom for effects; no time shift.")
    p_voice.add_argument("--input", required=True, help="Audio file, or the source video.")
    p_voice.add_argument("--output", required=True, help="WAV path.")
    p_voice.add_argument("--target-lufs", type=float, default=-16.0)
    p_voice.add_argument("--peak-db", type=float, default=-4.0, help="True-peak ceiling (dBTP).")
    p_voice.add_argument("--highpass", type=float, default=30.0)
    p_voice.add_argument("--threshold", type=float, default=-18.0, help="Compressor threshold, with speech at -18 LUFS.")
    p_voice.add_argument("--ratio", type=float, default=2.0)
    p_voice.set_defaults(func=cmd_voice)

    p_mm = sub.add_parser("master-mp4", help="Bring a rendered MP4 to the loudness target; video copied.")
    p_mm.add_argument("--input", required=True)
    p_mm.add_argument("--output", required=True)
    p_mm.add_argument("--target-lufs", type=float, default=-14.0)
    p_mm.add_argument("--true-peak", type=float, default=-1.0)
    p_mm.add_argument("--tolerance", type=float, default=0.5)
    p_mm.add_argument("--bitrate-kbps", type=int, default=256)
    p_mm.set_defaults(func=cmd_master_mp4)

    p_me = sub.add_parser("measure", help="Print integrated loudness, true peak and LRA.")
    p_me.add_argument("--input", required=True)
    p_me.set_defaults(func=cmd_measure)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
