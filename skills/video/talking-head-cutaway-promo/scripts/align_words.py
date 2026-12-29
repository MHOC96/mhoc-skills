#!/usr/bin/env python3
"""Accurate word timings for a known text, by CTC forced alignment (Viterbi).

Takes the corrected review file from transcribe.py (or plain text) and writes words.json:
  {"status": "...", "words": [{"id","si","text","start","end","confidence","emphasis","line"}]}

The on-screen word (the EDIT line) always decides which words exist and how they are spelled.
The original-script line is only a pronunciation hint, so word counts may differ after correction,
lines may be deleted, and words that exist only in the EDIT line are still timed.

Examples
  python align_words.py --audio work/voice16k.wav --text transcript_review.txt \
      --model <hf-id-or-folder> --lexicon work/lexicon.json --out work/words.json
  python align_words.py --audio talk.wav --text talk.txt --model facebook/wav2vec2-base-960h
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

SR = 16000
HOP = 320  # wav2vec2 family: one output frame per 20 ms
FRAME = HOP / SR

# --------------------------------------------------------------------------- review file

HEADER = re.compile(r"^\s*\[\s*(\d+)\s*\]\s*(?:(\d+):(\d+(?:[.,]\d+)?)\s*-+\s*(\d+):(\d+(?:[.,]\d+)?))?\s*$")
TAG = re.compile(r"^\s*(SI|SRC|EDIT|MAYBE|NOTE)\s*:\s*(.*)$", re.I)


@dataclass
class Line:
    id: int
    text: str = ""
    source: str = ""
    start: float | None = None
    end: float | None = None
    maybe: list[str] = field(default_factory=list)


def _clock(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{t % 60:04.1f}"


def write_review(path: Path, lines: list[Line], intro: str, src_tag: str = "SRC", force: bool = False) -> None:
    """UTF-8 with BOM and CRLF, so Windows Notepad shows and saves it correctly. Never replaces a file by default."""
    if path.exists() and not force:
        raise FileExistsError(f"{path} exists and may hold a person's corrections; not replaced.")
    out = ["# " + s if s else "#" for s in intro.strip("\n").split("\n")] + [""]
    for ln in lines:
        out.append(f"[{ln.id:02d}]  {_clock(ln.start or 0)} - {_clock(ln.end or 0)}")
        if ln.source:
            out.append(f"{src_tag + ':':<7}{ln.source}")
        out.append(f"{'EDIT:':<7}{ln.text}")
        out += [f"{'MAYBE:':<7}{m}" for m in ln.maybe] + [""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\xef\xbb\xbf" + "\r\n".join(out).encode("utf-8"))


def decode_text(raw: bytes) -> str:
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if raw.startswith(bom):
            return raw.decode(enc)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def read_review(path: Path) -> list[Line]:
    """Read an edited review file. Without [01] headers every text line becomes one Line."""
    rows = decode_text(path.read_bytes()).splitlines()
    if not any(HEADER.match(r) for r in rows):
        texts = [r.strip() for r in rows if r.strip() and not r.lstrip().startswith("#")]
        return [Line(i + 1, t) for i, t in enumerate(texts)]
    lines: list[Line] = []
    last = ""
    for r in rows:
        if r.lstrip().startswith("#"):
            continue
        h = HEADER.match(r)
        if h:
            ln = Line(int(h[1]))
            if h[2]:
                ln.start = int(h[2]) * 60 + float(h[3].replace(",", "."))
                ln.end = int(h[4]) * 60 + float(h[5].replace(",", "."))
            lines.append(ln)
            last = "head"
            continue
        if not lines or not r.strip():
            continue
        t = TAG.match(r)
        key, body = (t[1].upper(), t[2].strip()) if t else (("EDIT" if last in ("SI", "SRC", "EDIT") else "NOTE"), r.strip())
        if t and lines[-1].text and key in ("SI", "SRC", "EDIT"):  # the [01] header was deleted by accident
            lines.append(Line(lines[-1].id))
        if key in ("SI", "SRC"):
            lines[-1].source = body
        elif key == "EDIT":
            lines[-1].text = (lines[-1].text + " " + body).strip()
        elif key == "MAYBE":
            lines[-1].maybe.append(body)
        last = key
    return [ln for ln in lines if ln.text.strip()]


def split_words(text: str) -> list[tuple[str, bool, int]]:
    """-> (word, doubtful, emphasis). [??word??] marks doubt, *word* / **word** marks emphasis 1 / 2."""
    out, doubt = [], False
    text = re.sub(r"(\*{1,2})([^*]+)\1", lambda m: " ".join(m[1] + w + m[1] for w in m[2].split()), text)
    for raw in re.sub(r"(\[\?\?|\?\?\])", r" \1 ", text).split():
        if raw == "[??":
            doubt = True
            continue
        if raw == "??]":
            doubt = False
            continue
        stars = 0
        m = re.match(r"^(\*{1,2})(.+?)\*{1,2}([?!.,]*)$", raw)
        if m:
            stars, raw = len(m[1]), m[2] + m[3]
        w = raw.strip("\u200b\ufeff.,;:\"'\u201c\u201d\u2018\u2019()[]{}*\u2026-\u2013\u2014")
        if re.search(r"\w", w):
            out.append((w, doubt, stars))
    return out


# --------------------------------------------------------------------------- text -> model letters

SI_EQUIV = ["\u0db1\u0dab", "\u0dbd\u0dc5", "\u0dc3\u0dc1\u0dc2", "\u0daf\u0db0", "\u0dad\u0dae", "\u0db6\u0db7", "\u0d9c\u0d9d\u0d9f",
            "\u0d9a\u0d9b", "\u0db4\u0db5", "\u0da7\u0da8", "\u0da9\u0daa\u0dac", "\u0da0\u0da1", "\u0dd2\u0dd3", "\u0dd4\u0dd6",
            "\u0dd9\u0dda", "\u0ddc\u0ddd", "\u0dd0\u0dd1", "\u0d85\u0d86", "\u0d87\u0d88", "\u0d89\u0d8a", "\u0d8b\u0d8c",
            "\u0d91\u0d92", "\u0d94\u0d95"]
SI_CLASS = {c: g for g in SI_EQUIV for c in g}
AL, ZWJ, ZWNJ = "\u0dca", "\u200d", "\u200c"

# Latin consonant -> Sinhala letters it may stand for
LAT_CONS = {"th": "\u0dad\u0dae\u0daf", "dh": "\u0daf\u0db0", "ch": "\u0da0\u0da1", "sh": "\u0dc1\u0dc2\u0dc3", "ph": "\u0dc6\u0db4\u0db5",
            "bh": "\u0db6\u0db7", "kh": "\u0d9a\u0d9b", "gh": "\u0d9c\u0d9d", "ck": "\u0d9a", "ny": "\u0da4\u0da5", "gn": "\u0da4\u0da5",
            "k": "\u0d9a\u0d9b", "c": "\u0d9a", "q": "\u0d9a", "g": "\u0d9c\u0d9d\u0d9f", "j": "\u0da2", "t": "\u0da7\u0da8\u0dad",
            "d": "\u0da9\u0daa\u0dac\u0daf\u0db0", "n": "\u0db1\u0dab\u0d82\u0da4\u0db3", "p": "\u0db4\u0db5", "b": "\u0db6\u0db7\u0db9",
            "m": "\u0db8\u0d82\u0db9", "y": "\u0dba", "r": "\u0dbb", "l": "\u0dbd\u0dc5", "v": "\u0dc0", "w": "\u0dc0",
            "s": "\u0dc3\u0dc1\u0dc2", "z": "\u0dc3", "h": "\u0dc4", "f": "\u0dc6"}
# Latin vowel -> (dependent signs, independent letters, may be silent: the inherent "a")
LAT_VOW = {"aa": ("\u0dcf\u0dd1\u0dd0", "\u0d86\u0d85\u0d88\u0d87", False), "ae": ("\u0dd0\u0dd1", "\u0d87\u0d88", False),
           "ee": ("\u0dd3\u0dd2\u0dda", "\u0d8a\u0d89\u0d92", False), "ii": ("\u0dd3\u0dd2", "\u0d8a\u0d89", False),
           "oo": ("\u0dd6\u0dd4\u0ddd", "\u0d95\u0d8c\u0d8b", False), "uu": ("\u0dd6\u0dd4", "\u0d8c\u0d8b", False),
           "a": ("\u0dcf\u0dd0\u0dd1", "\u0d85\u0d86\u0d87\u0d88", True), "i": ("\u0dd2\u0dd3", "\u0d89\u0d8a", False),
           "u": ("\u0dd4\u0dd6", "\u0d8b\u0d8c", False), "e": ("\u0dd9\u0dda\u0dd0", "\u0d91\u0d92\u0d87", False),
           "o": ("\u0ddc\u0ddd", "\u0d94\u0d95", False)}

Tok = tuple[str, bool]  # (letters this position may be, optional)
STAR: list[Tok] = [("*", False)]


def is_sinhala(s: str) -> bool:
    return any("\u0d80" <= c <= "\u0dff" for c in s)


def sinhala_tokens(word: str) -> list[Tok]:
    out: list[Tok] = []
    for c in unicodedata.normalize("NFC", word):
        if c == ZWJ:
            out.append((ZWJ, True))
        elif "\u0d80" <= c <= "\u0dff":
            out.append((SI_CLASS.get(c, c), c == AL))
    return out


def latin_to_sinhala_tokens(word: str) -> list[Tok]:
    """Romanised word -> Sinhala letter classes. Ambiguous letters stay ambiguous; the audio decides."""
    w = re.sub(r"[^a-z]", "", strip_marks(word).lower())
    w = w.replace("x", "ks")
    out: list[Tok] = []
    i, prev = 0, ""  # prev: "", "C" or "V"
    while i < len(w):
        if w[i:i + 2] == "ng":
            out += [("\u0d82\u0d9f\u0db1", False), ("\u0d9c\u0d9f", True)]
            prev, i = "C", i + 2
        elif w[i:i + 2] in LAT_CONS or w[i] in LAT_CONS:
            n = 2 if w[i:i + 2] in LAT_CONS else 1
            if prev == "C":
                out.append((AL, True))
            out.append((LAT_CONS[w[i:i + n]], False))
            prev, i = "C", i + n
        else:
            n = 2 if w[i:i + 2] in LAT_VOW else 1
            dep, ind, silent = LAT_VOW.get(w[i:i + n], ("", "", True))
            if prev == "C":
                out.append((dep, silent))
            elif prev == "V":  # vowel pairs are written with a glide: "ai" = a + yi, "au" = a + wu
                out += [("\u0dba\u0dc0", True), (dep + ind, True)]
            else:
                out.append((ind, False))
            prev, i = "V", i + n
    if prev == "C":
        out.append((AL, True))
    return [t for t in out if t[0]]


def strip_marks(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


_ROM_C = {"\u0d9a": "k", "\u0d9b": "k", "\u0d9c": "g", "\u0d9d": "g", "\u0d9f": "ng", "\u0da0": "ch", "\u0da1": "ch", "\u0da2": "j",
          "\u0da4": "n", "\u0da5": "n", "\u0da7": "t", "\u0da8": "t", "\u0da9": "d", "\u0daa": "d", "\u0dab": "n", "\u0dac": "nd",
          "\u0dad": "th", "\u0dae": "th", "\u0daf": "d", "\u0db0": "d", "\u0db1": "n", "\u0db3": "nd", "\u0db4": "p", "\u0db5": "p",
          "\u0db6": "b", "\u0db7": "b", "\u0db8": "m", "\u0db9": "mb", "\u0dba": "y", "\u0dbb": "r", "\u0dbd": "l", "\u0dc0": "w",
          "\u0dc1": "sh", "\u0dc2": "sh", "\u0dc3": "s", "\u0dc4": "h", "\u0dc5": "l", "\u0dc6": "f", "\u0d82": "n"}
_ROM_V = {"\u0dcf": "a", "\u0dd0": "a", "\u0dd1": "a", "\u0dd2": "i", "\u0dd3": "i", "\u0dd4": "u", "\u0dd6": "u", "\u0dd9": "e",
          "\u0dda": "e", "\u0ddb": "ai", "\u0ddc": "o", "\u0ddd": "o", "\u0dde": "au", "\u0dd8": "ru"}
_ROM_I = {"\u0d85": "a", "\u0d86": "a", "\u0d87": "a", "\u0d88": "a", "\u0d89": "i", "\u0d8a": "i", "\u0d8b": "u", "\u0d8c": "u",
          "\u0d91": "e", "\u0d92": "e", "\u0d93": "ai", "\u0d94": "o", "\u0d95": "o", "\u0d96": "au"}


def romanize(word: str) -> str:
    """Plain romanisation, used only to pair words and as a first draft of the EDIT line."""
    if not is_sinhala(word):
        return word
    s, out = [c for c in unicodedata.normalize("NFC", word) if c not in (ZWJ, ZWNJ)], ""
    for i, c in enumerate(s):
        nxt = s[i + 1] if i + 1 < len(s) else ""
        if c in _ROM_C:
            out += _ROM_C[c] + ("" if c == "\u0d82" or nxt == AL or nxt in _ROM_V else "a")
        elif c in _ROM_V:
            out += _ROM_V[c]
        elif c in _ROM_I:
            out += _ROM_I[c]
        elif c != AL:
            out += c
    return out


def sound_key(word: str) -> str:
    w = re.sub(r"[^\w]", "", strip_marks(romanize(word)).lower())
    for a, b in (("ae", "a"), ("dh", "d"), ("th", "t"), ("ck", "k"), ("c", "k"), ("w", "v"), ("ph", "f"), ("ee", "i"), ("oo", "u"),
                 ("x", "ks"), ("z", "s"), ("sh", "s"), ("d", "t")):
        w = w.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", w)


def similarity(a: str, b: str) -> float:
    ka, kb = sound_key(a), sound_key(b)
    return SequenceMatcher(None, ka, kb, autojunk=False).ratio() if ka and kb else 0.0


def pair_words(shown: list[str], source: list[str]) -> list[str]:
    """For every shown word, the source word(s) it corresponds to, or ''. Counts may differ."""
    n, m, GAP = len(shown), len(source), 0.55
    cost = np.full((n + 1, m + 1), 1e9)
    back: dict[tuple[int, int], tuple[int, int]] = {}
    cost[0, 0] = 0
    for i in range(n + 1):
        for j in range(m + 1):
            for di, dj in ((1, 1), (1, 0), (0, 1), (1, 2), (2, 1), (1, 3), (3, 1)):
                if di > i or dj > j:
                    continue
                c = cost[i - di, j - dj]
                if di and dj:
                    c += (1 - similarity("".join(shown[i - di:i]), "".join(source[j - dj:j]))) * max(di, dj) + 0.02 * (di + dj - 2)
                else:
                    c += GAP
                if c < cost[i, j] - 1e-9:
                    cost[i, j], back[i, j] = c, (di, dj)
    res = [""] * n
    i, j = n, m
    while (i, j) in back:
        di, dj = back[i, j]
        if di == 1 and dj:
            res[i - 1] = " ".join(source[j - dj:j])
        elif di > 1 and dj:  # one source word split into several shown words
            res[max(range(i - di, i), key=lambda k: similarity(shown[k], source[j - 1]))] = source[j - 1]
        i, j = i - di, j - dj
    return [s if similarity(w, s.replace(" ", "")) >= 0.5 else "" for w, s in zip(shown, res)]


# --------------------------------------------------------------------------- acoustic model

def load_audio(path: Path) -> np.ndarray:
    """Any audio or video file -> mono 16 kHz float32."""
    try:
        import soundfile as sf
        a, sr = sf.read(str(path), dtype="float32", always_2d=True)
        if sr == SR:
            return a.mean(1)
    except Exception:  # not a format libsndfile knows
        pass
    import av
    out = []
    with av.open(str(path)) as c:
        rs = av.AudioResampler(format="flt", layout="mono", rate=SR)
        for f in c.decode(audio=0):
            out += [r.to_ndarray().ravel() for r in rs.resample(f)]
        out += [r.to_ndarray().ravel() for r in rs.resample(None)]
    return np.concatenate(out).astype("float32")


def read_vocab(model: str) -> dict[str, int]:
    d = Path(model)
    if (d / "vocab.json").exists():
        v = json.loads((d / "vocab.json").read_text(encoding="utf-8"))
        if (d / "added_tokens.json").exists():
            v.update(json.loads((d / "added_tokens.json").read_text(encoding="utf-8")))
        return v
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(model).get_vocab()


def emissions(audio: np.ndarray, model: str, threads: int, window: float = 20.0, overlap: float = 2.0) -> tuple[np.ndarray, int]:
    """Per-frame log-probabilities (T, V) and the blank id. Long audio is run in overlapping windows."""
    import torch
    from transformers import AutoConfig, AutoFeatureExtractor, AutoModelForCTC
    torch.set_num_threads(threads)
    fe = AutoFeatureExtractor.from_pretrained(model)
    m = AutoModelForCTC.from_pretrained(model).eval()
    w, o = int(window * SR), int(overlap * SR)
    out = []
    for s in range(0, len(audio), w):
        lo, hi = max(0, s - o), min(len(audio), s + w + o)
        x = audio[lo:hi]
        if len(x) < 800:
            break
        iv = fe(x, sampling_rate=SR, return_tensors="pt").input_values
        with torch.inference_mode():
            lp = m(iv).logits.log_softmax(-1)[0].numpy()
        i = (s - lo) // HOP
        out.append(lp[i:i + (min(len(audio), s + w) - s) // HOP])
        print(f"[align] acoustic model {min(len(audio), s + w) / SR:.0f}/{len(audio) / SR:.0f} s", flush=True)
    return np.concatenate(out), int(AutoConfig.from_pretrained(model).pad_token_id or 0)


# --------------------------------------------------------------------------- forced alignment

@dataclass
class Word:
    text: str
    source: str
    line: int
    doubt: bool
    emphasis: int
    variants: list[list[Tok]]
    window: tuple[int, int] | None = None
    pick: int = 0


class Aligner:
    def __init__(self, logp: np.ndarray, vocab: dict[str, int], blank: int):
        self.lp, self.vocab, self.blank = logp.astype("float32"), vocab, blank
        self.sep = vocab.get("|", vocab.get(" "))
        skip = {blank, self.sep} | {i for k, i in vocab.items() if len(k) > 1 or not k.strip()}
        self.letters = np.array([i for i in range(logp.shape[1]) if i not in skip])
        self.star = self.lp[:, self.letters].max(1)
        self.cache: dict[tuple[int, ...], np.ndarray] = {}

    def ids(self, cls: str) -> tuple[int, ...]:
        return tuple(sorted({self.vocab[c] for c in cls if c in self.vocab}))

    def emit(self, ids: tuple[int, ...]) -> np.ndarray:
        if ids not in self.cache:
            self.cache[ids] = self.lp[:, list(ids)].max(1)
        return self.cache[ids]

    def usable(self, toks: list[Tok]) -> list[Tok]:
        t = [k for k in toks if k[0] == "*" or self.ids(k[0])]
        return t if any(not opt for _, opt in t) else list(STAR)

    def viterbi(self, words: list[list[Tok]], windows: list[tuple[int, int] | None], t0: int = 0, t1: int | None = None):
        """-> (score, per word list of (token, first frame, last frame, best probability)) or None if impossible."""
        t1 = len(self.lp) if t1 is None else t1
        T = t1 - t0
        if T < 1:
            return None
        ids, opt, owner = [], [], []
        for w, toks in enumerate(words):
            if w and self.sep is not None:
                ids.append((self.sep,)); opt.append(True); owner.append(-1)
            for cls, o in toks:
                ids.append(("*",) if cls == "*" else self.ids(cls)); opt.append(o); owner.append(w)
        n = len(ids)
        S = 2 * n + 1
        E = np.empty((S, T), "float32")
        E[0::2] = self.lp[t0:t1, self.blank]
        for j, c in enumerate(ids):
            E[2 * j + 1] = self.star[t0:t1] if c == ("*",) else self.emit(c)[t0:t1]
            win = windows[owner[j]] if owner[j] >= 0 else None
            if win:
                E[2 * j + 1, :max(0, win[0] - t0)] = -1e6
                E[2 * j + 1, max(0, win[1] - t0):] = -1e6
        # reach[k][s]: may state s be entered from state s-k (k = 1..4)?
        reach = np.zeros((5, S), bool)
        reach[0] = True
        reach[1, 1:] = True
        for j in range(n):
            s = 2 * j + 1
            if j and not set(ids[j]) & set(ids[j - 1]):
                reach[2, s] = True
            if j and opt[j - 1]:
                reach[3, s] = True
                if j > 1 and not set(ids[j]) & set(ids[j - 2]):
                    reach[4, s] = True
        a = np.full(S, -np.inf, "float32")
        a[:2] = E[:2, 0]
        if n > 1 and opt[0]:
            a[3] = E[3, 0]
        bp = np.zeros((T, S), "uint8")
        cand = np.full((5, S), -np.inf, "float32")
        for t in range(1, T):
            for k in range(min(5, S)):
                cand[k, k:] = a[:S - k] if k else a
                cand[k][~reach[k]] = -np.inf
            bp[t] = cand.argmax(0)
            a = cand[bp[t], np.arange(S)] + E[:, t]
        ends = [S - 1, S - 2] + ([S - 3, S - 4] if n > 1 and opt[-1] else [])
        s = max(ends, key=lambda q: a[q])
        score = float(a[s])
        if not np.isfinite(score) or score < -9e5:
            return None
        res: list[list] = [[] for _ in words]
        for t in range(T - 1, -1, -1):
            if s % 2 and owner[s // 2] >= 0:
                r = res[owner[s // 2]]
                p = float(np.exp(E[s, t]))
                if r and r[-1][0] == s:
                    r[-1][1] = t + t0
                    r[-1][3] = max(r[-1][3], p)
                else:
                    r.append([s, t + t0, t + t0, p])
            s -= int(bp[t, s])
        return score, [r[::-1] for r in res]

    def uncovered(self, path, min_letters: int = 5):
        """Places where the model hears letters but the text has no word: a missing or deleted phrase."""
        name = {i: c for c, i in self.vocab.items()}
        best = self.lp.argmax(1)
        edges = [(-1, -1)] + [(p[0][1], p[-1][2]) for p in path] + [(len(self.lp), len(self.lp))]
        for (_, a), (b, _) in zip(edges, edges[1:]):
            hit = [t for t in range(a + 1, b) if best[t] in self.letters and best[t] != best[t - 1]]
            if len(hit) >= min_letters:
                yield hit[0] * FRAME, (hit[-1] + 1) * FRAME, "".join(name[int(best[t])] for t in hit)

    def align(self, words: list[Word]):
        def run(use_windows=True):
            return self.viterbi([w.variants[w.pick] for w in words], [w.window if use_windows else None for w in words])
        res = run()
        if res is None:
            print("[align] line times do not fit the text; aligning without them", flush=True)
            for w in words:
                w.window = None
            res = run()
        if res is None:
            raise SystemExit("[align] the text is too long for this audio. Is it the right file?")
        for _ in range(2):  # let the audio choose between pronunciations
            changed, path = False, res[1]
            for i, w in enumerate(words):
                if len(w.variants) < 2:
                    continue
                lo = path[i - 1][-1][2] + 1 if i else 0
                hi = path[i + 1][0][1] if i + 1 < len(words) else len(self.lp)
                lo, hi = max(lo, path[i][0][1] - 50), min(hi, path[i][-1][2] + 50)
                sc = [self.viterbi([v], [None], lo, hi) for v in w.variants]
                best = max(range(len(sc)), key=lambda k: sc[k][0] if sc[k] else -1e9)
                changed |= best != w.pick
                w.pick = best
            if not changed:
                break
            res = run() or res
        path = res[1]
        for i, w in enumerate(words):  # a word next to a missing phrase can catch one letter of that phrase
            path[i] = self._pull_together(w, path[i], path[i - 1][-1][2] + 1 if i else 0,
                                          path[i + 1][0][1] if i + 1 < len(words) else len(self.lp))
        return path

    def _pull_together(self, w: Word, toks: list, lo: int, hi: int) -> list:
        gaps = [(b[1] - a[2], k + 1) for k, (a, b) in enumerate(zip(toks, toks[1:]))]
        if not gaps or max(gaps)[0] < 10:
            return toks
        k = max(gaps)[1]
        a, b = toks[k - 1][2], toks[k][1]
        best = self.lp[a + 1:b].argmax(1)
        skipped = sum(1 for x, y in zip(best, np.r_[-1, best[:-1]]) if x != y and x in self.letters)
        if skipped < 2:
            return toks
        if w.window:
            lo, hi = max(lo, w.window[0]), min(hi, w.window[1])
        variant = [w.variants[w.pick]]
        # keep the whole word on the side of the gap where it fits the sound better
        tries = [self.viterbi(variant, [None], max(lo, b - 12), hi), self.viterbi(variant, [None], lo, min(hi, a + 13))]
        found = [r[1][0] for r in tries if r]
        return max(found, key=lambda r: np.mean([p for *_, p in r])) if found else toks


# --------------------------------------------------------------------------- boundaries on the waveform

class Onsets:
    """5 ms energy and spectral-change curves, used to move CTC times onto the audible word start and end."""
    H = 80

    def __init__(self, audio: np.ndarray):
        n = 320
        x = np.pad(audio, (n // 2, n))
        idx = np.arange(0, len(audio), self.H)[:, None] + np.arange(n)
        fr = x[np.minimum(idx, len(x) - 1)] * np.hanning(n)
        P = np.abs(np.fft.rfft(fr, 512)) ** 2
        edges = np.unique(np.geomspace(3, 256, 25).astype(int))
        self.mel = 10 * np.log10(np.stack([P[:, a:b].sum(1) for a, b in zip(edges, edges[1:])], 1) + 1e-7)
        self.db = 10 * np.log10(P[:, 3:].sum(1) + 1e-7)
        self.floor, self.top = np.percentile(self.db, 3), np.percentile(self.db, 90)
        d = np.zeros_like(self.mel)
        d[2:-2] = self.mel[4:] - self.mel[:-4]
        self.flux = np.maximum(d, 0).mean(1)
        self.quiet = self.floor + 0.35 * (self.top - self.floor)

    def i(self, t: float) -> int:
        return int(np.clip(round(t * SR / self.H), 0, len(self.db) - 1))

    def start(self, t: float, lo: float, hiss: bool = False) -> float:
        """Strongest sound change near the CTC time. s, sh and f are recognised late, so look further back."""
        back, width = (0.07, 0.06) if hiss else (0.03, 0.045)
        a, b = self.i(max(lo, t - 0.12 - back / 2)), self.i(t + 0.03)
        if b - a < 3:
            return t
        k = np.arange(a, b + 1)
        prior = np.exp(-0.5 * ((k * self.H / SR - (t - back)) / width) ** 2)
        s = (self.flux[a:b + 1] + 0.5) * prior
        return float(k[s.argmax()] * self.H / SR)

    def end(self, t: float, hi: float) -> float:
        """Follow the last sound until it goes quiet or the next word starts."""
        j, stop = self.i(t), self.i(min(hi, t + 0.35))
        while j < stop and self.db[j] > self.quiet:
            j += 1
        return min(hi, max(t, j * self.H / SR))


# --------------------------------------------------------------------------- main

def build_words(lines: list[Line], lexicon: dict, si_model: bool, pad: float) -> list[Word]:
    say = {k.lower(): v for k, v in (lexicon.get("pronounce") or {}).items()}
    words: list[Word] = []

    def tokens(w: str) -> list[list[Tok]]:
        if not si_model:
            t = [(c.lower() + c.upper(), False) for c in w if c.isalpha() or c == "'"]
            return [t or list(STAR)]
        out = [sinhala_tokens(p) for p in say.get(w.lower().strip("?!%"), [])]
        if is_sinhala(w):
            out.append(sinhala_tokens(w))
        elif re.search("[A-Za-z]", w):
            out.append(latin_to_sinhala_tokens(w))
        return out or [list(STAR)]

    for ln in lines:
        shown = split_words(ln.text)
        src = [w for w, _, _ in split_words(ln.source)]
        pairs = pair_words([w for w, _, _ in shown], src) if src else [""] * len(shown)
        win = None
        if ln.start is not None and ln.end is not None and ln.end > ln.start:
            win = (int((ln.start - pad) / FRAME), int((ln.end + pad) / FRAME))
        for (w, doubt, emph), s in zip(shown, pairs):
            var = tokens(w)
            if si_model and s and is_sinhala(s):
                var.insert(0, sinhala_tokens(s))
            elif not si_model and s and not re.search(r"[A-Za-z]", w):
                var = tokens(s) + var
            uniq = [v for i, v in enumerate(var) if v and v not in var[:i]] or [list(STAR)]
            words.append(Word(w, s, ln.id, doubt, emph, uniq, win))
    return words


def align_file(args: argparse.Namespace) -> dict:
    lines = read_review(args.text)
    if not lines:
        raise SystemExit(f"[align] no text found in {args.text}")
    if any(ln.source for ln in lines):
        odd = [ln.id for ln in lines if is_sinhala(ln.text)]
        if odd:
            print(f"[align] note: Sinhala letters in the EDIT text of line {odd}; they will be shown as typed", flush=True)
    audio = load_audio(args.audio)
    vocab = read_vocab(args.model)
    lp = None
    if args.emissions and args.emissions.exists() and not args.recompute:
        lp = np.load(args.emissions)
        if abs(len(lp) - len(audio) // HOP) > 5 or lp.shape[1] != max(vocab.values()) + 1:
            print("[align] saved emissions belong to other audio or another model; recomputing", flush=True)
            lp = None
    if lp is None:
        lp, blank = emissions(audio, args.model, args.threads)
        if args.emissions:
            np.save(args.emissions, lp)
    else:
        cfg = Path(args.model) / "config.json"
        blank = json.loads(cfg.read_text(encoding="utf-8")).get("pad_token_id") if cfg.exists() else None
        if blank is None:
            blank = next((vocab[k] for k in ("[PAD]", "<pad>") if k in vocab), 0)
    lex = json.loads(args.lexicon.read_text(encoding="utf-8")) if args.lexicon else {}
    al = Aligner(lp, vocab, int(blank))
    words = build_words(lines, lex, any(is_sinhala(k) for k in vocab), args.line_slack)
    for w in words:
        w.variants = [al.usable(v) for v in w.variants]
    path = al.align(words)
    ons = Onsets(audio)
    dur = len(audio) / SR

    raw = [(p[0][1] * FRAME, p[-1][2] * FRAME + FRAME) for p in path]
    starts: list[float] = []
    for i, (s, _) in enumerate(raw):
        lo = raw[i - 1][1] - FRAME if i else 0.0
        hiss = bool(set(words[i].variants[words[i].pick][0][0]) & set("\u0dc3\u0dc1\u0dc2\u0dc6sfSF"))
        t = s if args.no_refine else ons.start(s, max(lo, starts[-1] + 0.04 if starts else 0.0), hiss)
        starts.append(max(t, starts[-1] + 0.02) if starts else t)
    out = []
    for i, w in enumerate(words):
        nxt = starts[i + 1] if i + 1 < len(words) else dur
        end = min(nxt, raw[i][1]) if args.no_refine else ons.end(min(raw[i][1], nxt), nxt)
        conf = float(np.mean([p for *_, p in path[i]]))
        if w.variants[w.pick] == STAR:  # nothing to match against, such as "100%": timed only by its neighbours
            conf = min(conf, 0.3)
        row = {"id": i, "si": w.source, "text": w.text, "start": round(starts[i], 3), "end": round(max(end, starts[i] + 0.02), 3),
               "confidence": round(conf * (0.5 if w.doubt else 1.0), 3), "emphasis": w.emphasis, "line": w.line}
        if w.doubt:
            row["doubtful"] = True
        out.append(row)
    for a, b, heard in al.uncovered(path):
        print(f"[align] speech without text at {a:.1f}-{b:.1f} s, sounds like: {heard}", flush=True)
    return {"status": args.status, "words": out}


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--audio", type=Path, required=True)
    p.add_argument("--text", type=Path, required=True, help="Edited review file, or plain text with one phrase per line.")
    p.add_argument("--model", required=True, help="Any Hugging Face CTC speech model (id or folder) for the spoken language.")
    p.add_argument("--lexicon", type=Path, help='JSON with {"pronounce": {"workout": ["<spelling in the model\'s script>"]}}')
    p.add_argument("--out", type=Path, default=Path("work/words.json"))
    p.add_argument("--status", choices=("provisional", "approved"), default="provisional",
                   help="Use approved only after the person has checked the text.")
    p.add_argument("--emissions", type=Path, help="Cache file (.npy) for the model output; makes re-runs take seconds.")
    p.add_argument("--recompute", action="store_true")
    p.add_argument("--line-slack", type=float, default=1.0, help="Seconds a line may move from its written time.")
    p.add_argument("--no-refine", action="store_true", help="Keep raw CTC times, without moving them to audible onsets.")
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--force", action="store_true", help="Allow --out to replace a file that is not a words.json.")
    args = p.parse_args()
    if args.out.exists() and not args.force:
        old = args.out.read_bytes()[:200].lstrip()
        if args.out.resolve() == args.text.resolve() or (old and not old.startswith(b'{"status"') and b'"status"' not in old):
            raise SystemExit(f"[align] {args.out} is not a words.json; not replaced. Choose another --out, or pass --force.")
    data = align_file(args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    low = [w for w in data["words"] if w["confidence"] < 0.5]
    print(f"[align] {len(data['words'])} words -> {args.out} ({data['status']})")
    if low:
        print("[align] check these (low confidence): " + ", ".join(f"{w['text']}@{w['start']:.1f}s" for w in low))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
