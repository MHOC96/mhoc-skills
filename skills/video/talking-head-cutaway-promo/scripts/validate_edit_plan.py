#!/usr/bin/env python3
"""Check edit_plan.json before rendering.

    python validate_edit_plan.py remotion/public/edit_plan.json --words work/words.json \
        --notes work/edit_notes.json --public remotion/public

Errors break the render or a hard rule and give exit code 1. Warnings are
taste rules worth a look; --strict turns them into errors. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

STYLES = {"pop", "slam", "cascade", "stack", "sweep", "behind"}
ANCHORS = {"chest", "lower", "top"}
CAMERA_TYPES = {"punch", "push", "hold"}
TRANSITIONS = {"whip", "zoomblur", "flash", "rgbsplit"}
DIRECTIONS = {"left", "right", "up", "down"}
KEYS = {"version", "video", "theme", "safe", "faceBox", "phrases", "camera", "impacts", "transitions", "sfx", "mattes"}
OPTIONAL_KEYS = {"avoid", "graphics", "scenes", "glassSweat"}
SCENES = {"fire", "heatice", "water", "research", "battery", "habits"}
MIN_SCENE = 30          # frames, reveal and return included
GRAPHICS = {"sweat", "flame", "splash", "paper", "scale", "battery", "checklist"}
LAYOUTS = {"grid": 1.0, "column": 4.27, "row": 0.25}  # height as a share of the width
MIN_GRAPHIC = 20        # frames

MIN_PHRASE = 8          # frames; shorter reads as a flash
FULL_PHRASE = 12        # from here on entry and exit both play in full
SLAM_LEAD = 2           # frames a slam needs in front of its word to fly in
MIN_LAST_WORD = 11      # frames from the last word to the end: 10 clear ones and a 1-frame exit
MAX_WORDS = 3
SYNC_TOLERANCE = 2      # frames between a word and its time in words.json
BIG_GAP_ERROR = 40      # frames between two big treatments
BIG_GAP_WARN = 60
BIG_STRETCH_WARN = 210  # longest stretch without one
SFX_GAP = 3             # cues closer than this are stacked
MAX_SCALE = 1.35
BEHIND_SCALE = 1.06     # above this a word over the head starts to leave the frame


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(f"{where}: {message}")


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def fields(r: Report, where: str, item, spec: dict, optional: dict | None = None) -> bool:
    """Check that every field exists and passes its test."""
    if not isinstance(item, dict):
        r.error(where, "must be an object")
        return False
    ok = True
    optional = optional or {}
    for key, (test, expected) in {**spec, **optional}.items():
        if key not in item:
            if key in spec:
                r.error(where, f"'{key}' is missing")
                ok = False
        elif not test(item[key]):
            r.error(where, f"'{key}' is {item[key]!r}, expected {expected}")
            ok = False
    for key in item.keys() - spec.keys() - optional.keys():
        r.error(where, f"unknown field '{key}'")
        ok = False
    return ok


def one_of(values: set):
    return (lambda v: isinstance(v, str) and v in values, "one of " + ", ".join(sorted(values)))


INT = (lambda v: is_int(v) and v >= 0, "a whole number of frames, 0 or more")
NUM = (is_num, "a number")
TEXT = (lambda v: isinstance(v, str) and bool(v.strip()), "non-empty text")
COLOUR = (lambda v: isinstance(v, str) and bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", v)), "a colour like #FFD60A")


def check_range(r: Report, where: str, item: dict, duration: int) -> bool:
    if item["startFrame"] >= item["endFrame"]:
        r.error(where, f"startFrame {item['startFrame']} must be before endFrame {item['endFrame']}")
        return False
    if item["endFrame"] > duration:
        r.error(where, f"ends at {item['endFrame']}, after the video ends ({duration})")
        return False
    return True


def rows(r: Report, plan: dict, key: str) -> list:
    value = plan.get(key, [])
    if not isinstance(value, list):
        r.error(key, "must be a list")
        return []
    return value


def check_order(r: Report, name: str, items: list[dict], gap: int = 0) -> None:
    for a, b in zip(items, items[1:]):
        if b["startFrame"] < a["startFrame"]:
            r.error(f"{name} at {b['startFrame']}", "is out of order")
        elif b["startFrame"] < a["endFrame"] + gap:
            r.error(f"{name} at {b['startFrame']}", f"overlaps the one before it, which ends at {a['endFrame']}")


def check_header(r: Report, plan: dict) -> int | None:
    for key in sorted(KEYS - plan.keys()):
        r.error("plan", f"'{key}' is missing")
    for key in sorted(plan.keys() - KEYS - OPTIONAL_KEYS):
        r.error("plan", f"unknown key '{key}'")
    if plan.get("version") != 1:
        r.error("plan", f"version is {plan.get('version')!r}, expected 1")
    video = plan.get("video")
    ok = fields(r, "video", video, {
        "src": TEXT, "width": (lambda v: v == 1080, "1080"), "height": (lambda v: v == 1920, "1920"),
        "fps": (lambda v: v == 30, "30"), "durationInFrames": (lambda v: is_int(v) and v > 0, "a whole number above 0")},
        {"freezeUntil": (lambda v: is_int(v) and 0 <= v <= 60, "a frame from 0 to 60")})
    fields(r, "theme", plan.get("theme"), {"base": COLOUR, "accent": COLOUR, "accent2": COLOUR})
    side = (lambda v: is_num(v) and 0 <= v < 900, "pixels between 0 and 900")
    fields(r, "safe", plan.get("safe"), {"top": side, "bottom": side, "left": side, "right": side})
    if fields(r, "faceBox", plan.get("faceBox"), {"x": NUM, "y": NUM, "w": NUM, "h": NUM}):
        f = plan["faceBox"]
        if f["w"] <= 0 or f["h"] <= 0 or f["x"] < 0 or f["y"] < 0 or f["x"] + f["w"] > 1080 or f["y"] + f["h"] > 1920:
            r.error("faceBox", "is not inside the 1080x1920 frame")
    for i, box in enumerate(rows(r, plan, "avoid")):
        if fields(r, f"avoid {i}", box, {"x": NUM, "y": NUM, "w": NUM, "h": NUM}) and (
                box["w"] <= 0 or box["h"] <= 0 or box["x"] < 0 or box["y"] < 0 or box["x"] + box["w"] > 1080 or box["y"] + box["h"] > 1920):
            r.error(f"avoid {i}", "is not inside the 1080x1920 footage")
    return video["durationInFrames"] if ok else None


def check_phrases(r: Report, plan: dict, duration: int) -> list[dict]:
    good, ids = [], set()
    for i, p in enumerate(rows(r, plan, "phrases")):
        where = f"phrase {p.get('id', i) if isinstance(p, dict) else i}"
        if not fields(r, where, p, {
                "id": TEXT, "startFrame": INT, "endFrame": INT, "style": one_of(STYLES), "anchor": one_of(ANCHORS),
                "words": (lambda v: isinstance(v, list) and bool(v), "a list with at least one word")},
                {"safeBottom": (lambda v: is_num(v) and 0 <= v < 900, "pixels between 0 and 900")}):
            continue
        if p["id"] in ids:
            r.error(where, "id is used twice")
        ids.add(p["id"])
        if not check_range(r, where, p, duration):
            continue
        length = p["endFrame"] - p["startFrame"]
        if length < MIN_PHRASE:
            r.error(where, f"is on screen for {length} frames, which reads as a flash (minimum {MIN_PHRASE})")
        elif length < FULL_PHRASE:
            r.warn(where, f"is on screen for {length} frames, so its entry and exit are shortened (full from {FULL_PHRASE})")
        if p["style"] == "behind" and len(p["words"]) != 1:
            r.error(where, f"style 'behind' takes exactly one word, this phrase has {len(p['words'])}")
        marks = [w.get("emphasis") if isinstance(w, dict) else None for w in p["words"]]
        units = len(marks) - sum(a == b and a in (1, 2) for a, b in zip(marks, marks[1:]))
        if units == MAX_WORDS + 1:
            r.warn(where, f"has {units} words; {MAX_WORDS} read more easily")
        elif units > MAX_WORDS:
            r.error(where, f"has {units} words (maximum {MAX_WORDS}; key words side by side count as one)")
        words_ok, prev = True, p["startFrame"]
        for w in p["words"]:
            spot = f"{where}, word '{w.get('text', '?') if isinstance(w, dict) else w}'"
            if not fields(r, spot, w, {"text": TEXT, "startFrame": INT, "endFrame": INT,
                                       "emphasis": (lambda v: is_int(v) and v in (0, 1, 2), "0, 1 or 2")}):
                words_ok = False
                continue
            if w["startFrame"] >= w["endFrame"]:
                r.error(spot, f"startFrame {w['startFrame']} must be before endFrame {w['endFrame']}")
            if w["startFrame"] < p["startFrame"] or w["endFrame"] > p["endFrame"]:
                r.error(spot, f"frames {w['startFrame']}-{w['endFrame']} are outside the phrase ({p['startFrame']}-{p['endFrame']})")
            if w["startFrame"] < prev:
                r.error(spot, "starts before the word in front of it")
            prev = w["startFrame"]
        if not words_ok:
            continue
        if p["words"][0]["startFrame"] - p["startFrame"] > SYNC_TOLERANCE:
            r.warn(where, f"starts {p['words'][0]['startFrame'] - p['startFrame']} frames before its first word is spoken")
        shown = p["endFrame"] - p["words"][-1]["startFrame"]
        if shown < MIN_LAST_WORD:
            r.warn(where, f"its last word '{p['words'][-1]['text']}' is clear for only {shown - 1} frames (aim for {MIN_LAST_WORD - 1})")
        if p["style"] != "pop" and not any(w["emphasis"] == 2 for w in p["words"]):
            r.error(where, f"style '{p['style']}' needs a word with emphasis 2")
        good.append(p)
    if not good:
        r.error("phrases", "there are no usable phrases")
    # Words behind the speaker are on their own layer: they may overlap front phrases, not each other.
    for a, b in zip(good, good[1:]):
        if b["startFrame"] < a["startFrame"]:
            r.error(f"phrase {b['id']}", "is out of order")
    front = [p for p in good if p["style"] != "behind"]
    check_order(r, "front phrase", front)
    check_order(r, "phrase behind the speaker", [p for p in good if p["style"] == "behind"])
    for i, p in enumerate(front):
        first = p["words"][0]
        free = p["startFrame"] - (front[i - 1]["endFrame"] if i else 0)
        if p["style"] == "slam" and first["emphasis"] == 2 and first["startFrame"] == p["startFrame"] and free >= SLAM_LEAD:
            r.warn(f"phrase {p['id']}", f"start it {SLAM_LEAD} frames before its word so the slam can fly in; there is room")
    return good


def check_text(r: Report, phrases: list[dict], source: dict, fps: int) -> None:
    wanted = source.get("words", [])
    shown = [(p["id"], w) for p in phrases for w in p["words"]]
    for i, (w, (pid, s)) in enumerate(zip(wanted, shown)):
        if "\ufffd" in s["text"]:
            r.error(f"phrase {pid}", f"'{s['text']}' contains a broken character; save words.json as UTF-8")
        if w.get("text") != s["text"]:
            r.error(f"phrase {pid}", f"shows '{s['text']}' where words.json has '{w.get('text')}' (word id {w.get('id')}). "
                                     "Rebuild the plan; text is only changed in words.json")
            return
        late = s["startFrame"] - round(w["start"] * fps)
        if abs(late) > SYNC_TOLERANCE:
            r.error(f"phrase {pid}, word '{s['text']}'", f"appears {abs(late)} frames {'late' if late > 0 else 'early'} (limit {SYNC_TOLERANCE})")
    if len(wanted) != len(shown):
        r.error("phrases", f"show {len(shown)} words but words.json has {len(wanted)}")
    if source.get("status") != "approved":
        r.warn("words.json", "is not marked approved")


def check_density(r: Report, phrases: list[dict], duration: int, by_hand: set[str]) -> None:
    big = [p for p in phrases if p["style"] != "pop"]
    for a, b in zip(big, big[1:]):
        gap = b["startFrame"] - a["startFrame"]
        chosen = any(w["text"] in by_hand for p in (a, b) for w in p["words"])
        say = r.warn if chosen else r.error
        if gap < BIG_GAP_ERROR:
            say(f"phrase {b['id']}", f"big effect only {gap} frames after the previous one (minimum {BIG_GAP_ERROR})")
        elif gap < BIG_GAP_WARN:
            r.warn(f"phrase {b['id']}", f"big effect {gap} frames after the previous one; aim for 90-150")
        if a["style"] == b["style"]:
            say(f"phrase {b['id']}", f"uses '{b['style']}' twice in a row")
    marks = [0] + [p["startFrame"] for p in big] + [duration]
    for a, b in zip(marks, marks[1:]):
        if b - a > BIG_STRETCH_WARN:
            r.warn("rhythm", f"no big effect between frames {a} and {b}")


def check_camera(r: Report, plan: dict, duration: int, cuts: set[int] | None) -> list[dict]:
    good = []
    scale = (lambda v: is_num(v) and 1 <= v <= MAX_SCALE, f"a scale between 1 and {MAX_SCALE} (below 1 shows black edges)")
    pct = (lambda v: is_num(v) and 0 <= v <= 100, "a percentage from 0 to 100")
    for i, c in enumerate(rows(r, plan, "camera")):
        where = f"camera at {c.get('startFrame', i) if isinstance(c, dict) else i}"
        if fields(r, where, c, {"startFrame": INT, "endFrame": INT, "type": one_of(CAMERA_TYPES),
                                "fromScale": scale, "toScale": scale, "originX": pct, "originY": pct}) \
                and check_range(r, where, c, duration):
            if c["type"] == "hold" and c["fromScale"] != c["toScale"]:
                r.error(where, "a hold needs the same fromScale and toScale")
            good.append(c)
    check_order(r, "camera", good)
    if cuts is None:
        return good
    # Size may only jump on a cut. Compare the end of each segment with what follows.
    for i, c in enumerate(good):
        after = good[i + 1] if i + 1 < len(good) else None
        touching = after is not None and after["startFrame"] == c["endFrame"]
        following = after["fromScale"] if touching else 1.0
        end = c["endFrame"]
        if end < duration and end not in cuts and abs(following - c["toScale"]) > 0.005:
            r.error(f"camera at {c['startFrame']}", f"size jumps from {c['toScale']} to {following} at frame {end}, which is not a cut")
        elif touching and end not in cuts and c["toScale"] > 1.005 and \
                (abs(after["originX"] - c["originX"]) > 0.1 or abs(after["originY"] - c["originY"]) > 0.1):
            r.error(f"camera at {after['startFrame']}", "zoom origin changes in the middle of a shot, so the picture would jump sideways")
        before = good[i - 1]["endFrame"] if i else None
        if before != c["startFrame"] and c["startFrame"] not in cuts | {0} and c["fromScale"] > 1.005:
            r.error(f"camera at {c['startFrame']}", f"size jumps from 1 to {c['fromScale']}, and this frame is not a cut")
    return good


def region_box(region: dict, width: int, height: int) -> tuple[float, float, float, float]:
    if "hideBelowY" in region:
        return 0, region["hideBelowY"], width, height
    return region["x"], region["y"], region["x"] + region["w"], region["y"] + region["h"]


def window(scale: float, c: dict | None, width: int, height: int) -> tuple[float, float, float, float]:
    """Part of the footage that can be seen at this zoom, without shake."""
    if c is None:
        return 0, 0, width, height
    px, py = c["originX"] / 100 * width, c["originY"] / 100 * height
    return px - px / scale, py - py / scale, px + (width - px) / scale, py + (height - py) / scale


def check_hidden(r: Report, plan: dict, camera: list[dict], regions: list[dict]) -> None:
    width, height = plan["video"]["width"], plan["video"]["height"]
    for region in regions:
        a, b = region["startFrame"], region["endFrame"]
        x0, y0, x1, y1 = region_box(region, width, height)
        where = f"hidden region {a}-{b}"
        edges = sorted({a, b} | {f for c in camera for f in (c["startFrame"], c["endFrame"]) if a < f < b})
        for start, end in zip(edges, edges[1:]):
            c = next((c for c in camera if c["startFrame"] <= start < c["endFrame"]), None)
            scale = min(c["fromScale"], c["toScale"]) if c else 1.0
            if c and c["type"] == "push" and c["fromScale"] < c["toScale"] and start >= c["endFrame"] - 1:
                scale = c["toScale"]  # the push has already arrived
            left, top, right, bottom = window(scale, c, width, height)
            room = {"right": x0 - right, "bottom": y0 - bottom, "left": left - x1, "top": top - y1}
            side, best = max(room.items(), key=lambda v: v[1])
            if best < 0:
                r.error(where, f"{-best:.0f} px of it can be seen on frames {start}-{end - 1} (zoom {scale}). "
                               "Zoom in more there, or rebuild the plan with this region in edit_notes.json")
                continue
            # Shake moves the picture up to about 13 px sideways and 20 px up or down at strength 1.
            # An origin on the opposite edge locks the cropped strip out completely.
            locked = {"bottom": c["originY"] <= 0, "top": c["originY"] >= 100, "right": c["originX"] <= 0, "left": c["originX"] >= 100}[side]
            shake = max((i["strength"] for i in plan.get("impacts", []) if start - 16 < i["frame"] < end), default=0)
            need = shake * (20 if side in ("top", "bottom") else 13) / scale
            if not locked and best < need:
                r.error(where, f"an impact can shake it into view on frames {start}-{end - 1}: {best:.0f} px of room, {need:.0f} px needed")


def check_events(r: Report, plan: dict, duration: int, cuts: set[int] | None) -> None:
    inside = (lambda v: is_int(v) and 0 <= v < duration, f"a frame from 0 to {duration - 1}")
    impacts = [i for n, i in enumerate(rows(r, plan, "impacts"))
               if fields(r, f"impact {n}", i, {"frame": inside, "strength": (lambda v: is_num(v) and 0 < v <= 1, "above 0, up to 1")})]
    for a, b in zip(impacts, impacts[1:]):
        if b["frame"] - a["frame"] < 10:
            r.warn(f"impact at {b['frame']}", f"only {b['frame'] - a['frame']} frames after the previous one")
    moves = []
    for n, t in enumerate(rows(r, plan, "transitions")):
        if not fields(r, f"transition {n}", t, {"frame": inside, "type": one_of(TRANSITIONS),
                      "durationInFrames": (lambda v: is_int(v) and 2 <= v <= 24, "2 to 24 frames")}, {"direction": one_of(DIRECTIONS)}):
            continue
        moves.append(t)
        if cuts is not None and t["frame"] not in cuts:
            r.error(f"transition at {t['frame']}", "is not on a cut listed in edit_notes.json")
    for a, b in zip(moves, moves[1:]):
        if b["frame"] - a["frame"] < (a["durationInFrames"] + b["durationInFrames"]) / 2:
            r.error(f"transition at {b['frame']}", f"overlaps the one at {a['frame']}")
        elif a["type"] == b["type"]:
            r.warn(f"transition at {b['frame']}", f"'{b['type']}' is used twice in a row")
    cues = [c for n, c in enumerate(rows(r, plan, "sfx"))
            if fields(r, f"sfx {n}", c, {"frame": inside, "file": TEXT, "gainDb": (lambda v: is_num(v) and -60 <= v <= 6, "between -60 and 6 dB")})]
    ordered = sorted(cues, key=lambda c: c["frame"])
    for a, b in zip(ordered, ordered[1:]):
        if b["frame"] - a["frame"] < SFX_GAP:
            r.error(f"sfx at {b['frame']}", f"'{b['file']}' is stacked on '{a['file']}' at {a['frame']} (keep {SFX_GAP} frames apart)")


def check_mattes(r: Report, plan: dict, phrases: list[dict], duration: int) -> None:
    mattes = [m for n, m in enumerate(rows(r, plan, "mattes"))
              if fields(r, f"matte {n}", m, {"startFrame": INT, "endFrame": INT, "src": TEXT}) and check_range(r, f"matte {n}", m, duration)]
    for p in phrases:
        if p["style"] != "behind":
            continue
        if not any(m["startFrame"] <= p["startFrame"] and m["endFrame"] >= p["endFrame"] for m in mattes):
            r.error(f"phrase {p['id']}", f"goes behind the speaker but no matte covers frames {p['startFrame']}-{p['endFrame']}")
        scale = max((max(c["fromScale"], c["toScale"]) for c in plan.get("camera", []) if isinstance(c, dict)
                     and c.get("startFrame", 0) < p["endFrame"] and c.get("endFrame", 0) > p["startFrame"]), default=1)
        if scale > BEHIND_SCALE:
            r.warn(f"phrase {p['id']}", f"camera zooms to {scale} while a word stands above the head; keep it at {BEHIND_SCALE} or less so the word stays in frame")
        if p["anchor"] != "top":
            r.warn(f"phrase {p['id']}", f"style 'behind' normally uses anchor 'top', not '{p['anchor']}'")


def on_screen(box: dict, c: dict | None, scale: float) -> tuple[float, float, float, float]:
    """Footage box after the camera zoom: left, top, right, bottom."""
    if c is None:
        return box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"]
    px, py = c["originX"] / 100 * 1080, c["originY"] / 100 * 1920
    return (px + (box["x"] - px) * scale, py + (box["y"] - py) * scale,
            px + (box["x"] + box["w"] - px) * scale, py + (box["y"] + box["h"] - py) * scale)


def tight_head(sample: dict) -> dict:
    """Head box without the tracker's wide side margins: ears and hair reach about 17% past the face."""
    face, head = sample.get("face"), sample["head"]
    if not face:
        return head
    side = 0.17 * face["w"]
    return {"x": face["x"] - side, "y": head["y"], "w": face["w"] + 2 * side, "h": head["h"]}


