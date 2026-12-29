#!/usr/bin/env python3
"""Show each word in its own script: Sinhala (or another script) for native words, Latin for English ones.

    python mix_scripts.py --words work/words.json --out work/words_mixed.json --check mixed_check.txt
    python mix_scripts.py --words work/words.json --out work/words_mixed.json --set 111=<correct word>

words.json from align_words.py holds two spellings of every word: "text" (shown) and "si" (the original
script). Where "si" is not written in Latin letters it becomes the shown text. English words stay as they are.
Ids, times and emphasis do not change, so edit_notes.json keeps working and nothing is aligned again.
The old spelling is kept as "latin"; the builder uses it to group words into the same phrases. --set corrects one word by its id and can be repeated.

The person corrected the EDIT line, not the original-script line, so the two can disagree. ALWAYS let someone
who reads the language check the --check file before rendering. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path


def is_native(word: str) -> bool:
    return any(c.isalpha() and not unicodedata.name(c, "").startswith("LATIN") for c in word)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--words", type=Path, required=True, help="words.json from align_words.py")
    ap.add_argument("--out", type=Path, required=True, help="mixed file; may not be the input file")
    ap.add_argument("--check", type=Path, help="also write the text line by line, for a person to read")
    ap.add_argument("--set", action="append", default=[], metavar="ID=WORD", help="correct the shown text of one word")
    args = ap.parse_args()
    if args.out.resolve() == args.words.resolve():
        ap.error("--out must be a different file, so the romanized version is kept")

    data = json.loads(args.words.read_text(encoding="utf-8-sig"))
    ids = {str(w["id"]) for w in data["words"]}
    fixes: dict[str, str] = {}
    for item in args.set:
        key, sep, value = item.partition("=")
        if not sep or key.strip() not in ids or not value.strip():
            ap.error(f"--set {item!r}: expected ID=WORD with an id from {args.words}")
        fixes[key.strip()] = unicodedata.normalize("NFC", value.strip())

    lines: dict[int, list[str]] = {}
    native = 0
    for w in data["words"]:
        shown = fixes.get(str(w["id"]), w.get("si") or w["text"])
        w.setdefault("latin", w["text"])
        if is_native(shown):
            w["text"] = w["si"] = shown
            native += 1
        elif str(w["id"]) in fixes:
            w["text"] = shown
        lines.setdefault(w.get("line", 0), []).append(w["text"])
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.check:
        body = "\n".join(f"[{n:02d}] {' '.join(ws)}" for n, ws in lines.items())
        args.check.write_text(body + "\n", encoding="utf-8-sig")
    print(f"[mix] {native} native-script words, {len(data['words']) - native} Latin words -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
