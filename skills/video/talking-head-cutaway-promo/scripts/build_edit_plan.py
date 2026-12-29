#!/usr/bin/env python3
"""Turn word timings into edit_plan.json for the subtitles-fx mode.

    python build_edit_plan.py --words work/words.json --notes work/edit_notes.json \
        --public remotion/public --out remotion/public/edit_plan.json

Standard library only, no randomness: the same input always gives the same bytes.
Everything specific to one video lives in edit_notes.json. All keys are optional:

{
  "video": {"src": "media/speaker.mp4", "durationInFrames": 900, "fps": 30, "width": 1080, "height": 1920},
                                                     add "freezeUntil": 9 to hold frame 9 over a bad opening
  "theme": {"base": "#FFFFFF", "accent": "#FFD60A", "accent2": "#FF2BD6"},
  "safe": {"top": 200, "bottom": 380, "left": 70, "right": 120},
  "face_box": {"x": 300, "y": 200, "w": 500, "h": 600},
  "avoid": [{"x": 480, "y": 1130, "w": 160, "h": 60}],   things in the footage captions must not cover (a logo),
                                                     in footage pixels; the caption layout keeps clear of them
  "cuts": [120, {"frame": 300, "transition": "whip", "direction": "left", "durationInFrames": 10},
           {"frame": 420, "transition": "none"}],
  "hidden_regions": [{"startFrame": 500, "endFrame": 560, "hideBelowY": 1700},
                     {"startFrame": 400, "endFrame": 560, "x": 1070, "y": 0, "w": 10, "h": 285}],
                                                     unwanted graphics in the footage: everything below a row, or a box
  "words": {"12": {"emphasis": 2, "style": "slam", "anchor": "lower", "break_before": true, "join_next": false}},
  "behind": [34, {"word": 51, "endFrame": 660}],     words shown behind the speaker; each needs a matte. The word
                                                     stays until endFrame (or behind_hold) while the next words
                                                     play in front of the speaker
  "mattes": [{"startFrame": 600, "endFrame": 660, "src": "media/matte_600_660.webm"}],
  "camera": [{"startFrame": 0, "endFrame": 60, "type": "hold", ...}],   replaces the automatic camera in that shot
  "impacts": [{"frame": 90, "strength": 0.5}],       added to the automatic ones
  "sfx": {"files": {"slam": ["sfx/hit.wav"]}, "gain_db": {"slam": -8}, "add": [{"frame": 5, "file": "...", "gainDb": -12}]},
  "words" may also hold "endFrame" for the last word of a phrase, to clear it at a cut, for example.
  "safe_bottom": [{"startFrame": 500, "endFrame": 560, "bottom": 320, "anchor": "lower"}],
                                                     caption limit for phrases in this range; anchor is optional
  "scenes": [{"kind": "fire", "startFrame": 300, "endFrame": 350, "beats": [31, 33], "labels": ["words he says"]}],
                                                     full-frame animated background behind the cut-out speaker. Needs a
                                                     full-body matte media/full_<start>.webm; beats are word ids
  "glass_sweat": [{"startFrame": 90, "endFrame": 140}],  drops running down the picture, in front of everything but captions
  "graphics": [{"kind": "flame", "word": 12, "beats": [12, 15], "endFrame": 300, "side": "left", "y": 480,
                "labels": ["words he says"], "layer": "front", "size": 280}],
                                                     a checklist also takes "layout": grid, column or row;
                                                     small drawings beside the head. "word" starts it, "beats" are word
                                                     ids too (one before the start means that step is already done);
                                                     only kind, word and endFrame are required. Placed in the
                                                     widest free strip beside the head (--face makes that exact)
  "disable": ["push", {"effect": "sfx", "startFrame": 0, "endFrame": 90}],
  "settings": {"min_big_gap": 90}
}

Key words come from emphasis 2 in words.json; two of them side by side ("water weight")
stay together as one big moment. Only when words.json has no emphasis at all are key
words picked automatically. An optional "line" number per word keeps spoken lines apart.
Text may be in any script. An optional "latin" spelling per word keeps grouping and styles unchanged when
the shown script changes.

"disable" accepts: punch, push, reframe, impacts, transitions, sfx, behind, auto_emphasis,
and any big style name. The zoom that hides burned-in graphics cannot be disabled.
Use --explain to see why each decision was made.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

BIG_STYLES = ("slam", "stack", "sweep", "cascade", "behind")
STYLES = ("pop",) + BIG_STYLES
ANCHORS = ("chest", "lower", "top")
WIDE_SCRIPTS = {"SINHALA", "TAMIL", "DEVANAGARI", "BENGALI", "TELUGU", "KANNADA", "MALAYALAM", "CJK", "HIRAGANA", "KATAKANA", "HANGUL"}
SCENES = ("fire", "heatice", "water", "research", "battery", "habits")
GRAPHICS = ("sweat", "flame", "splash", "paper", "scale", "battery", "checklist")
# Height of a graphic as a share of its width. Only the checklist has layouts.
LAYOUTS = {"grid": 1.0, "column": 4.27, "row": 0.25}
# Moments of a graphic that make a sound: (number of the beat, frames after it).
GRAPHIC_HITS = {"paper": [(0, 5), (2, 4)], "scale": [(0, 5)]}
TRANSITIONS = ("whip", "zoomblur", "rgbsplit", "flash")
EFFECTS = {"punch", "push", "reframe", "impacts", "transitions", "sfx", "behind", "auto_emphasis"} | set(BIG_STYLES)
NOTE_KEYS = {
    "video", "theme", "safe", "face_box", "avoid", "cuts", "hidden_regions", "words", "behind",
    "mattes", "camera", "impacts", "sfx", "safe_bottom", "graphics", "scenes", "glass_sweat", "disable", "settings", "comment",
}

# All distances are frames at the video's fps unless the name says otherwise.
SETTINGS = {
    # phrases
    "max_words": 3,           # a pair like "water weight" counts as one
    "max_chars": 20,          # per phrase, spaces included
    "min_phrase": 8,          # anything shorter reads as a flash
    "full_phrase": 12,        # entry and exit both play in full from this length
    "min_word_visible": 11,   # the last word of a phrase: 10 clear frames and a 1-frame exit
    "max_delay": 2,           # the next phrase may start this late to give it that time
    "min_hero_visible": 14,   # a key word needs longer: it is big and has to settle
    "pause_break": 10,        # a pause this long always starts a new phrase
    "close_gap": 14,          # gaps up to this are closed so captions do not blink
    "linger": 7,              # how long a phrase stays before a longer silence
    "max_hold": 45,           # longest time a phrase stays after its last word starts
    # big treatments
    "min_behind": 15,         # a word behind the speaker needs this long to be read
    "behind_hold": 24,        # and normally stays this long
    "min_hero_gap": 60,       # between key words marked in words.json; the weaker one becomes an accent
    "min_big_gap": 90,        # around key words picked automatically
    "max_big_gap": 165,       # a longer stretch gets an automatic key word
    # camera
    "origin_y": None,         # height the zoom grows from, in percent; None = middle of the face.
                              # Lower on the body keeps a chest logo still and leaves captions more room
    "punch_step": 0.09,
    "reframe_scale": 1.06,    # every other shot is slightly tighter
    "max_scale": 1.17,        # hidden regions may go higher
    "behind_scale": 1.03,     # limit while a word stands above the head, or it leaves the frame
    "push_per_frame": 0.0004,
    "push_max": 0.05,
    "calm": 75,               # stretches this long get a slow push
    "punch_hold": 40,
    "release": 16,
    "hide_margin_px": 24,     # extra room so shake cannot reveal a hidden region
    "hide_margin_side_px": 14,  # the same for a region at the left or right edge
    "hide_settle": 4,         # full zoom is reached this long before the region
    "hide_snap": 45,          # a cut this close before the region starts the hold
    # accents
    "land": {"slam": 0, "stack": 0, "cascade": 0, "sweep": 0, "behind": 1},  # hit, counted from the word's start
    "slam_lead": 2,           # a slam may fly in this long before its word
    "impact_strength": {"slam": 0.8, "behind": 0.6, "stack": 0.4},
    "transition_ratio": 0.6,  # share of cuts that get an effect
    "transition_gap": 90,
    "transition_frames": {"whip": 10, "zoomblur": 10, "rgbsplit": 8, "flash": 6},
    "transition_order": list(TRANSITIONS),
    "sfx_gap": 8,
    # drawings beside the head
    "graphic_delay": 8,       # wait this long when the starting word is a key word, so they do not compete
    "graphic_size": 300,
    "graphic_min_size": 150,
    "graphic_y": 500,
    "graphic_edge": 10,       # clear space to the screen edge
    "graphic_gap": 6,         # and to the head
    "graphic_quieter_db": 4,
}

# Which sounds fit which moment. File names in public/sfx are matched by these
# fragments; the first group with a match is used, and its files take turns.
SFX_NAMES = {
    "slam": [["impact", "hit"], ["slam", "punch", "thud"]],
    "behind": [["boom"], ["whoosh_heavy", "whoosh_deep"], ["sub"]],
    "stack": [["pop_tight"], ["pop"], ["click"]],
    "cascade": [["cascade", "type"], ["tick"], ["click"]],
    "sweep": [["swipe", "sweep"], ["whoosh"]],
    "whip": [["whip", "whoosh_fast"], ["whoosh"]],
    "zoomblur": [["zoom", "whoosh_heavy", "whoosh_deep"], ["whoosh"]],
    "rgbsplit": [["glitch", "digital", "static"]],
    "flash": [["flash", "shutter"]],
    "scene_fire": [["whoosh_heavy"], ["whoosh"]],
    "scene_heatice": [["riser"], ["whoosh"]],
    "scene_water": [["whoosh_heavy"], ["whoosh"]],
    "scene_research": [["whoosh_fast"], ["whoosh"]],
    "scene_battery": [["glitch"], ["whoosh"]],
    "scene_habits": [["whoosh_fast"], ["whoosh"]],
    "sweat": [["pop_soft"], ["pop"]],
    "flame": [["whoosh_soft"], ["whoosh"]],
    "splash": [["pop_soft"], ["pop"]],
    "paper": [["swipe"], ["whoosh"]],
    "scale": [["click"], ["tick"]],
    "battery": [["tick"], ["click"]],
    "checklist": [["click"], ["tick"]],
}
# Used only when public/sfx/manifest.json does not suggest a gain.
SFX_GAIN = {
    "slam": -10, "behind": -14, "stack": -14, "cascade": -15, "sweep": -16,
    "whip": -14, "zoomblur": -15, "rgbsplit": -16, "flash": -12,
    **{kind: -14 for kind in GRAPHICS},
    **{f"scene_{kind}": -15 for kind in SCENES},
}
SFX_PRIORITY = {"slam": 5, "behind": 5, "whip": 4, "zoomblur": 4, "rgbsplit": 3, "flash": 3,
                "sweep": 2, "stack": 2, "cascade": 1, **{kind: 0 for kind in GRAPHICS}, **{f"scene_{kind}": 4 for kind in SCENES}}


class PlanError(Exception):
    pass


def info(message: str) -> None:
    print(f"[plan] {message}")


def warn(message: str) -> None:
    print(f"[plan] WARNING: {message}", file=sys.stderr)


def load_json(path: Path, what: str) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise PlanError(f"{what} not found: {path}")
    except json.JSONDecodeError as err:
        raise PlanError(f"{what} is not valid JSON ({path}, line {err.lineno}: {err.msg})")
    if not isinstance(data, dict):
        raise PlanError(f"{what} must contain a JSON object: {path}")
    return data


def deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in extra.items():
        out[key] = {**out[key], **value} if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


# ---------------------------------------------------------------- inputs


def probe(path: Path, ffprobe: str, entry: str) -> float | None:
    """One number from ffprobe, or None."""
    exe = str(Path(ffprobe).resolve()) if Path(ffprobe).is_file() else ffprobe
    try:
        return float(subprocess.check_output(
            [exe, "-v", "error", "-select_streams", "v:0", "-show_entries", entry, "-of", "default=nw=1:nk=1", str(path)],
            text=True, stderr=subprocess.DEVNULL).strip())
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None


class Notes:
    """edit_notes.json, checked and with defaults filled in."""

    def __init__(self, raw: dict):
        unknown = sorted(set(raw) - NOTE_KEYS)
        if unknown:
            raise PlanError(f"edit_notes.json has unknown keys: {', '.join(unknown)}. Known: {', '.join(sorted(NOTE_KEYS))}")
        extra = raw.get("settings", {})
        bad = sorted(set(extra) - set(SETTINGS))
        if bad:
            raise PlanError(f"edit_notes.json settings has unknown names: {', '.join(bad)}")
        self.s = deep_merge(SETTINGS, extra)
        self.raw = raw
        self.cuts = []
        for item in raw.get("cuts", []):
            cut = {"frame": item} if isinstance(item, int) else dict(item)
            kind = cut.get("transition")
            if not isinstance(cut.get("frame"), int):
                raise PlanError(f"cut without a whole-number frame: {item}")
            if kind not in (None, "none") + TRANSITIONS:
                raise PlanError(f"cut {cut['frame']}: unknown transition '{kind}'. Use one of: none, {', '.join(TRANSITIONS)}")
            self.cuts.append(cut)
        self.cuts.sort(key=lambda c: c["frame"])
        self.hidden = sorted((dict(r) for r in raw.get("hidden_regions", [])), key=lambda r: r["startFrame"])
        for r in self.hidden:
            if not {"startFrame", "endFrame"} <= r.keys() or not ("hideBelowY" in r or {"x", "y", "w", "h"} <= r.keys()):
                raise PlanError(f"hidden region needs startFrame, endFrame and either hideBelowY or x, y, w, h: {r}")
        self.words = {str(k): v for k, v in raw.get("words", {}).items()}
        known = {"emphasis", "style", "anchor", "break_before", "join_next", "endFrame"}
        for k, v in self.words.items():
            if unknown := sorted(set(v) - known):
                raise PlanError(f"edit_notes words {k}: unknown key {', '.join(unknown)}. Known: {', '.join(sorted(known))}")
        for wid, note in self.words.items():
            if note.get("style") not in (None,) + STYLES:
                raise PlanError(f"word {wid}: unknown style '{note['style']}'. Use one of: {', '.join(STYLES)}")
            if note.get("anchor") not in (None,) + ANCHORS:
                raise PlanError(f"word {wid}: unknown anchor '{note['anchor']}'. Use one of: {', '.join(ANCHORS)}")
            if note.get("emphasis") not in (None, 0, 1, 2):
                raise PlanError(f"word {wid}: emphasis must be 0, 1 or 2")
        self.behind = {}
        for item in raw.get("behind", []):
            entry = dict(item) if isinstance(item, dict) else {"word": item}
            if "word" not in entry or entry.keys() - {"word", "endFrame"}:
                raise PlanError(f"behind: use a word id or {{\"word\": id, \"endFrame\": frame}}, not {item}")
            self.behind[str(entry["word"])] = entry
        for wid, note in self.words.items():
            if note.get("style") == "behind":
                self.behind.setdefault(wid, {"word": wid})
        for box in raw.get("avoid", []):
            if not isinstance(box, dict) or box.keys() != {"x", "y", "w", "h"}:
                raise PlanError(f"avoid: each box needs x, y, w and h: {box}")
        self.disabled = []
        for item in raw.get("disable", []):
            entry = {"effect": item} if isinstance(item, str) else dict(item)
            if entry.get("effect") not in EFFECTS:
                raise PlanError(f"disable: unknown effect '{entry.get('effect')}'. Known: {', '.join(sorted(EFFECTS))}")
            self.disabled.append(entry)

    def off(self, effect: str, frame: int = -1) -> bool:
        for d in self.disabled:
            if d["effect"] == effect:
                if "startFrame" not in d and "endFrame" not in d:
                    return True
                if d.get("startFrame", 0) <= frame < d.get("endFrame", 10**9):
                    return True
        return False


def read_words(data: dict, notes: Notes, fps: int, duration: int) -> list[dict]:
    items = data.get("words")
    if not items:
        raise PlanError("words.json has no words")
    if data.get("status") != "approved":
        warn("words.json is not marked approved: the text may still change")
    known = {str(w.get("id")) for w in items}
    missing = sorted((set(notes.words) | set(notes.behind)) - known, key=lambda v: (len(v), v))
    if missing:
        raise PlanError(f"edit_notes.json refers to word ids that do not exist: {', '.join(missing)}")
    if len(known) != len(items):
        raise PlanError("words.json has missing or repeated word ids")
    words, prev = [], -1
    for w in items:
        wid = str(w["id"])
        text = w.get("text")
        if not isinstance(text, str) or not text.strip():
            raise PlanError(f"word {wid} has no text")
        if not 0 <= w["start"] <= w["end"]:
            raise PlanError(f"word {wid} '{text}': end {w['end']} is before start {w['start']}")
        start = round(w["start"] * fps)
        if start < prev:
            raise PlanError(f"word {wid} '{text}' starts before the word in front of it")
        if start >= duration:
            raise PlanError(f"word {wid} '{text}' starts at frame {start}, after the video ends ({duration})")
        prev = start
        note = notes.words.get(wid, {})
        emphasis = note.get("emphasis", 2 if wid in notes.behind or note.get("style") in BIG_STYLES else w.get("emphasis", 0))
        words.append({
            "id": wid, "text": text, "start": start,
            "end": min(max(round(w["end"] * fps), start + 1), duration),
            "emphasis": int(emphasis), "note": note,
            "line": w.get("line"), "latin": w.get("latin") or w.get("singlish"),
            "behind": False, "until": 0,
            "forced": wid in notes.behind or note.get("emphasis") == 2 or note.get("style") in BIG_STYLES,
        })
    slow = [w for w in words if w["end"] - w["start"] > 2 * fps]
    if slow:
        warn("words longer than 2 s, check their timing: " + ", ".join(f"{w['id']} '{w['text']}'" for w in slow))
    # Overlapping words: the later word wins, so an early one ends where the next begins.
    for a, b in zip(words, words[1:]):
        if a["end"] > b["start"] > a["start"]:
            a["end"] = b["start"]
    return words


# ---------------------------------------------------------------- phrases


def graphemes(text: str) -> list[str]:
    """Letters as a reader sees them. Vowel signs belong to their letter, and joined
    letters (as in Sinhala or Devanagari) count as one."""
    out: list[str] = []
    for ch in text:
        joined = out and (unicodedata.category(ch) in ("Mn", "Mc", "Me") or ch in "\u200c\u200d" or out[-1].endswith("\u200d"))
        if joined:
            out[-1] += ch
        else:
            out.append(ch)
    return out


def size_of(text: str) -> float:
    """Length in Latin letters. A letter with its vowel sign in another script is wider and holds more sound."""
    return sum(1.0 if g[0].isascii() or not unicodedata.name(g[0], "").split(" ")[0] in WIDE_SCRIPTS else 1.6 for g in graphemes(text))


def letters(w: dict) -> int:
    """Size of a word without punctuation. Uses "latin" when words.json has it, so that
    grouping and styles stay the same whichever script is shown."""
    return round(size_of("".join(g for g in graphemes(w.get("latin") or w["text"]) if g[0].isalnum())))


def plain_words(text: str) -> list[str]:
    """Words without punctuation, for comparing labels with speech in any script."""
    clean = "".join(ch if unicodedata.category(ch)[0] in "LMN" or ch in "\u200c\u200d" else " " for ch in unicodedata.normalize("NFC", text))
    return clean.lower().split()


def ends_sentence(text: str) -> bool:
    return bool(re.search(r"[.!?…][\"')\]]*$", text.strip()))


def ends_clause(text: str) -> bool:
    return bool(re.search(r"[,;:–—-][\"')\]]*$", text.strip()))


def set_behind(words: list[dict], notes: Notes, mattes: list[dict], duration: int) -> list[dict]:
    """Mark the words that go behind the speaker. Returns the ranges that still need a matte."""
    s, wanted = notes.s, []
    for w in words:
        entry = notes.behind.get(w["id"])
        if not entry or notes.off("behind", w["start"]):
            continue
        end = min(entry.get("endFrame", w["start"] + s["behind_hold"]), duration)
        matte = covering(mattes, w["start"], end) or next((m for m in mattes if m["startFrame"] <= w["start"] < m["endFrame"]), None)
        if matte and "endFrame" not in entry:
            end = min(end, matte["endFrame"])
        if not matte or matte["endFrame"] < end:
            wanted.append({"startFrame": w["start"], "endFrame": end, "word": w["text"]})
        elif end - w["start"] < s["min_behind"]:
            warn(f"'{w['text']}' would be behind the speaker for only {end - w['start']} frames (minimum {s['min_behind']}); using another style")
        else:
            w["behind"], w["until"] = True, end
    return wanted


def phrase_end(words: list[dict], i: int, j: int, s: dict, duration: int) -> int:
    """First frame on which words[i:j] is no longer visible."""
    if words[i]["behind"]:
        return words[i]["until"]
    if "endFrame" in words[j - 1]["note"]:
        return max(words[j - 1]["start"] + 1, min(words[j - 1]["note"]["endFrame"], duration))
    last = words[j - 1]["end"]
    # A word behind the speaker is on another layer, so it does not push this phrase out.
    following = next((w["start"] for w in words[j:] if not w["behind"]), duration)
    cap = max(words[j - 1]["start"] + s["max_hold"], words[i]["start"] + s["min_phrase"])
    if following - last <= s["close_gap"] and following <= cap:
        return following
    chars = sum(letters(w) for w in words[i:j])
    wanted = max(last + s["linger"], words[i]["start"] + reading_frames(chars))
    return min(wanted, following, cap)


def reading_frames(chars: int) -> int:
    return max(12, 6 + round(chars * 0.9))


def is_pair(a: dict, b: dict, s: dict) -> bool:
    """Two key words spoken as one, like 'water weight'."""
    return (a["emphasis"] == b["emphasis"] == 2 and not breaks_line(a, b) and not a["behind"] and not b["behind"]
            and b["start"] - a["end"] < s["pause_break"] and not b["note"].get("break_before"))


def breaks_line(a: dict, b: dict) -> bool:
    return ends_sentence(a["text"]) or a["line"] != b["line"]


def group_cost(words: list[dict], i: int, j: int, s: dict, cuts: list[int], duration: int) -> float:
    group = words[i:j]
    n = j - i
    end = phrase_end(words, i, j, s, duration)
    length = end - group[0]["start"]
    chars = sum(letters(w) for w in group)
    cost = 0.0
    if length < s["min_phrase"]:
        cost += 100 + 10 * (s["min_phrase"] - length)
    cost += 2.5 * max(0, s["full_phrase"] - length)
    if n > 1 and any(w["behind"] for w in group):
        cost += 1000  # a word behind the speaker always stands alone
    need = reading_frames(chars)
    if length < need:
        cost += 8 * (need - length) / need
    # Speech can run on without a pause, so the next phrase may wait a moment.
    cost += 4 * max(0, s["min_word_visible"] - s["max_delay"] - (end - group[-1]["start"]))
    cost += 0.5 * max(0, s["min_word_visible"] - (end - group[-1]["start"]))
    width = sum(size_of(w["latin"] or w["text"]) for w in group) + n - 1
    if n > 1:
        cost += 3 * max(0, width - s["max_chars"])
    # Key words next to each other form one unit, so count the end of every run.
    heroes = [k for k, w in enumerate(group) if w["emphasis"] == 2 and (k + 1 == n or group[k + 1]["emphasis"] != 2)]
    if j < len(words) and is_pair(group[-1], words[j], s):
        cost += 60
    for k in heroes:
        cost += 0.5 * max(0, s["min_hero_visible"] - (end - group[k]["start"]))
    n -= sum(is_pair(a, b, s) for a, b in zip(group, group[1:]))
    if n > s["max_words"] + 1:
        cost += 1000
    elif n > s["max_words"]:
        cost += 4  # one word more is allowed when the last word would be lost otherwise
    if n == 1:
        cost += 0.5 if heroes else 2 + (3 if chars <= 3 else 0)
    elif n == 3:
        cost += 0.4
    elif n > 3:
        cost += 1.5 * (n - 3)
    if len(heroes) > 1:
        cost += 5 * (len(heroes) - 1)
    elif heroes and heroes[0] != j - i - 1:
        cost += 0.6
    for a, b in zip(group, group[1:]):
        gap = b["start"] - a["end"]
        if a["note"].get("join_next"):
            continue
        if b["note"].get("break_before"):
            cost += 1000
        if breaks_line(a, b):
            cost += 40
        elif ends_clause(a["text"]):
            cost += 5
        cost += 60 if gap >= s["pause_break"] else 0.25 * max(0, gap)
        if any(a["start"] < c <= b["start"] for c in cuts):
            cost += 1.5
    if j < len(words) and words[j - 1]["note"].get("join_next"):
        cost += 1000
    return cost


def group_words(words: list[dict], s: dict, cuts: list[int], duration: int) -> list[tuple[int, int]]:
    """Best split into short phrases, found by dynamic programming."""
    n = len(words)
    best: list[tuple[float, int]] = [(0.0, 0)] + [(float("inf"), 0)] * n
    for j in range(1, n + 1):
        for i in range(max(0, j - s["max_words"] - 2), j):
            total = best[i][0] + 1.0 + group_cost(words, i, j, s, cuts, duration)
            if total < best[j][0] - 1e-9:
                best[j] = (total, i)
    groups, j = [], n
    while j:
        i = best[j][1]
        groups.append((i, j))
        j = i
    return groups[::-1]


def make_phrases(words: list[dict], notes: Notes, cuts: list[int], duration: int) -> list[dict]:
    phrases = []
    for i, j in group_words(words, notes.s, cuts, duration):
        end = phrase_end(words, i, j, notes.s, duration)
        phrases.append({"start": words[i]["start"], "end": end, "words": words[i:j],
                        "style": "pop", "hero": None, "why": ""})
    front = [p for p in phrases if not p["words"][0]["behind"]]
    for p, following in zip(front, front[1:]):
        lack = notes.s["min_word_visible"] - (p["end"] - p["words"][-1]["start"])
        if lack <= 0 or following["start"] > p["end"] or "endFrame" in p["words"][-1]["note"]:
            continue
        first, rest = following["words"][0], following["words"][1:]
        room = (rest[0]["start"] if rest else following["end"] - notes.s["min_word_visible"]) - first["start"]
        delay = min(lack, notes.s["max_delay"], max(0, room - 2 if rest else room))
        first["start"] += delay
        first["end"] = max(first["end"], first["start"] + 1)
        following["start"] += delay
        p["end"] += delay
    return phrases


# ---------------------------------------------------------------- key words and styles


def word_score(phrase: dict, k: int, following: int) -> float:
    w = phrase["words"][k]
    n = letters(w)
    score = min(n, 10) / 10 + min(w["end"] - w["start"], 24) / 48
    score += 2 * (w["emphasis"] == 1) + 4 * (w["emphasis"] == 2)
    score += 0.6 * any(ch.isdigit() for ch in w["text"])
    if k == len(phrase["words"]) - 1:
        score += 0.2 + (0.4 if following - w["end"] >= 8 or ends_sentence(w["text"]) else 0)
    return score if n >= 4 or w["emphasis"] or any(ch.isdigit() for ch in w["text"]) else -1


def choose_heroes(phrases: list[dict], notes: Notes, duration: int) -> list[dict]:
    """Decide which phrases get a big treatment. Returns the key words that had to become accents."""
    s = notes.s
    marked = any(w["emphasis"] for phrase in phrases for w in phrase["words"])
    picked: list[int] = []

    def scored(p: int) -> tuple[float, int]:
        following = phrases[p + 1]["start"] if p + 1 < len(phrases) else duration
        return max((word_score(phrases[p], k, following), -k) for k in range(len(phrases[p]["words"])))

    def clear(p: int, gap: int) -> bool:
        return all(abs(phrases[p]["start"] - phrases[q]["start"]) >= gap for q in picked)

    def take(p: int, k: int, why: str) -> None:
        words = phrases[p]["words"]
        while k and is_pair(words[k - 1], words[k], s):
            k -= 1  # a pair starts at its first word
        picked.append(p)
        phrases[p]["hero"], phrases[p]["why"] = k, why

    # 1. Words set by hand always win. 2. Emphasis 2, strongest first, spaced out.
    for p, phrase in enumerate(phrases):
        forced = [k for k, w in enumerate(phrase["words"]) if w["forced"]]
        if forced and phrase["words"][forced[0]]["note"].get("style") != "pop":
            take(p, forced[0], "set in edit_notes")
    for p in sorted(range(len(phrases)), key=lambda q: (-scored(q)[0], q)):
        phrase = phrases[p]
        best = scored(p)
        blocked = any(w["note"].get("style") == "pop" for w in phrase["words"])
        if phrase["words"][-best[1]]["emphasis"] == 2 and phrase["hero"] is None and not blocked and clear(p, s["min_hero_gap"]):
            take(p, -best[1], "emphasis 2")
    # 3. Long stretches without a key word get the best word available.
    if not marked and not notes.off("auto_emphasis"):
        tried: set[int] = set()
        while True:
            marks = [0] + sorted(phrases[q]["start"] for q in picked) + [duration]
            wide = [(b - a, a, b) for a, b in zip(marks, marks[1:]) if b - a > s["max_big_gap"]]
            options = []
            for _, a, b in wide:
                for p, phrase in enumerate(phrases):
                    note_block = any(w["note"].get("emphasis") in (0, 1) or w["note"].get("style") == "pop" for w in phrase["words"])
                    if p in tried or not a < phrase["start"] < b or not clear(p, s["min_big_gap"]) or note_block:
                        continue
                    score, k = scored(p)
                    room = min(phrase["start"] - a, b - phrase["start"], 130) / 130
                    if score > 0 and phrase["end"] - phrase["start"] >= 12:
                        options.append((score + room, -p, -k))
            if not options:
                break
            _, minus_p, k = max(options)
            tried.add(-minus_p)
            take(-minus_p, k, "auto: long stretch without a key word")
    lowered = []
    for phrase in phrases:
        unit: set[int] = set()
        if phrase["hero"] is not None:
            k = phrase["hero"]
            unit.add(k)
            while k + 1 < len(phrase["words"]) and is_pair(phrase["words"][k], phrase["words"][k + 1], s):
                k += 1
                unit.add(k)
        for k, w in enumerate(phrase["words"]):
            if k in unit:
                w["emphasis"] = 2
            elif w["emphasis"] == 2:
                w["emphasis"] = 1
                lowered.append(w)
    return lowered


def style_scores(phrase: dict) -> dict[str, float]:
    hero = phrase["words"][phrase["hero"]]
    n, size = len(phrase["words"]), letters(hero)
    length = phrase["end"] - phrase["start"]
    after = phrase["end"] - hero["start"]
    scores = {"slam": 3.0 + (1 if size <= 8 else 0) - (2 if size > 11 else 0)}
    pair = sum(w["emphasis"] == 2 for w in phrase["words"]) > 1
    if n >= 2 and length >= 16:
        scores["stack"] = 2.4 + (1.2 if n == 3 or pair else 0)
    if not pair and 4 <= size <= 12 and after >= 16:
        scores["cascade"] = 2.6 + (0.5 if n == 1 else 0)
    if after >= 12:
        scores["sweep"] = 2.5 + (0.6 if n >= 2 else 0)
    return scores


def choose_styles(phrases: list[dict], notes: Notes) -> None:
    big = [p for p in phrases if p["hero"] is not None]
    fixed: dict[int, str] = {}
    for i, phrase in enumerate(big):
        style = next((w["note"]["style"] for w in phrase["words"] if w["note"].get("style") in BIG_STYLES), None)
        if phrase["words"][0]["behind"]:
            style = "behind"
        elif style == "behind":
            style = None  # no matte, too short or disabled: set_behind has said so
        if style:
            fixed[i] = style
    used = {name: 0 for name in BIG_STYLES}
    recent: list[str] = []
    for i, phrase in enumerate(big):
        if i in fixed:
            style = fixed[i]
            if recent and recent[-1] == style:
                warn(f"'{style}' is set twice in a row in edit_notes (frame {phrase['start']})")
        else:
            scores = style_scores(phrase)
            banned = {recent[-1] if recent else None, fixed.get(i + 1)}
            options = []
            for order, (name, score) in enumerate(scores.items()):
                if name in banned or notes.off(name, phrase["start"]):
                    continue
                score -= 0.7 * used[name] + (0.8 if name in recent[-2:] else 0)
                options.append((score, -order, name))
            if options:
                style = max(options)[2]
            elif notes.off("slam", phrase["start"]) or "slam" in banned:
                # Nothing suitable is left, so the word stays an accented pop.
                phrase["words"][phrase["hero"]]["emphasis"] = 1
                phrase["hero"] = None
                continue
            else:
                style = "slam"
            low = min(used.values())
            if used[style] - low > 6:
                used = {k: v - low for k, v in used.items()}
        phrase["style"] = style
        used[style] += 1
        recent.append(style)


def lead_slams(phrases: list[dict], s: dict) -> None:
    """Let a slam that opens its phrase fly in just before its word, if the phrase in front can spare it."""
    for i, p in enumerate(phrases):
        if p["style"] != "slam" or p["hero"] != 0:
            continue
        start = p["start"] - s["slam_lead"]
        before = next((q for q in reversed(phrases[:i]) if q["style"] != "behind"), None)
        if start < 0 or before and start < before["end"] and (
                start - before["start"] < s["min_phrase"] or start - before["words"][-1]["start"] < s["min_word_visible"]):
            continue
        p["start"] = start
        if before:
            before["end"] = min(before["end"], start)


# ---------------------------------------------------------------- camera


def segment(a: int, b: int, kind: str, start: float, to: float, origin: tuple[float, float]) -> dict:
    return {"startFrame": a, "endFrame": b, "type": kind, "fromScale": round(start, 4),
            "toScale": round(to, 4), "originX": origin[0], "originY": origin[1]}


def calm_part(a: int, b: int, scale: float, origin: tuple[float, float], notes: Notes, limit: float = 9) -> tuple[list[dict], float]:
    """Fill a stretch with nothing going on. Returns the segments and the scale at its end."""
    s = notes.s
    if b <= a:
        return [], scale
    if b - a >= s["calm"] and not notes.off("push", a):
        to = min(scale + min((b - a) * s["push_per_frame"], s["push_max"]), max(min(s["max_scale"], limit), scale))
        if to - scale >= 0.01:
            return [segment(a, b, "push", scale, to, origin)], to
    if scale > 1:
        return [segment(a, b, "hold", scale, scale, origin)], scale
    return [], scale


def shot_camera(a: int, b: int, base: float, events: list[tuple[int, int]], origin, notes: Notes, above: list[int]) -> list[dict]:
    """Camera for one uncut shot. The scale only jumps at cuts, never inside a shot.
    `above` lists the events with a word over the head, which allow almost no zoom."""
    s = notes.s
    limit = s["behind_scale"] - 0.01 if above else 9
    out: list[dict] = []
    t, scale = a, base
    events = [e for e in events if b - e[0] >= 12 and not notes.off("punch", e[0])]
    if base > 1 and not notes.off("punch", a):
        # The shot opens with a small punch instead of a plain jump in size.
        # A key word right at the start folds into it.
        if events and events[0][0] - a < 15:
            events[0] = (a, events[0][1])
            scale = 1.0
        elif not events or events[0][0] - a > 60:
            t = min(a + 24, b)
            out.append(segment(a, t, "punch", 1.0, base, origin))
        # Otherwise a key word follows soon: open tight and keep the punch for it.
    events = [e for e in events if e[0] >= t]
    for i, (frame, until) in enumerate(events):
        if frame < t:
            continue
        part, scale = calm_part(t, frame, scale, origin, notes, limit)
        out += part
        to = min(max(scale, base) + s["punch_step"], s["behind_scale"] if frame in above else s["max_scale"])
        if frame in above:
            release = min(until, b)
            if b - release < s["release"] + 10:
                release = b  # too close to the cut to ease out
            out.append(segment(frame, release, "push", scale, max(to, scale), origin))
            t, scale = release, max(to, scale)
            if release < b:
                end = min(release + s["release"], events[i + 1][0] if i + 1 < len(events) else b)
                if end > release:
                    out.append(segment(release, end, "push", scale, base, origin))
                    t, scale = end, base
            continue
        if to - scale < 0.03:
            part_end = min(frame + s["release"], b)
            out.append(segment(frame, part_end, "push", scale, base, origin))
            t, scale = part_end, base
            continue
        following = events[i + 1][0] if i + 1 < len(events) else b
        release = max(frame + s["punch_hold"], until)
        if following - release < s["release"] + 10:
            # Not enough room to ease out calmly: stay in until the cut, or
            # leave just in time for the next punch.
            release = b if following == b else max(frame + 12, following - s["release"])
        release = min(release, following)
        out.append(segment(frame, release, "punch", scale, to, origin))
        t, scale = release, to
        if release < following:
            end = min(release + s["release"], following)
            out.append(segment(release, end, "push", to, base, origin))
            t, scale = end, base
    part, _ = calm_part(t, b, scale, origin, notes, limit)
    return out + part


def region_box(region: dict, width: int, height: int) -> tuple[float, float, float, float]:
    """Left, top, right, bottom of a hidden region."""
    if "hideBelowY" in region:
        return 0, region["hideBelowY"], width, height
    return region["x"], region["y"], region["x"] + region["w"], region["y"] + region["h"]


def hiding_scale(region: dict, origin_x: float, width: int, height: int, s: dict) -> float:
    """Smallest zoom from the top edge that pushes the region off the screen."""
    x0, y0, x1, y1 = region_box(region, width, height)
    pivot = origin_x / 100 * width
    side = s["hide_margin_side_px"]
    ways = []
    if y0 > 0:
        ways.append((height + s["hide_margin_px"]) / y0)
    if x0 > pivot:
        ways.append((width - pivot + side) / (x0 - pivot))
    if x1 < pivot:
        ways.append((pivot + side) / (pivot - x1))
    best = min(ways, default=99)
    if best > 1.35:
        raise PlanError(f"hidden region {region['startFrame']}-{region['endFrame']} cannot be hidden by zooming less than 1.35x")
    return int(best * 1000 + 1) / 1000  # rounded up, never short


def hidden_camera(a: int, b: int, regions: list[dict], events, origin_x: float, width: int, height: int, notes: Notes) -> list[dict]:
    """A shot that contains burned-in graphics: zoom from the top edge until they are gone."""
    s = notes.s
    origin = (origin_x, 0.0)
    needs = [(hiding_scale(r, origin_x, width, height, s), r) for r in regions]
    scale = max(n for n, _ in needs)
    peak = [r for n, r in needs if n > scale - 0.01]
    # Regions that need less are covered by never going below their zoom in this shot.
    floor = max((n for n, _ in needs if n <= scale - 0.01), default=1.0)
    first = max(a, min(r["startFrame"] for r in peak))
    last = min(b, max(r["endFrame"] for r in peak))
    full = a if first - a <= s["hide_snap"] else first - s["hide_settle"]
    out: list[dict] = []
    if full > a:
        hits = [f for f, _ in events if a <= f <= full - 14]
        if hits and scale - floor <= 0.16 and not notes.off("punch", hits[-1]):
            part, before = calm_part(a, hits[-1], floor, origin, notes)
            before = min(before, scale)
            part = [{**c, "toScale": min(c["toScale"], scale)} for c in part]
            out += part + [segment(hits[-1], full, "punch", before, scale, origin)]
        else:
            start = max(a, full - 130)
            if floor > 1 and start > a:
                out.append(segment(a, start, "hold", floor, floor, origin))
            out.append(segment(start, full, "push", floor, scale, origin))
    if b - last <= 30:
        out.append(segment(full, b, "hold", scale, scale, origin))
    else:
        out.append(segment(full, last, "hold", scale, scale, origin))
        ease_out = min(last + 24, b)
        out.append(segment(last, ease_out, "push", scale, floor, origin))
        out += calm_part(ease_out, b, floor, origin, notes)[0]
    return out


def build_camera(phrases: list[dict], notes: Notes, face: dict, width: int, height: int, duration: int) -> list[dict]:
    s = notes.s
    origin = (round((face["x"] + face["w"] / 2) / width * 100, 2), round((face["y"] + face["h"] / 2) / height * 100, 2))
    if s["origin_y"] is not None:
        origin = (origin[0], s["origin_y"])
    events = [(p["words"][p["hero"]]["start"], p["end"]) for p in phrases if p["style"] in ("slam", "stack", "behind")]
    manual = sorted((dict(c) for c in notes.raw.get("camera", [])), key=lambda c: c["startFrame"])
    edges = [0] + [c["frame"] for c in notes.cuts if 0 < c["frame"] < duration] + [duration]
    out: list[dict] = []
    tight = False
    for a, b in zip(edges, edges[1:]):
        regions = [r for r in notes.hidden if r["startFrame"] < b and r["endFrame"] > a]
        inside = [e for e in events if a <= e[0] < b]
        own = [c for c in manual if a <= c["startFrame"] < b]
        if own:
            out += own
            tight = own[-1]["toScale"] > 1.02
        elif regions:
            out += hidden_camera(a, b, regions, inside, origin[0], width, height, notes)
            tight = True
        else:
            # Alternate wide and tight so consecutive shots never match in size.
            above = [p["start"] for p in phrases if p["style"] == "behind" and a <= p["start"] < b]
            tight = not above and not tight and a > 0 and b - a >= 40 and not notes.off("reframe", a)
            out += shot_camera(a, b, s["reframe_scale"] if tight else 1.0, inside, origin, notes, above)
    return out


# ---------------------------------------------------------------- impacts, transitions, sound


def build_impacts(phrases: list[dict], notes: Notes, duration: int) -> list[dict]:
    s = notes.s
    out = []
    for p in phrases:
        strength = s["impact_strength"].get(p["style"])
        if not strength:
            continue
        frame = p["words"][p["hero"]]["start"] + s["land"].get(p["style"], 0)
        if frame >= duration or notes.off("impacts", frame):
            continue
        if any(r["startFrame"] - 10 <= frame < r["endFrame"] for r in notes.hidden):
            strength *= 0.5
        if not out or frame - out[-1]["frame"] >= 20:
            out.append({"frame": frame, "strength": round(strength, 3)})
    extra = [{"frame": i["frame"], "strength": i["strength"]} for i in notes.raw.get("impacts", [])]
    return sorted(out + extra, key=lambda i: i["frame"])


def build_transitions(words: list[dict], phrases: list[dict], notes: Notes, duration: int) -> list[dict]:
    s = notes.s
    heroes = [p["words"][p["hero"]]["start"] for p in phrases if p["hero"] is not None]
    chosen: dict[int, dict] = {}
    auto = []
    for cut in notes.cuts:
        frame = cut["frame"]
        if cut.get("transition") == "none" or notes.off("transitions", frame):
            continue
        if cut.get("transition"):
            chosen[frame] = cut
            continue
        near = min((abs(frame - h) for h in heroes), default=999)
        if near < 10 or frame < 15 or frame > duration - 15:
            continue
        silence = min((w["start"] for w in words if w["start"] >= frame), default=duration) \
            - max((w["end"] for w in words if w["end"] <= frame), default=0)
        sentence = any(ends_sentence(w["text"]) for w in words if 0 <= frame - w["end"] < 20)
        auto.append((min(silence, 30) / 30 + 0.5 * sentence, -frame, cut))
    budget = max(1, round(len(notes.cuts) * s["transition_ratio"])) if notes.cuts else 0
    for _, _, cut in sorted(auto, key=lambda v: (-v[0], -v[1])):
        if len(chosen) >= budget:
            break
        if all(abs(cut["frame"] - other) >= s["transition_gap"] for other in chosen):
            chosen[cut["frame"]] = cut
    out, counts, whips = [], {t: 0 for t in s["transition_order"]}, 0
    ordered = sorted(chosen)
    for i, frame in enumerate(ordered):
        cut = chosen[frame]
        kind = cut.get("transition")
        if not kind:
            banned = {out[-1]["type"] if out else None,
                      chosen[ordered[i + 1]].get("transition") if i + 1 < len(ordered) else None}
            options = [t for t in s["transition_order"] if t not in banned] or s["transition_order"]
            kind = min(options, key=lambda t: (counts[t], s["transition_order"].index(t)))
        counts[kind] = counts.get(kind, 0) + 1
        item = {"frame": frame, "type": kind,
                "durationInFrames": cut.get("durationInFrames", s["transition_frames"][kind])}
        if kind == "whip":
            item["direction"] = cut.get("direction", ("left", "right")[whips % 2])
            whips += 1
        elif cut.get("direction"):
            item["direction"] = cut["direction"]
        out.append(item)
    return out


def sound_library(public: Path | None) -> dict[str, dict]:
    """Files in public/sfx, with what manifest.json says about each."""
    folder = public / "sfx" if public else None
    if not folder or not folder.is_dir():
        return {}
    listed = load_json(folder / "manifest.json", "sound manifest").get("files", {}) if (folder / "manifest.json").is_file() else {}
    names = sorted(p.name for p in folder.iterdir() if p.suffix.lower() in (".wav", ".mp3", ".m4a", ".ogg"))
    return {f"sfx/{n}": listed.get(f"sfx/{n}", {}) for n in names}


def build_scenes(words: list[dict], notes: Notes, mattes: list[dict], duration: int) -> list[dict]:
    out, by_id = [], {w["id"]: w for w in words}
    for n, entry in enumerate(notes.raw.get("scenes", [])):
        where = f"scenes {n + 1} ({entry.get('kind')})"
        unknown = entry.keys() - {"kind", "startFrame", "endFrame", "beats", "labels"}
        if unknown or not {"kind", "startFrame", "endFrame"} <= entry.keys():
            raise PlanError(f"{where}: needs kind, startFrame and endFrame" + (f"; unknown: {', '.join(sorted(unknown))}" if unknown else ""))
        if entry["kind"] not in SCENES:
            raise PlanError(f"{where}: unknown kind. Use one of: {', '.join(SCENES)}")
        a, b = entry["startFrame"], min(entry["endFrame"], duration)
        lost = [str(i) for i in entry.get("beats", []) if str(i) not in by_id]
        if lost:
            raise PlanError(f"{where}: word ids that do not exist: {', '.join(lost)}")
        cut = next((c["frame"] for c in notes.cuts if a < c["frame"] < b), None)
        if cut:
            raise PlanError(f"{where}: crosses the cut at {cut}; end or start it there")
        check_labels(entry, words, where)
        if "full_" not in (covering(mattes, a, b) or {}).get("src", ""):
            warn(f"{where}: left out, no full-body matte covers frames {a}-{b} (media/full_<start>.webm)")
            continue
        out.append({"id": f"s{n + 1}", "kind": entry["kind"], "startFrame": a, "endFrame": b,
                    "beats": [by_id[str(i)]["start"] for i in entry.get("beats", [])] or [a],
                    **({"labels": entry["labels"]} if entry.get("labels") else {})})
    return sorted(out, key=lambda s: s["startFrame"])


def covering(mattes: list[dict], a: int, b: int) -> dict | None:
    """Matte for a whole range. Full-body ones first, so one clip can serve a scene and a word behind."""
    fits = [m for m in mattes if m["startFrame"] <= a and m["endFrame"] >= b]
    return next((m for m in fits if "full_" in m["src"]), fits[0] if fits else None)


def check_labels(entry: dict, words: list[dict], where: str) -> None:
    spoken = {part for w in words for text in (w["text"], w["latin"] or "") for part in plain_words(text)}
    for label in entry.get("labels", []):
        invented = [t for t in plain_words(label) if t not in spoken]
        if invented:
            raise PlanError(f"{where}: label '{label}' uses words nobody says: {', '.join(invented)}")


def zoom_at(camera: list[dict], frame: int) -> tuple[float, float, float]:
    """Scale at a frame (linear between the ends of a push), and the zoom origin in percent."""
    for c in camera:
        if c["startFrame"] <= frame < c["endFrame"]:
            t = 1.0 if c["type"] != "push" else (frame - c["startFrame"]) / max(1, c["endFrame"] - c["startFrame"] - 1)
            low, high = c["fromScale"], c["toScale"]
            # A punch counts at its full size plus its small overshoot.
            scale = high + min(0.22 * abs(high - low), 0.035) if c["type"] == "punch" else low + (high - low) * t
            return scale, c["originX"], c["originY"]
    return 1.0, 50.0, 50.0


def tight_head(sample: dict) -> dict:
    """Head box without the tracker's wide side margins: ears and hair reach about 17% past the face."""
    face, head = sample.get("face"), sample["head"]
    if not face:
        return head
    side = 0.17 * face["w"]
    return {"x": face["x"] - side, "y": head["y"], "w": face["w"] + 2 * side, "h": head["h"]}


