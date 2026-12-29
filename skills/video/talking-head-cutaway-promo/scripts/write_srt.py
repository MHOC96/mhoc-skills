#!/usr/bin/env python3
"""Write an .srt subtitle file from edit_plan.json.

    python write_srt.py --plan remotion/public/edit_plan.json --words work/words.json --out output/final.srt

The animated captions show 1-3 words at a time, which is too quick for a normal
subtitle track. This joins them into lines that last about 1-3 seconds, with at
most 2 rows of 42 characters. Words keep the order in which they are spoken,
including words shown behind the speaker. The text is never changed.

--words checks that every word matches words.json, and uses its spoken lines to
choose better breaks. Standard library only. Exit code 1 when the check fails.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HARD_MAX = 5.0      # seconds; no subtitle is longer unless one phrase is
PAUSE = 0.5         # a silence this long should start a new subtitle
LINGER = 0.4        # how long a subtitle stays after its last word
MIN_GAP = 0.04      # empty time kept between two subtitles when there is room


def read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as err:
        raise SystemExit(f"[srt] ERROR: cannot read {path}: {err}")


def spoken_words(plan: dict) -> list[dict]:
    """All words in spoken order. A word behind the speaker may overlap the phrases after it."""
    fps = plan["video"]["fps"]
    words = [{"text": w["text"], "start": w["startFrame"] / fps, "end": w["endFrame"] / fps, "phrase": p["id"], "line": None}
             for p in plan["phrases"] for w in p["words"]]
    return sorted(words, key=lambda w: w["start"])  # stable, so equal times keep the plan's order


def check(words: list[dict], source: list[dict]) -> str | None:
    for i, (a, b) in enumerate(zip(words, source)):
        if a["text"] != b["text"]:
            return f"word {i + 1} is '{a['text']}' in the plan but '{b['text']}' in words.json"
    if len(words) != len(source):
        return f"the plan has {len(words)} words but words.json has {len(source)}"
    return None


def wrap(texts: list[str], width: int) -> list[str] | None:
    """One row if it fits, else the most even two rows, else None."""
    whole = " ".join(texts)
    if len(whole) <= width or len(texts) == 1:
        return [whole]
    rows = [(" ".join(texts[:k]), " ".join(texts[k:])) for k in range(1, len(texts))]
    rows = [r for r in rows if max(map(len, r)) <= width]
    return list(min(rows, key=lambda r: (abs(len(r[0]) - len(r[1])), len(r[0]) > len(r[1])))) if rows else None


def shown_until(words: list[dict], j: int, start: float, args: argparse.Namespace, total: float) -> float:
    """When the subtitle that ends with word j-1 disappears."""
    last = words[j - 1]["end"]
    end = max(last + LINGER, start + args.min_seconds)
    if j < len(words):
        following = words[j]["start"]
        end = min(end, following - MIN_GAP if following - MIN_GAP > start else following)
    return min(max(end, start + 0.1), total)


def cost(words: list[dict], i: int, j: int, args: argparse.Namespace, total: float) -> float | None:
    group = words[i:j]
    rows = wrap([w["text"] for w in group], args.width)
    if rows is None:
        return None
    start = group[0]["start"]
    length = shown_until(words, j, start, args, total) - start
    value = 1.0 + 12 * max(0.0, args.min_seconds - length) + 6 * max(0.0, length - args.max_seconds) + 0.3 * (len(rows) - 1)
    if length > HARD_MAX:
        value += 200
    for a, b in zip(group, group[1:]):
        gap = b["start"] - a["end"]
        value += 8 if gap >= PAUSE else 0
        value += 6 if re.search(r"[.!?…]$", a["text"]) else 0
        value += 1.5 if a["line"] != b["line"] else 0
    if j < len(words):
        a, b = words[j - 1], words[j]
        value += 6 if a["phrase"] == b["phrase"] else 0  # do not split what is shown together
        value += 1.5 if a["line"] == b["line"] and a["line"] is not None else 0
        value -= min(b["start"] - a["end"], 0.5)
    return value


def group_words(words: list[dict], args: argparse.Namespace, total: float) -> list[tuple[int, int]]:
    """Cheapest split into subtitles."""
    best: list[tuple[float, int]] = [(0.0, 0)] + [(float("inf"), 0)] * len(words)
    for j in range(1, len(words) + 1):
        for i in range(j - 1, -1, -1):
            value = cost(words, i, j, args, total)
            if value is None:
                break  # more words only make it longer
            if best[i][0] + value < best[j][0] - 1e-9:
                best[j] = (best[i][0] + value, i)
    out, j = [], len(words)
    while j:
        out.append((best[j][1], j))
        j = best[j][1]
    return out[::-1]


def clock(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", type=Path, required=True, help="edit_plan.json")
    ap.add_argument("--words", type=Path, help="words.json, to check the text and find better breaks")
    ap.add_argument("--out", type=Path, required=True, help="the .srt file to write")
    ap.add_argument("--width", type=int, default=42, help="most characters in one row (2 rows at most)")
    ap.add_argument("--min-seconds", type=float, default=1.0)
    ap.add_argument("--max-seconds", type=float, default=3.0)
    args = ap.parse_args()

    plan = read(args.plan)
    words = spoken_words(plan)
    if not words:
        raise SystemExit("[srt] ERROR: the plan has no words")
    if args.words:
        source = read(args.words).get("words", [])
        problem = check(words, source)
        if problem:
            print(f"[srt] ERROR: {problem}. Build the plan again. Nothing was written.", file=sys.stderr)
            return 1
        for w, s in zip(words, source):
            w["line"] = s.get("line")
    total = plan["video"]["durationInFrames"] / plan["video"]["fps"]
    blocks, lengths = [], []
    for n, (i, j) in enumerate(group_words(words, args, total), 1):
        start = words[i]["start"]
        end = shown_until(words, j, start, args, total)
        rows = wrap([w["text"] for w in words[i:j]], args.width) or [" ".join(w["text"] for w in words[i:j])]
        blocks.append(f"{n}\n{clock(start)} --> {clock(end)}\n" + "\n".join(rows) + "\n")
        lengths.append(end - start)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(blocks), encoding="utf-8", newline="\n")
    print(f"[srt] {len(words)} words in {len(blocks)} subtitles, {min(lengths):.1f}-{max(lengths):.1f} s each -> {args.out}")
    print("[srt] text matches words.json" if args.words else "[srt] text not checked, no --words given")
    return 0


if __name__ == "__main__":
    sys.exit(main())
