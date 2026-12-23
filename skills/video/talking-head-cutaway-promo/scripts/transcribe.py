#!/usr/bin/env python3
"""Transcribe speech with Whisper (word timestamps) and build tightened cuts.

Outputs:
  - work/transcript.json : full text, segments, and flat word-level timestamps
  - work/cuts.json       : (--build-cuts) trimmed silence cut list + retimed words
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import sys
import wave
from pathlib import Path
from typing import Any

DEFAULT_PROMPT = ""  # Pass brand/domain terms via --initial-prompt
DEFAULT_AUDIO = Path("work/voice_clean.wav")
DEFAULT_SILENCES = Path("work/silences.json")
DEFAULT_TRANSCRIPT = Path("work/transcript.json")
DEFAULT_CUTS = Path("work/cuts.json")


def get_audio_duration(audio_path: Path) -> float:
    """Read WAV duration via stdlib wave, falling back to PyAV if needed."""
    try:
        with wave.open(str(audio_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return frames / float(rate)
    except Exception:
        pass

    import av

    with av.open(str(audio_path)) as container:
        if container.duration is not None:
            return float(container.duration / 1_000_000.0)
        stream = container.streams.audio[0]
        if stream.duration is not None and stream.time_base is not None:
            return float(stream.duration * stream.time_base)
    raise RuntimeError(f"Could not determine duration of {audio_path}")


def get_free_vram_gb() -> float:
    """Return free CUDA VRAM in GiB, or 0.0 if CUDA is unavailable."""
    try:
        import torch

        if not torch.cuda.is_available():
            return 0.0
        free_bytes, _ = torch.cuda.mem_get_info()
        return free_bytes / (1024 ** 3)
    except Exception:
        return 0.0


def is_oom_error(exc: BaseException) -> bool:
    import torch

    if isinstance(exc, torch.cuda.OutOfMemoryError):
        return True
    msg = str(exc).lower()
    return "out of memory" in msg or "cuda error: memory" in msg


def select_model_and_device(
    requested_model: str,
    requested_device: str,
    force_cuda: bool,
) -> tuple[str, str, bool]:
    """Pick (model_name, device, fp16) suited for the available GPU VRAM."""
    import torch

    cuda_ok = torch.cuda.is_available() and requested_device != "cpu"
    free_gb = get_free_vram_gb() if cuda_ok else 0.0

    model_name = requested_model
    if model_name == "auto":
        if cuda_ok and free_gb >= 2.1:
            model_name = "medium"
        elif cuda_ok and free_gb >= 1.1:
            model_name = "small"
        else:
            model_name = "medium"

    if requested_device == "cpu" or not cuda_ok:
        return model_name, "cpu", False

    # Approximate minimum free VRAM for Whisper fp16 inference with word timestamps.
    min_vram = {
        "tiny": 0.6,
        "base": 0.7,
        "small": 1.1,
        "medium": 2.1,
        "large": 4.8,
        "large-v2": 4.8,
        "large-v3": 4.8,
        "turbo": 2.6,
        "large-v3-turbo": 2.6,
    }.get(model_name, 2.5)

    if force_cuda or requested_device == "cuda" or free_gb >= min_vram:
        return model_name, "cuda", True

    print(
        f"[transcribe] Free VRAM {free_gb:.2f} GiB < {min_vram:.1f} GiB needed for "
        f"'{model_name}' fp16; using CPU fp32 (no native int8 in openai-whisper). "
        f"Pass --force-cuda to attempt CUDA anyway.",
        flush=True,
    )
    return model_name, "cpu", False


def _clean_word_entry(raw_word: dict[str, Any], max_duration: float) -> dict[str, Any] | None:
    text = str(raw_word.get("word", "")).strip()
    if not text:
        return None
    start = max(0.0, min(max_duration, float(raw_word.get("start", 0.0))))
    end = max(start, min(max_duration, float(raw_word.get("end", start))))
    prob = float(raw_word.get("probability", 1.0))
    return {
        "word": text,
        "start": round(start, 3),
        "end": round(end, 3),
        "probability": round(prob, 4),
    }


def run_whisper_transcription(
    audio_path: Path,
    output_path: Path,
    requested_model: str,
    requested_device: str,
    language: str,
    initial_prompt: str,
    force_cuda: bool,
) -> dict[str, Any]:
    import torch
    import whisper

    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    duration = get_audio_duration(audio_path)
    model_name, device, use_fp16 = select_model_and_device(
        requested_model, requested_device, force_cuda
    )
    cache_dir = Path.home() / ".cache" / "whisper"
    download_root = str(cache_dir) if cache_dir.exists() else None

    print(
        f"[transcribe] Audio: {audio_path} ({duration:.2f}s) | "
        f"Free VRAM: {get_free_vram_gb():.2f} GiB | "
        f"Plan: model={model_name}, device={device}, fp16={use_fp16}",
        flush=True,
    )

    def _load_and_transcribe(dev: str, fp16_flag: bool) -> dict[str, Any]:
        model = whisper.load_model(
            model_name,
            device=dev,
            download_root=download_root,
        )
        try:
            return model.transcribe(
                str(audio_path),
                language=language,
                initial_prompt=initial_prompt,
                word_timestamps=True,
                fp16=fp16_flag,
                condition_on_previous_text=True,
                temperature=(0.0, 0.2, 0.4),
                no_speech_threshold=0.6,
                compression_ratio_threshold=2.4,
                verbose=False,
            )
        finally:
            del model
            gc.collect()
            if dev == "cuda" and torch.cuda.is_available():
                torch.cuda.empty_cache()

    try:
        result = _load_and_transcribe(device, use_fp16)
    except BaseException as exc:
        if device == "cuda" and is_oom_error(exc):
            print(
                f"[transcribe] CUDA OOM with model='{model_name}' ({exc}). "
                "Clearing cache and falling back to CPU fp32...",
                flush=True,
            )
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            device = "cpu"
            use_fp16 = False
            result = _load_and_transcribe(device, use_fp16)
        else:
            raise

    segments_out: list[dict[str, Any]] = []
    flat_words: list[dict[str, Any]] = []

    for idx, seg in enumerate(result.get("segments", [])):
        seg_start = max(0.0, min(duration, float(seg.get("start", 0.0))))
        seg_end = max(seg_start, min(duration, float(seg.get("end", seg_start))))
        seg_words: list[dict[str, Any]] = []
        for rw in seg.get("words", []) or []:
            cleaned = _clean_word_entry(rw, duration)
            if cleaned is None:
                continue
            if flat_words and cleaned["start"] < flat_words[-1]["start"]:
                cleaned["start"] = flat_words[-1]["start"]
                if cleaned["end"] < cleaned["start"]:
                    cleaned["end"] = cleaned["start"]
            seg_words.append(cleaned)
            flat_words.append(cleaned)

        segments_out.append(
            {
                "id": idx,
                "start": round(seg_start, 3),
                "end": round(seg_end, 3),
                "text": str(seg.get("text", "")).strip(),
                "words": seg_words,
            }
        )

    payload: dict[str, Any] = {
        "model": model_name,
        "device": device,
        "fp16": use_fp16,
        "language": result.get("language", language),
        "audioPath": str(audio_path),
        "duration": round(duration, 4),
        "initialPrompt": initial_prompt,
        "text": str(result.get("text", "")).strip(),
        "segments": segments_out,
        "words": flat_words,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[transcribe] Saved {output_path} | segments={len(segments_out)} "
        f"| words={len(flat_words)}",
        flush=True,
    )
    return payload


def _load_silences(silences_path: Path, total_duration: float) -> list[tuple[float, float]]:
    if not silences_path.exists():
        return []
    raw = json.loads(silences_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        items = (
            raw.get("silences")
            or raw.get("intervals")
            or raw.get("segments")
            or []
        )
    elif isinstance(raw, list):
        items = raw
    else:
        return []

    parsed: list[tuple[float, float]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        s = item.get("start", item.get("startSec"))
        e = item.get("end", item.get("endSec"))
        if s is None or e is None:
            continue
        sf = max(0.0, min(total_duration, float(s)))
        ef = max(sf, min(total_duration, float(e)))
        if ef > sf:
            parsed.append((sf, ef))

    return _merge_intervals(parsed)


def _merge_intervals(intervals: list[tuple[float, float]], tol: float = 1e-6) -> list[tuple[float, float]]:
    if not intervals:
        return []
    sorted_iv = sorted(intervals, key=lambda x: (x[0], x[1]))
    merged: list[tuple[float, float]] = [sorted_iv[0]]
    for s, e in sorted_iv[1:]:
        ps, pe = merged[-1]
        if s <= pe + tol:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def _subtract_intervals(
    base: list[tuple[float, float]],
    mask: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Return intervals in base that do not overlap any interval in mask."""
    if not base:
        return []
    if not mask:
        return list(base)
    merged_mask = _merge_intervals(mask)
    result: list[tuple[float, float]] = []
    for bs, be in base:
        cur = bs
        for ms, me in merged_mask:
            if me <= cur:
                continue
            if ms >= be:
                break
            if ms > cur:
                result.append((cur, ms))
            cur = max(cur, me)
            if cur >= be:
                break
        if cur < be:
            result.append((cur, be))
    return result