def head_extent(a: int, b: int, face: dict, track: list[dict], camera: list[dict], width: int, height: int) -> tuple[float, float, float, float]:
    """Left, top, right, bottom of the head on screen over frames a to b, camera included."""
    out = [1e9, 1e9, -1e9, -1e9]
    for frame in range(a, b):
        near = [tight_head(s) for s in track if abs(s["frame"] - frame) <= 4] or [face]
        scale, ox, oy = zoom_at(camera, frame)
        px, py = ox / 100 * width, oy / 100 * height
        for h in near:
            out[0] = min(out[0], px + (h["x"] - px) * scale)
            out[1] = min(out[1], py + (h["y"] - py) * scale)
            out[2] = max(out[2], px + (h["x"] + h["w"] - px) * scale)
            out[3] = max(out[3], py + (h["y"] + h["h"] - py) * scale)
    return tuple(out)


def build_graphics(words: list[dict], notes: Notes, face: dict, track: list[dict], camera: list[dict],
                   width: int, height: int, duration: int) -> list[dict]:
    s, out = notes.s, []
    by_id = {w["id"]: w for w in words}
    for n, entry in enumerate(notes.raw.get("graphics", [])):
        where = f"graphics {n + 1} ({entry.get('kind')})"
        unknown = entry.keys() - {"kind", "word", "beats", "endFrame", "side", "x", "y", "size", "labels", "layer", "delay", "layout"}
        if unknown or not {"kind", "word", "endFrame"} <= entry.keys():
            raise PlanError(f"{where}: needs kind, word and endFrame" + (f"; unknown: {', '.join(sorted(unknown))}" if unknown else ""))
        if entry["kind"] not in GRAPHICS:
            raise PlanError(f"{where}: unknown kind. Use one of: {', '.join(GRAPHICS)}")
        layout = entry.get("layout")
        if layout and (layout not in LAYOUTS or entry["kind"] != "checklist"):
            raise PlanError(f"{where}: layout is for the checklist only and must be one of: {', '.join(LAYOUTS)}")
        ids = [str(entry["word"])] + [str(b) for b in entry.get("beats", [])]
        lost = [i for i in ids if i not in by_id]
        if lost:
            raise PlanError(f"{where}: word ids that do not exist: {', '.join(lost)}")
        check_labels(entry, words, where)
        first = by_id[ids[0]]
        start = first["start"] + entry.get("delay", s["graphic_delay"] if first["emphasis"] == 2 else 0)
        end = min(entry["endFrame"], duration)
        if end <= start:
            raise PlanError(f"{where}: endFrame {end} is not after its start {start}")
        beats = [max(start, by_id[b]["start"]) if b == ids[0] else by_id[b]["start"] for b in ids[1:]] or [start]
        left, _, right, _ = head_extent(start, end, face, track, camera, width, height)
        edge, gap = s["graphic_edge"], s["graphic_gap"]
        room = {"left": (edge, left - gap), "right": (right + gap, width - edge)}
        side = entry.get("side") or max(room, key=lambda k: room[k][1] - room[k][0])
        a, b = room[side]
        size = entry.get("size") or int(min(b - a, s["graphic_size"]))
        if size < s["graphic_min_size"]:
            warn(f"{where}: only {b - a:.0f} px free on the {side}, less than graphic_min_size; choose another moment or layer 'behind'")
        out.append({"id": f"g{n + 1}", "kind": entry["kind"], "startFrame": start, "endFrame": end,
                    "x": round(entry.get("x", (a + b) / 2)), "y": entry.get("y", s["graphic_y"]), "size": max(size, 1),
                    "layer": entry.get("layer", "front"), "beats": beats,
                    **({"layout": layout} if layout else {}),
                    **({"labels": entry["labels"]} if entry.get("labels") else {})})
    return sorted(out, key=lambda g: g["startFrame"])