def check_graphics(r: Report, plan: dict, phrases: list[dict], camera: list[dict], track: list[dict], duration: int) -> None:
    good = []
    for n, g in enumerate(rows(r, plan, "graphics")):
        where = f"graphic {g.get('id', n) if isinstance(g, dict) else n}"
        frames = (lambda v: isinstance(v, list) and bool(v) and all(is_int(f) and 0 <= f < duration for f in v), "a list of frames")
        texts = (lambda v: isinstance(v, list) and all(isinstance(t, str) and t.strip() for t in v), "a list of texts")
        if fields(r, where, g, {"id": TEXT, "kind": one_of(GRAPHICS), "startFrame": INT, "endFrame": INT, "x": NUM, "y": NUM,
                                "size": (lambda v: is_num(v) and v > 0, "above 0"), "layer": one_of({"front", "behind"}),
                                "beats": frames}, {"labels": texts, "layout": one_of(set(LAYOUTS))}) and check_range(r, where, g, duration):
            good.append(g)
    check_order(r, "graphic", good)
    for g in good:
        a, b, h = g["startFrame"], g["endFrame"], g["size"] / 2
        where = f"graphic {g['id']} ({g['kind']})"
        tall = h * LAYOUTS[g.get("layout", "grid")]
        box = (g["x"] - h, g["y"] - tall, g["x"] + h, g["y"] + tall)
        if b - a < MIN_GRAPHIC:
            r.error(where, f"is on screen for {b - a} frames (minimum {MIN_GRAPHIC})")
        if box[0] < 0 or box[1] < 0 or box[2] > 1080 or box[3] > 1920:
            r.error(where, "leaves the frame")
        if any(p["style"] == "behind" and p["startFrame"] < b and p["endFrame"] > a for p in phrases):
            r.error(where, "competes with a word behind the speaker; one big moment at a time")
        if g["layer"] == "behind":
            if not any(m["startFrame"] <= a and m["endFrame"] >= b for m in plan["mattes"]):
                r.error(where, f"is behind the speaker but no matte covers frames {a}-{b}")
        for frame in range(a, b):
            c = next((c for c in camera if c["startFrame"] <= frame < c["endFrame"]), None)
            scale = 1.0
            if c:
                low, high = c["fromScale"], c["toScale"]
                scale = high if c["type"] != "push" else low + (high - low) * (frame - c["startFrame"]) / max(1, c["endFrame"] - c["startFrame"] - 1)
            heads = [tight_head(s) for s in track if abs(s["frame"] - frame) <= 4] or [plan["faceBox"]]
            hits = [on_screen(t, c, scale) for t in heads] if g["layer"] == "front" else []
            if any(box[0] < e[2] and box[2] > e[0] and box[1] < e[3] and box[3] > e[1] for e in hits):
                hint = "" if track else ". Pass --face to use the head position of each frame instead of the whole video's"
                r.error(where, f"covers the head on frame {frame}{hint}")
                break
            logos = [on_screen(t, c, scale) for t in plan.get("avoid", [])]
            if any(box[0] < e[2] and box[2] > e[0] and box[1] < e[3] and box[3] > e[1] for e in logos):
                r.error(where, f"covers an avoid box on frame {frame}")
                break
            # Captions always stand below the face, so staying above its lower edge keeps clear of them.
            if box[3] > on_screen(plan["faceBox"], c, scale)[3]:
                r.error(where, f"reaches down into the caption area on frame {frame}")
                break