def _snap_cut_interval(cut_s: float, cut_e: float, fps: float) -> tuple[float, float]:
    """Snap a cut window strictly inward to frame boundaries (never clips speech)."""
    if fps <= 0:
        return cut_s, cut_e
    snapped_s = math.ceil(cut_s * fps) / fps
    snapped_e = math.floor(cut_e * fps) / fps
    return snapped_s, snapped_e


def build_cuts(
    transcript: dict[str, Any],
    silences_path: Path | None,
    cuts_output_path: Path,
    audio_path: Path | None = None,
    head_pad: float = 0.08,
    tail_pad: float = 0.25,
    min_pause: float = 0.45,
    target_pause: float = 0.14,
    word_guard: float = 0.06,
    min_cut_duration: float = 0.05,
    fps: float = 30.0,
) -> dict[str, Any]:
    words: list[dict[str, Any]] = list(transcript.get("words") or [])
    if not words:
        raise ValueError("Transcript contains no word timestamps; cannot build cuts.")

    total_duration = float(transcript.get("duration") or 0.0)
    if audio_path is not None and audio_path.exists():
        total_duration = get_audio_duration(audio_path)
    if total_duration <= 0.0:
        total_duration = max(float(w["end"]) for w in words) + tail_pad

    silences = (
        _load_silences(silences_path, total_duration)
        if silences_path is not None and silences_path.exists()
        else []
    )
    silence_source = str(silences_path) if silences else "word_gaps_fallback"
    if silences_path is not None and not silences_path.exists():
        print(
            f"[cuts] Note: {silences_path} not found; deriving pauses from Whisper word gaps.",
            flush=True,
        )

    # Protect every Whisper word with guard margins so soft consonants are never clipped.
    protected = _merge_intervals(
        [
            (
                max(0.0, float(w["start"]) - word_guard),
                min(total_duration, float(w["end"]) + word_guard),
            )
            for w in words
        ]
    )

    first_word_start = float(words[0]["start"])
    last_word_end = float(words[-1]["end"])
    head_keep_start = max(0.0, first_word_start - max(head_pad, word_guard))
    tail_keep_end = min(total_duration, last_word_end + max(tail_pad, word_guard))

    half_target = max(word_guard, target_pause * 0.5)
    raw_cuts: list[tuple[float, float]] = []

    # Candidate silence regions:
    # Use silences.json when provided so non-word sounds (laughs/clicks/breaths) aren't blindly cut.
    if silences:
        # Handle leading silence trim up to head_keep_start.
        if head_keep_start > 0.0:
            for ss, se in silences:
                if ss <= 0.05 and se > 0.0:
                    cs, ce = _snap_cut_interval(0.0, min(se, head_keep_start), fps)
                    if ce - cs >= min_cut_duration:
                        raw_cuts.append((cs, ce))
                    break

        # Handle trailing silence trim after tail_keep_end.
        if tail_keep_end < total_duration:
            for ss, se in reversed(silences):
                if se >= total_duration - 0.05 and ss < total_duration:
                    cs, ce = _snap_cut_interval(max(ss, tail_keep_end), total_duration, fps)
                    if ce - cs >= min_cut_duration:
                        raw_cuts.append((cs, ce))
                    break

        # Interior silence tightening between spoken words.
        safe_silences = _subtract_intervals(silences, protected)
        for ss, se in safe_silences:
            if se <= head_keep_start or ss >= tail_keep_end:
                continue
            # Find nearest word immediately before and after this gap to measure the true pause.
            prev_end = max(
                (float(w["end"]) for w in words if float(w["end"]) <= ss + word_guard + 1e-3),
                default=None,
            )
            next_start = min(
                (float(w["start"]) for w in words if float(w["start"]) >= se - word_guard - 1e-3),
                default=None,
            )
            if prev_end is None or next_start is None:
                continue
            true_gap = next_start - prev_end
            if true_gap <= min_pause:
                continue

            cut_s = max(ss, prev_end + half_target)
            cut_e = min(se, next_start - half_target)
            cs, ce = _snap_cut_interval(cut_s, cut_e, fps)
            if ce - cs >= min_cut_duration:
                raw_cuts.append((cs, ce))
    else:
        # Fallback: derive leading/trailing and interior pauses directly from word boundaries.
        if head_keep_start >= min_cut_duration:
            cs, ce = _snap_cut_interval(0.0, head_keep_start, fps)
            if ce - cs >= min_cut_duration:
                raw_cuts.append((cs, ce))
        if total_duration - tail_keep_end >= min_cut_duration:
            cs, ce = _snap_cut_interval(tail_keep_end, total_duration, fps)
            if ce - cs >= min_cut_duration:
                raw_cuts.append((cs, ce))
        for prev_w, next_w in zip(words, words[1:]):
            prev_end = float(prev_w["end"])
            next_start = float(next_w["start"])
            if next_start - prev_end > min_pause:
                cut_s = prev_end + half_target
                cut_e = next_start - half_target
                cs, ce = _snap_cut_interval(cut_s, cut_e, fps)
                if ce - cs >= min_cut_duration:
                    raw_cuts.append((cs, ce))

    # Final safety guarantee: subtract protected word intervals from cuts.
    safe_cuts = _subtract_intervals(_merge_intervals(raw_cuts), protected)
    safe_cuts = [(cs, ce) for cs, ce in safe_cuts if ce - cs >= min_cut_duration]

    kept_ranges = _subtract_intervals([(0.0, total_duration)], safe_cuts)
    if not kept_ranges:
        kept_ranges = [(0.0, total_duration)]

    segments: list[dict[str, Any]] = []
    out_cursor = 0.0
    for idx, (rs, re) in enumerate(kept_ranges):
        seg_dur = re - rs
        if seg_dur <= 1e-4:
            continue
        seg = {
            "id": len(segments),
            "rawStart": round(rs, 4),
            "rawEnd": round(re, 4),
            "outStart": round(out_cursor, 4),
            "outEnd": round(out_cursor + seg_dur, 4),
            "duration": round(seg_dur, 4),
        }
        segments.append(seg)
        out_cursor += seg_dur

    total_out_duration = out_cursor

    def _map_word_to_segment(ws: float, we: float) -> dict[str, Any]:
        mid = 0.5 * (ws + we)
        for seg in segments:
            if seg["rawStart"] - 1e-4 <= mid <= seg["rawEnd"] + 1e-4:
                return seg
        # Fallback: pick segment with largest overlap or nearest center.
        best_seg = min(
            segments,
            key=lambda seg: min(abs(mid - seg["rawStart"]), abs(mid - seg["rawEnd"])),
        )
        return best_seg

    words_retimed: list[dict[str, Any]] = []
    for w in words:
        ws = float(w["start"])
        we = float(w["end"])
        seg = _map_word_to_segment(ws, we)
        out_s = seg["outStart"] + max(0.0, min(seg["duration"], ws - seg["rawStart"]))
        out_e = seg["outStart"] + max(0.0, min(seg["duration"], we - seg["rawStart"]))
        if out_e < out_s:
            out_e = out_s
        if words_retimed and out_s < words_retimed[-1]["start"]:
            out_s = words_retimed[-1]["start"]
            out_e = max(out_s, out_e)
        words_retimed.append(
            {
                "word": str(w["word"]).strip(),
                "start": round(out_s, 3),
                "end": round(out_e, 3),
                "probability": round(float(w.get("probability", 1.0)), 4),
            }
        )

    removed_duration = max(0.0, total_duration - total_out_duration)
    payload: dict[str, Any] = {
        "source": silence_source,
        "params": {
            "headPad": head_pad,
            "tailPad": tail_pad,
            "minPause": min_pause,
            "targetPause": target_pause,
            "wordGuard": word_guard,
            "minCutDuration": min_cut_duration,
            "fps": fps,
        },
        "totalRawDuration": round(total_duration, 4),
        "totalOutDuration": round(total_out_duration, 4),
        "removedDuration": round(removed_duration, 4),
        "removedCuts": len(safe_cuts),
        "segments": segments,
        "wordsRetimed": words_retimed,
    }

    cuts_output_path.parent.mkdir(parents=True, exist_ok=True)
    cuts_output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[cuts] Saved {cuts_output_path} | segments={len(segments)} | "
        f"cuts={len(safe_cuts)} | raw={total_duration:.2f}s -> out={total_out_duration:.2f}s "
        f"(saved {removed_duration:.2f}s) | retimedWords={len(words_retimed)}",
        flush=True,
    )
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Transcribe voice_clean.wav with Whisper and optionally build cuts.json."
    )
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO, help="Input clean voice WAV.")
    parser.add_argument(
        "--silences", type=Path, default=DEFAULT_SILENCES, help="Optional silences.json path."
    )
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_TRANSCRIPT, help="Output transcript.json path."
    )
    parser.add_argument("--cuts-out", type=Path, default=DEFAULT_CUTS, help="Output cuts.json path.")
    parser.add_argument(
        "--model",
        default="medium",
        help="Whisper model (auto, small, medium, large-v3, etc.). Default: medium.",
    )
    parser.add_argument(
        "--device",
        choices=("auto", "cuda", "cpu"),
        default="auto",
        help="Execution device. Default: auto.",
    )
    parser.add_argument("--language", default="en", help="Language code. Default: en.")
    parser.add_argument("--initial-prompt", default=DEFAULT_PROMPT, help="Whisper initial prompt.")
    parser.add_argument(
        "--force-cuda",
        action="store_true",
        help="Attempt CUDA fp16 even if free VRAM is below the safety heuristic.",
    )
    parser.add_argument(
        "--build-cuts",
        action="store_true",
        help="Build work/cuts.json from silences.json + transcript word boundaries "
        "(reuses existing transcript.json unless --force is set).",
    )
    parser.add_argument(
        "--cuts-only",
        action="store_true",
        help="Only build cuts.json from existing transcript.json (fail if missing).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-running Whisper even if transcript.json already exists.",
    )
    parser.add_argument("--head-pad", type=float, default=0.08)
    parser.add_argument("--tail-pad", type=float, default=0.25)
    parser.add_argument("--min-pause", type=float, default=0.45)
    parser.add_argument("--target-pause", type=float, default=0.14)
    parser.add_argument("--word-guard", type=float, default=0.06)
    parser.add_argument("--fps", type=float, default=30.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.cuts_only:
        if not args.out.exists():
            print(f"[cuts] Error: transcript not found at {args.out}", file=sys.stderr)
            return 1
        transcript = json.loads(args.out.read_text(encoding="utf-8"))
        build_cuts(
            transcript=transcript,
            silences_path=args.silences,
            cuts_output_path=args.cuts_out,
            audio_path=args.audio if args.audio.exists() else None,
            head_pad=args.head_pad,
            tail_pad=args.tail_pad,
            min_pause=args.min_pause,
            target_pause=args.target_pause,
            word_guard=args.word_guard,
            fps=args.fps,
        )
        return 0

    need_transcribe = args.force or not args.build_cuts or not args.out.exists()
    if need_transcribe:
        transcript = run_whisper_transcription(
            audio_path=args.audio,
            output_path=args.out,
            requested_model=args.model,
            requested_device=args.device,
            language=args.language,
            initial_prompt=args.initial_prompt,
            force_cuda=args.force_cuda,
        )
    else:
        print(f"[transcribe] Reusing existing {args.out} (pass --force to re-run).", flush=True)
        transcript = json.loads(args.out.read_text(encoding="utf-8"))

    if args.build_cuts:
        build_cuts(
            transcript=transcript,
            silences_path=args.silences,
            cuts_output_path=args.cuts_out,
            audio_path=args.audio if args.audio.exists() else None,
            head_pad=args.head_pad,
            tail_pad=args.tail_pad,
            min_pause=args.min_pause,
            target_pause=args.target_pause,
            word_guard=args.word_guard,
            fps=args.fps,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