def build_sfx(phrases: list[dict], transitions: list[dict], graphics: list[dict], scenes: list[dict], notes: Notes, public: Path | None, duration: int) -> list[dict]:
    """One cue per visual hit. A cue's frame is when the hit is heard; the player starts the file earlier."""
    cfg = notes.raw.get("sfx", {})
    unknown = sorted((set(cfg.get("files", {})) | set(cfg.get("gain_db", {}))) - set(SFX_NAMES))
    if unknown:
        raise PlanError(f"sfx: unknown moment {', '.join(unknown)}. Known: {', '.join(SFX_NAMES)}")
    library = sound_library(public)
    files: dict[str, list[str]] = {}
    for kind, groups in SFX_NAMES.items():
        matches = ([f for f in library if any(name in f.lower() for name in group)] for group in groups)
        files[kind] = list(cfg.get("files", {}).get(kind) or next((m for m in matches if m), []))
    moments = [(t["frame"], t["type"]) for t in transitions]
    moments += [(p["words"][p["hero"]]["start"] + notes.s["land"].get(p["style"], 0), p["style"])
                for p in phrases if p["hero"] is not None]
    moments += [(s["startFrame"] + 3, f"scene_{s['kind']}") for s in scenes]
    for g in graphics:
        for beat, later in GRAPHIC_HITS.get(g["kind"], [(0, 2)]):
            if beat < len(g["beats"]):
                moments.append((max(g["startFrame"], g["beats"][beat]) + later, g["kind"]))
    moments = [m for m in moments if m[0] < duration and not notes.off("sfx", m[0])]
    silent = sorted({kind for _, kind in moments if not files[kind]})
    if silent:
        warn(f"no sound file found for: {', '.join(silent)}")
    out = [{"frame": c["frame"], "file": c["file"], "gainDb": c["gainDb"]} for c in cfg.get("add", [])]
    turn: dict[str, int] = {}
    kept: list[tuple[int, str]] = []
    for frame, kind in sorted(moments, key=lambda m: (-SFX_PRIORITY[m[1]], m[0])):
        taken = [f for f, _ in kept] + [c["frame"] for c in out]
        if files[kind] and all(abs(frame - f) >= notes.s["sfx_gap"] for f in taken):
            kept.append((frame, kind))
    for frame, kind in sorted(kept):
        file = files[kind][turn.get(kind, 0) % len(files[kind])]
        turn[kind] = turn.get(kind, 0) + 1
        gain = library.get(file, {}).get("suggestedGainDb", SFX_GAIN[kind])
        if kind in GRAPHICS:
            gain = round(gain - notes.s["graphic_quieter_db"], 1)
        gain = cfg.get("gain_db", {}).get(kind, gain)
        out.append({"frame": frame, "file": file, "gainDb": gain})
    return sorted(out, key=lambda c: (c["frame"], c["file"]))