def check_scenes(r: Report, plan: dict, duration: int, cuts: set[int] | None) -> None:
    good = []
    for n, s in enumerate(rows(r, plan, "scenes")):
        where = f"scene {s.get('id', n) if isinstance(s, dict) else n}"
        if fields(r, where, s, {"id": TEXT, "kind": one_of(SCENES), "startFrame": INT, "endFrame": INT,
                                "beats": (lambda v: isinstance(v, list) and bool(v) and all(is_int(f) and 0 <= f < duration for f in v), "a list of frames")},
                  {"labels": (lambda v: isinstance(v, list) and all(isinstance(t, str) and t.strip() for t in v), "a list of texts")}) \
                and check_range(r, where, s, duration):
            good.append(s)
    check_order(r, "scene", good)
    for s in good:
        a, b, where = s["startFrame"], s["endFrame"], f"scene {s['id']} ({s['kind']})"
        if b - a < MIN_SCENE:
            r.error(where, f"lasts {b - a} frames (minimum {MIN_SCENE})")
        if not any(isinstance(m, dict) and "full_" in str(m.get("src")) and m.get("startFrame", b) <= a and m.get("endFrame", a) >= b for m in plan["mattes"]):
            r.error(where, f"no full-body matte (media/full_*.webm) covers frames {a}-{b}, so the speaker would vanish")
        for cut in sorted(cuts or []):
            if a < cut < b:
                r.error(where, f"crosses the cut at {cut}")
        for g in rows(r, plan, "graphics"):
            if isinstance(g, dict) and g.get("startFrame", b) < b and g.get("endFrame", a) > a:
                r.error(where, f"overlaps the drawing {g.get('id')}")
    for n, g in enumerate(rows(r, plan, "glassSweat")):
        if fields(r, f"glassSweat {n}", g, {"startFrame": INT, "endFrame": INT}):
            check_range(r, f"glassSweat {n}", g, duration)


