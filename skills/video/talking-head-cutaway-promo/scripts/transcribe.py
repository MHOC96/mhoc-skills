#!/usr/bin/env python3
"""Transcribe speech in any language, compare several models, and build tightened cuts.

Outputs:
  - work/transcript.json : full text, segments, and flat word-level timestamps (first model)
  - work/transcript_compare.txt : (two or more --model) where the models disagree
  - --review FILE        : easy text file for a person to correct; time it with align_words.py
  - work/cuts.json       : (--build-cuts) trimmed silence cut list + retimed words

--model accepts a Whisper size (small, medium, large-v3), a Hugging Face id, a CTranslate2 folder, a
fine-tuned Transformers Whisper folder (converted once, next to --out), or a CTC model folder/id such as
wav2vec2. Repeat it to compare models:
  python transcribe.py --audio work/voice.wav --language si --model <large> --model <small> --model <ctc> \\
      --review transcript_review.txt
Then, after the person has corrected the EDIT lines:
  python align_words.py --audio work/voice.wav --text transcript_review.txt --model <ctc> --status approved
  python transcribe.py --cuts-only --out work/words.json --audio work/voice.wav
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

os.environ.setdefault("KMP_BLOCKTIME", "0")  # let other programs use the CPU between steps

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
    text = str(raw_word.get("word", "")).replace("\ufffd", "").strip()  # half-decoded letters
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
    language: str | None,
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


def split_points(audio: Any, sr: int, lo: float = 2.5, hi: float = 12.0) -> list[float]:
    """Chunk borders at the quietest 150 ms found between lo and hi seconds after the last border."""
    import numpy as np

    hop = sr // 100
    rms = np.array([np.sqrt(np.mean(audio[i:i + hop] ** 2) + 1e-10) for i in range(0, max(1, len(audio) - hop), hop)])
    level = np.convolve(20 * np.log10(rms), np.ones(15) / 15, "same")
    borders = [0.0]
    total = len(audio) / sr
    while total - borders[-1] > hi:
        a, b = int((borders[-1] + lo) * 100), int((borders[-1] + hi) * 100)
        borders.append((a + int((level[a:b] - np.linspace(0, 3, b - a)).argmin())) / 100)  # prefers longer chunks
    return borders + [total]


def model_kind(model: str) -> str:
    """ct2 = CTranslate2 folder or name, hf = Transformers Whisper folder, ctc = CTC model."""
    path = Path(model)
    if (path / "model.bin").exists() and not (path / "pytorch_model.bin").exists():
        return "ct2"
    config = path / "config.json"
    if config.exists():
        info = json.loads(config.read_text(encoding="utf-8"))
        return "ctc" if any("CTC" in a for a in info.get("architectures") or []) else "hf"
    if "/" in model and not path.exists():
        from transformers import AutoConfig

        try:
            arch = AutoConfig.from_pretrained(model).architectures or []
        except Exception:  # CTranslate2 repositories have no Transformers model type
            return "ct2"
        return "ctc" if any("CTC" in a for a in arch) else "hf"
    if path.exists():
        raise ValueError(f"{model} is a folder without a config.json; it is not a speech model.")
    return "ct2"


def convert_model(model: str, work: Path) -> Path:
    """Fine-tuned Transformers Whisper -> CTranslate2 int8, with the tokenizer and mel settings beside it."""
    out = work / ("ct2-" + "".join(c if c.isalnum() else "-" for c in Path(model).name))
    if (out / "model.bin").exists() and (out / "tokenizer.json").exists() and (out / "preprocessor_config.json").exists():
        return out
    print(f"[transcribe] Converting {model} to {out} (once)", flush=True)
    from ctranslate2.converters import TransformersConverter
    from transformers import WhisperFeatureExtractor, WhisperTokenizerFast

    TransformersConverter(model, low_cpu_mem_usage=True).convert(str(out), quantization="int8", force=True)
    # Without these two files faster-whisper silently uses the wrong tokenizer and 80 mel bins.
    WhisperTokenizerFast.from_pretrained(model).backend_tokenizer.save(str(out / "tokenizer.json"))
    WhisperFeatureExtractor.from_pretrained(model).save_pretrained(str(out))
    return out


def _finish(audio_path: Path, duration: float, model: str, device: str, language: str, prompt: str,
            segs: list[dict[str, Any]]) -> dict[str, Any]:
    """Same output shape as the openai-whisper backend."""
    segments, flat = [], []
    for seg in segs:
        words = [w for w in (_clean_word_entry(r, duration) for r in seg["words"]) if w]
        for w in words:
            if flat and w["start"] < flat[-1]["start"]:
                w["start"] = flat[-1]["start"]
                w["end"] = max(w["end"], w["start"])
            flat.append(w)
        if words:
            segments.append({"id": len(segments), "start": words[0]["start"], "end": words[-1]["end"],
                             "text": " ".join(w["word"] for w in words), "words": words})
    return {"model": model, "device": device, "fp16": False, "language": language, "audioPath": str(audio_path),
            "duration": round(duration, 4), "initialPrompt": prompt, "text": " ".join(w["word"] for w in flat),
            "segments": segments, "words": flat}


def run_faster_whisper(audio_path: Path, model: str, device: str, language: str | None, prompt: str,
                       chunk: float, beam: int, threads: int, work: Path) -> dict[str, Any]:
    """Short chunks split at pauses. Fine-tuned models usually lose words on 30 s of audio."""
    import numpy as np
    from align_words import SR, load_audio
    from faster_whisper import WhisperModel

    if model_kind(model) == "hf":
        folder = str(convert_model(model, work))
        tuned = True
    else:
        folder, tuned = model, Path(model).exists()
    if device == "auto":
        import ctranslate2

        device = "cuda" if ctranslate2.get_cuda_device_count() else "cpu"
    whisper_model = WhisperModel(folder, device=device, compute_type="int8" if device == "cpu" else "int8_float16",
                                 cpu_threads=threads)
    audio = load_audio(audio_path)
    duration = len(audio) / SR
    if language is None:
        info = whisper_model.detect_language(audio[: 30 * SR])
        language = info[0]
        print(f"[transcribe] No --language given. Detected '{language}' ({info[1]:.0%}). "
              "If this is wrong, pass --language.", flush=True)
    borders = split_points(audio, SR, hi=chunk)
    segs = []
    for a, b in zip(borders, borders[1:]):
        x = np.concatenate([np.zeros(SR // 5, "float32"), audio[int(a * SR):int(b * SR)], np.zeros(SR // 2, "float32")])
        # Many scripts need several byte tokens per letter. no_repeat_ngram_size would corrupt such letters, and
        # the usual compression and probability checks would reject good text and decode it again and again.
        got, _ = whisper_model.transcribe(
            x, language=language, initial_prompt=prompt or None, beam_size=beam, word_timestamps=True,
            vad_filter=False, condition_on_previous_text=False, temperature=0.0,
            compression_ratio_threshold=None, log_prob_threshold=None, no_speech_threshold=None,
            without_timestamps=tuned, max_new_tokens=min(440, int(30 + 40 * (b - a))))
        words = [{"word": w.word, "start": w.start + a - 0.2, "end": min(b, w.end + a - 0.2), "probability": w.probability}
                 for s in got for w in s.words or []]
        # Text invented after the speech has ended is squeezed into the silence behind the chunk.
        words = [w for w in words if w["start"] < b - 0.02 and w["end"] - w["start"] > 0.03]
        # A model that does not know when to stop repeats one word many times.
        words = [w for i, w in enumerate(words)
                 if i < 3 or len({v["word"].strip() for v in words[i - 3:i + 1]}) > 1]
        segs.append({"words": words})
        print(f"[transcribe] {a:6.2f}-{b:6.2f}  " + "".join(w["word"] for w in words).strip(), flush=True)
    return _finish(audio_path, duration, model, device, language, prompt, segs)


def run_ctc(audio_path: Path, model: str, language: str | None, threads: int, work: Path) -> dict[str, Any]:
    """Greedy text from a CTC model. It writes what it hears, so it is a good independent opinion."""
    import numpy as np
    from align_words import FRAME, SR, emissions, load_audio, read_vocab

    audio = load_audio(audio_path)
    vocab = {i: c for c, i in read_vocab(model).items()}
    logp, blank = emissions(audio, model, threads)
    np.save(work / "ctc_logp.npy", logp)  # reuse with: align_words.py --emissions
    words: list[dict[str, Any]] = []
    cur, probs, first, last, prev = "", [], 0, 0, -1
    for t, i in enumerate([int(k) for k in logp.argmax(1)] + [-2]):
        c = vocab.get(i, "|")
        if i != prev and i != blank:
            if c == "|" or c.isspace():
                if cur:
                    words.append({"word": cur, "start": first * FRAME, "end": (last + 1) * FRAME,
                                  "probability": float(np.mean(probs))})
                cur, probs = "", []
            elif len(c) == 1:
                first = first if cur else t
                cur, last = cur + c, t
                probs.append(float(np.exp(logp[t, i])))
        prev = i
    segs: list[dict[str, Any]] = [{"words": []}]
    for w in words:
        if segs[-1]["words"] and w["start"] - segs[-1]["words"][-1]["end"] > 0.3:
            segs.append({"words": []})
        segs[-1]["words"].append(w)
    return _finish(audio_path, len(audio) / SR, model, "cpu", language or "", "", segs)


def heard_as(words: list[dict[str, Any]], other: list[dict[str, Any]]) -> list[tuple[float, str]]:
    """For each word: how much of its sound the other model also has (0..1), and the other model's words there.

    Works on letters, not words, because models put the spaces in different places."""
    from difflib import SequenceMatcher

    from align_words import sound_key, similarity

    def join(ws: list[dict[str, Any]]) -> tuple[str, list[int]]:
        keys = [sound_key(w["word"]) for w in ws]
        return "".join(keys), [i for i, k in enumerate(keys) for _ in k]

    a, own_a = join(words)
    b, own_b = join(other)
    hit: list[list[int]] = [[] for _ in words]
    for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(m.size if m.size > 1 else 0):
            hit[own_a[m.a + k]].append(m.b + k)
    out = []
    for w, h in zip(words, hit):
        n = max(1, len(sound_key(w["word"])))
        alt = list(dict.fromkeys(own_b[k] for k in h))
        mid = (w["start"] + w["end"]) / 2
        if not alt:
            alt = [i for i, o in enumerate(other) if o["start"] <= mid <= o["end"]]
        text = " ".join(other[i]["word"] for i in alt)
        consonants = [sound_key(x).translate(str.maketrans("", "", "aeiouvy")) for x in (w["word"], text)]
        out.append((max(len(h) / n, similarity(*consonants)), text))
    return out


def compare(results: list[dict[str, Any]], report: Path) -> None:
    """Mark every word of the first result with what the other models heard there."""
    base = results[0]
    lines = ["Words where the models disagree (?? = at least half of the other models). First column: "
             + str(base["model"]), ""]
    for seg in base["segments"]:
        for w in seg["words"]:
            w["others"], w["agree"] = [], []
        for other in results[1:]:
            near = [w for w in other["words"] if seg["start"] - 0.25 < (w["start"] + w["end"]) / 2 < seg["end"] + 0.25]
            for w, (score, alt) in zip(seg["words"], heard_as(seg["words"], near)):
                w["others"].append(alt)
                w["agree"].append(round(score, 2))
        for w in seg["words"]:
            bad = [s for s in w["agree"] if s < 0.6]
            w["doubtful"] = len(bad) * 2 >= max(1, len(w["agree"]))
            if bad:
                lines.append(f"{w['start']:7.2f}  {'??' if w['doubtful'] else '  '} {w['word']:<24} "
                             + " | ".join(a or "(nothing)" for a in w["others"]))
    report.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    total = sum(len(s["words"]) for s in base["segments"])
    doubt = sum(w["doubtful"] for s in base["segments"] for w in s["words"])
    print(f"[transcribe] {doubt} of {total} words are doubtful -> {report}", flush=True)


REVIEW_INTRO = """
HOW TO CHECK THIS TEXT
1. Only change the EDIT lines. Write the words exactly as they were spoken.
2. [??word??] means the word is uncertain. Correct it and remove the [?? and ??].
3. MAYBE shows what other speech models heard. You can ignore it.
4. To drop a line from the subtitles, delete its EDIT text.
5. Put stars around a word to make it big: *word*. Two stars for the biggest: **word**.
6. Save with Ctrl+S.
"""


def make_review(result: dict[str, Any], path: Path, max_words: int, force: bool) -> None:
    """Short spoken phrases, one block each, for align_words.py to read back."""
    from align_words import Line, is_sinhala, romanize, write_review

    if path.exists() and not force:
        print(f"[transcribe] {path} exists and may hold corrections; not replaced (use --force-review).", flush=True)
        return
    groups: list[list[dict[str, Any]]] = []
    for w in result["words"]:
        g = groups[-1] if groups else None
        if g is None or len(g) >= max_words or w["start"] - g[-1]["end"] > 0.3 or g[-1]["word"][-1] in ".?!,;:":
            groups.append([])
        groups[-1].append(w)
    lines = []
    for n, g in enumerate(groups, 1):
        text = " ".join(f"[??{romanize(w['word'])}??]" if w.get("doubtful") else romanize(w["word"]) for w in g)
        source = " ".join(w["word"] for w in g)
        maybe = [f"{romanize(w['word'])} = " + " / ".join(dict.fromkeys(f"{romanize(a)} ({a})" if is_sinhala(a) else a
                 for a in w["others"] if a)) for w in g if w.get("doubtful") and any(w["others"])]
        lines.append(Line(n, text, source if is_sinhala(source) else "", g[0]["start"], g[-1]["end"], maybe))
    write_review(path, lines, REVIEW_INTRO, force=force)
    print(f"[transcribe] Review file: {path} ({len(lines)} lines)", flush=True)


def transcribe_all(args: argparse.Namespace) -> dict[str, Any]:
    if not args.audio.exists():
        raise FileNotFoundError(f"Audio file not found: {args.audio}")
    work = args.out.parent
    work.mkdir(parents=True, exist_ok=True)
    models = [m for part in args.model or ["medium"] for m in part.split(",") if m]
    language = None if args.language in (None, "", "auto") else args.language
    results = []
    for m in models:
        backend = args.backend
        if backend == "auto":
            try:
                import faster_whisper  # noqa: F401

                backend = "faster-whisper"
            except ImportError:
                backend = "openai"
        if backend != "openai" and m != "auto" and model_kind(m) == "ctc":
            r = run_ctc(args.audio, m, language, args.threads, work)
        elif backend == "faster-whisper":
            r = run_faster_whisper(args.audio, "medium" if m == "auto" else m, args.device, language,
                                   args.initial_prompt, args.chunk, args.beam, args.threads, work)
        else:
            if language is None:
                print("[transcribe] No --language given; Whisper will detect it. Check the result.", flush=True)
            r = run_whisper_transcription(args.audio, args.out, m, args.device, language, args.initial_prompt,
                                          args.force_cuda)
        results.append(r)
        language = language or r["language"] or None  # every model must use the same language
        if len(models) > 1:
            name = "".join(c if c.isalnum() else "-" for c in Path(m).name)
            (work / f"transcript_{name}.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    if len(results) > 1:
        compare(results, work / "transcript_compare.txt")
    args.out.write_text(json.dumps(results[0], indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[transcribe] Saved {args.out} | language={results[0]['language']} | words={len(results[0]['words'])}", flush=True)
    return results[0]


def load_transcript(path: Path) -> dict[str, Any]:
    """transcript.json, or the words.json that align_words.py writes."""
    data = json.loads(path.read_text(encoding="utf-8"))
    for w in data.get("words") or []:
        w.setdefault("word", w.get("text", ""))
        w.setdefault("probability", w.get("confidence", 1.0))
    return data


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
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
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
        action="append",
        help="Whisper size, Hugging Face id, or local folder (Whisper or CTC). Repeat to compare models; "
        "the first one is the main result. Default: medium.",
    )
    parser.add_argument(
        "--device",
        choices=("auto", "cuda", "cpu"),
        default="auto",
        help="Execution device. Default: auto.",
    )
    parser.add_argument("--language", default=None,
                        help="Spoken language code, such as si, en or ta. If omitted it is detected and printed.")
    parser.add_argument("--backend", choices=("auto", "faster-whisper", "openai"), default="auto",
                        help="auto uses faster-whisper when it is installed.")
    parser.add_argument("--chunk", type=float, default=12.0, help="Longest piece decoded at once, in seconds.")
    parser.add_argument("--beam", type=int, default=5)
    parser.add_argument("--threads", type=int, default=3)
    parser.add_argument("--review", type=Path, help="Write a text file for a person to correct.")
    parser.add_argument("--force-review", action="store_true", help="Replace an existing --review file and any corrections in it.")
    parser.add_argument("--review-words", type=int, default=7, help="Most words in one review line.")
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
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parse_args()

    if args.cuts_only:
        if not args.out.exists():
            print(f"[cuts] Error: transcript not found at {args.out}", file=sys.stderr)
            return 1
        transcript = load_transcript(args.out)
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
        transcript = transcribe_all(args)
        if args.review:
            make_review(transcript, args.review, args.review_words, args.force_review)
    else:
        print(f"[transcribe] Reusing existing {args.out} (pass --force to re-run).", flush=True)
        transcript = load_transcript(args.out)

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