# ---------------------------------------------------------------- plan


def find_mattes(notes: Notes, public: Path | None, ffprobe: str, fps: int) -> list[dict]:
    """From edit_notes, or files named matte_<start>.webm or matte_<start>_<end>.webm in public/media."""
    listed = sorted((dict(m) for m in notes.raw.get("mattes", [])), key=lambda m: m["startFrame"])
    if listed or not public:
        return listed
    found = []
    for path in sorted([*(public / "media").glob("matte_*.webm"), *(public / "media").glob("full_*.webm")]):
        hit = re.fullmatch(r"(?:matte|full)_(\d+)(?:_(\d+))?\.webm", path.name)
        if not hit:
            continue
        end = int(hit[2]) if hit[2] else None
        if end is None:
            seconds = probe(path, ffprobe, "format=duration")
            if not seconds:
                warn(f"length of {path.name} unknown: pass --ffprobe or list it under mattes in edit_notes.json")
                continue
            end = int(hit[1]) + round(seconds * fps)
        found.append({"startFrame": int(hit[1]), "endFrame": end, "src": f"media/{path.name}"})
    return sorted(found, key=lambda m: m["startFrame"])


def build(words_data: dict, notes: Notes, public: Path | None, ffprobe: str, track: list[dict] | None = None) -> tuple[dict, list[dict], list[dict]]:
    video = {"src": "media/speaker.mp4", "width": 1080, "height": 1920, "fps": 30, **notes.raw.get("video", {})}
    if not video.get("durationInFrames"):
        frames = int(probe(public / video["src"], ffprobe, "stream=nb_frames") or 0) if public else None
        if not frames:
            raise PlanError("video length unknown: set video.durationInFrames in edit_notes.json, or pass --public and --ffprobe")
        video["durationInFrames"] = frames
    duration, fps = video["durationInFrames"], video["fps"]
    theme = {"base": "#FFFFFF", "accent": "#FFD60A", "accent2": "#FF2BD6", **notes.raw.get("theme", {})}
    safe = {"top": 200, "bottom": 380, "left": 70, "right": 120, **notes.raw.get("safe", {})}
    face = notes.raw.get("face_box")
    if not face:
        face = {"x": 290, "y": 200, "w": 500, "h": 640}
        warn("no face_box in edit_notes.json: assuming a centred speaker")
    for cut in notes.cuts:
        if not 0 < cut["frame"] < duration:
            raise PlanError(f"cut {cut['frame']} is outside the video (0-{duration})")
    for r in notes.hidden:
        if not 0 <= r["startFrame"] < r["endFrame"] <= duration:
            raise PlanError(f"hidden region {r['startFrame']}-{r['endFrame']} is outside the video (0-{duration})")

    words = read_words(words_data, notes, fps, duration)
    mattes = find_mattes(notes, public, ffprobe, fps)
    wanted = set_behind(words, notes, mattes, duration)
    phrases = make_phrases(words, notes, [c["frame"] for c in notes.cuts], duration)
    lowered = choose_heroes(phrases, notes, duration)
    if lowered:
        names = ", ".join(f"'{w['text']}' (id {w['id']}, frame {w['start']})" for w in lowered)
        info(f"too close to a stronger key word, now accents: {names}")
    choose_styles(phrases, notes)
    lead_slams(phrases, notes.s)
    camera = build_camera(phrases, notes, face, video["width"], video["height"], duration)
    impacts = build_impacts(phrases, notes, duration)
    transitions = build_transitions(words, phrases, notes, duration)
    scenes = build_scenes(words, notes, mattes, duration)
    graphics = build_graphics(words, notes, face, track or [], camera, video["width"], video["height"], duration)
    sfx = build_sfx(phrases, transitions, graphics, scenes, notes, public, duration)
    behind = [p for p in phrases if p["style"] == "behind"]

    needs = [(s["startFrame"], s["endFrame"]) for s in scenes] + [(p["start"], p["end"]) for p in behind]
    chosen = [covering(mattes, a, b) for a, b in needs]
    used = [m for m in mattes if any(m is c for c in chosen)]

    out_phrases = []
    for i, p in enumerate(phrases):
        anchor = next((w["note"]["anchor"] for w in p["words"] if w["note"].get("anchor")), None)
        out_phrases.append({
            "id": f"p{i + 1:03d}", "startFrame": p["start"], "endFrame": p["end"], "style": p["style"],
            "anchor": anchor or ("top" if p["style"] == "behind" else "chest"),
            "words": [{"text": w["text"], "startFrame": w["start"],
                       "endFrame": max(w["start"] + 1, min(w["end"], p["end"])), "emphasis": w["emphasis"]}
                      for w in p["words"]],
        })
        for r in notes.raw.get("safe_bottom", []):
            if r["startFrame"] <= p["start"] < r["endFrame"]:
                out_phrases[-1]["safeBottom"] = r["bottom"]
                out_phrases[-1]["anchor"] = r.get("anchor", out_phrases[-1]["anchor"])
    plan = {
        "version": 1,
        "video": {k: video[k] for k in ("src", "width", "height", "fps", "durationInFrames", "freezeUntil") if k in video},
        "theme": theme, "safe": safe, "faceBox": face, "avoid": notes.raw.get("avoid", []),
        "phrases": out_phrases, "camera": camera, "impacts": impacts, "transitions": transitions, "sfx": sfx,
        "mattes": used,
    }
    if graphics:
        plan["graphics"] = graphics
    if scenes:
        plan["scenes"] = scenes
    for g in notes.raw.get("glass_sweat", []):
        if not isinstance(g, dict) or g.keys() != {"startFrame", "endFrame"} or not 0 <= g["startFrame"] < g["endFrame"] <= duration:
            raise PlanError(f"glass_sweat needs startFrame and endFrame inside the video: {g}")
    if notes.raw.get("glass_sweat"):
        plan["glassSweat"] = notes.raw["glass_sweat"]
    return plan, wanted, phrases