def check_files(r: Report, plan: dict, public: Path) -> None:
    refs = [("video", plan["video"]["src"])]
    refs += [(f"sfx at {c.get('frame')}", c.get("file")) for c in plan.get("sfx", []) if isinstance(c, dict)]
    refs += [(f"matte at {m.get('startFrame')}", m.get("src")) for m in plan.get("mattes", []) if isinstance(m, dict)]
    for where, name in refs:
        if not isinstance(name, str):
            continue
        if Path(name).is_absolute() or "\\" in name or ".." in Path(name).parts:
            r.error(where, f"'{name}' must be a path relative to public/, with forward slashes")
        elif not (public / name).is_file():
            r.error(where, f"file not found: public/{name}")


def read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise SystemExit(f"[validate] ERROR: file not found: {path}")
    except json.JSONDecodeError as err:
        raise SystemExit(f"[validate] ERROR: {path} is not valid JSON (line {err.lineno}: {err.msg})")
    if not isinstance(data, dict):
        raise SystemExit(f"[validate] ERROR: {path} must contain a JSON object")
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate edit_plan.json.")
    ap.add_argument("plan", type=Path)
    ap.add_argument("--words", type=Path, help="words.json, to compare text and timing")
    ap.add_argument("--notes", type=Path, help="edit_notes.json, for cuts and hidden regions")
    ap.add_argument("--public", type=Path, help="Remotion public/ folder, to check that files exist")
    ap.add_argument("--face", type=Path, help="face_track.py output, to check drawings against the head of each frame")
    ap.add_argument("--strict", action="store_true", help="treat warnings as errors")
    args = ap.parse_args()

    plan, r = read(args.plan), Report()
    notes = read(args.notes) if args.notes else {}
    words = read(args.words) if args.words else None
    duration = check_header(r, plan)
    if duration is None:
        r.error("plan", "stopped early: the video section must be right before anything else can be checked")
    else:
        cuts = {c if is_int(c) else c.get("frame") for c in notes.get("cuts", [])} if args.notes else None
        phrases = check_phrases(r, plan, duration)
        if words:
            check_text(r, phrases, words, plan["video"]["fps"])
        hand = {k for k, v in notes.get("words", {}).items() if v.get("emphasis") == 2 or v.get("style")} | {str(b["word"] if isinstance(b, dict) else b) for b in notes.get("behind", [])}
        by_hand = {w["text"] for w in (words or {}).get("words", []) if str(w.get("id")) in hand}
        check_density(r, phrases, duration, by_hand)
        camera = check_camera(r, plan, duration, cuts)
        check_hidden(r, plan, camera, notes.get("hidden_regions", []))
        check_events(r, plan, duration, cuts)
        check_mattes(r, plan, phrases, duration)
        check_scenes(r, plan, duration, cuts)
        check_graphics(r, plan, phrases, camera, read(args.face).get("samples", []) if args.face else [], duration)
        if args.public:
            check_files(r, plan, args.public)
    for w in r.warnings:
        print(f"[validate] warning  {w}")
    for e in r.errors:
        print(f"[validate] ERROR    {e}")
    skipped = [name for name, given in (("words", args.words), ("notes", args.notes), ("public", args.public)) if not given]
    if skipped:
        print(f"[validate] not checked, no --{' / --'.join(skipped)} given")
    failed = bool(r.errors or (args.strict and r.warnings))
    print(f"[validate] {'FAILED' if failed else 'OK'}: {len(r.errors)} errors, {len(r.warnings)} warnings")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