def dump(plan: dict) -> str:
    """JSON with one list item per line: easy to read and to compare."""
    parts = []
    for key, value in plan.items():
        if isinstance(value, list) and value:
            rows = ",\n".join("    " + json.dumps(v, ensure_ascii=False) for v in value)
            parts.append(f'  "{key}": [\n{rows}\n  ]')
        else:
            parts.append(f'  "{key}": {json.dumps(value, ensure_ascii=False)}')
    return "{\n" + ",\n".join(parts) + "\n}\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Build edit_plan.json from words.json and edit_notes.json.")
    ap.add_argument("--words", type=Path, required=True)
    ap.add_argument("--notes", type=Path, help="edit_notes.json with the video's facts and any overrides")
    ap.add_argument("--public", type=Path, help="Remotion public/ folder, used to find sounds, mattes and the video")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--matte-requests", type=Path, help="write the frame ranges that need a matte to this JSON file")
    ap.add_argument("--face", type=Path, help="face_track.py output; places drawings by the head position of that moment")
    ap.add_argument("--ffprobe", default="ffprobe")
    ap.add_argument("--explain", action="store_true", help="print every phrase with the reason for its style")
    args = ap.parse_args()
    try:
        notes = Notes(load_json(args.notes, "edit notes") if args.notes else {})
        track = load_json(args.face, "face track").get("samples", []) if args.face else None
        plan, wanted, phrases = build(load_json(args.words, "words file"), notes, args.public, args.ffprobe, track)
    except PlanError as err:
        print(f"[plan] ERROR: {err}", file=sys.stderr)
        return 1
    except (KeyError, TypeError) as err:
        print(f"[plan] ERROR: a value is missing or has the wrong type: {err!r}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(dump(plan), encoding="utf-8", newline="\n")
    if args.explain:
        for p in phrases:
            text = " ".join(f"*{w['text']}*" if w["emphasis"] == 2 else w["text"] for w in p["words"])
            print(f"  {p['start']:5d}-{p['end']:<5d} {p['style']:8s} {text}  {p['why']}")
    for w in wanted:
        warn(f"'{w['word']}' should go behind the speaker but no matte covers frames {w['startFrame']}-{w['endFrame']}; using another style")
    if args.matte_requests:
        args.matte_requests.write_text(json.dumps(wanted, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    big = [p for p in plan["phrases"] if p["style"] != "pop"]
    counts = ", ".join(f"{s} {n}" for s in BIG_STYLES if (n := sum(p["style"] == s for p in big)))
    info(f"{len(plan['phrases'])} phrases, {len(big)} big ({counts or 'none'}), {len(plan['camera'])} camera segments, "
         f"{len(plan['impacts'])} impacts, {len(plan['transitions'])} transitions, {len(plan['sfx'])} sounds")
    info(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
