#!/usr/bin/env python3
"""Track the speaker's face through a video and recommend a keep-clear box.

Uses the YuNet detector through cv2.FaceDetectorYN (OpenCV 4.8+ and 5.x), on the
CPU, fully local. The 230 KB model (MIT licence) is downloaded once, checked
against a pinned SHA-256 and cached in <project>/models or <project>/work/models.

Output JSON (all boxes are {x, y, w, h} in source-video pixels):
  faceBox      recommended union including hair -> copy into edit_plan.json
  union.face   union of the bare detector boxes (forehead to chin)
  union.head   union of the per-frame boxes grown to include hair
  samples[]    {frame, score, face, head}; missingFrames lists samples with no face

Example:
  python face_track.py --input media/speaker.mp4 --out work/face.json --preview work/face.jpg
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/"
# Same weights; the 2026 export has dynamic input size, which OpenCV 5 prefers.
MODELS = {
    4: ("face_detection_yunet_2023mar.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    5: ("face_detection_yunet_2026may.onnx", "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0"),
}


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


def fetch_model(root: Path, name: str, sha256: str, url: str) -> Path:
    dirs = [root / "models", root / "work" / "models"]
    for d in dirs:
        for hit in (d / name, d / "yunet" / name):
            if hit.exists():
                return hit
    dest = (dirs[0] if dirs[0].is_dir() else dirs[1]) / "yunet" / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[face] Downloading {url} (MIT licence)", flush=True)
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        raise RuntimeError(f"Checksum mismatch for {name}: {got}")
    dest.write_bytes(data)
    return dest


def as_box(x0: float, y0: float, x1: float, y1: float, w: int, h: int) -> dict[str, int]:
    x0, y0 = max(0, int(np.floor(x0))), max(0, int(np.floor(y0)))
    x1, y1 = min(w, int(np.ceil(x1))), min(h, int(np.ceil(y1)))
    return {"x": x0, "y": y0, "w": max(0, x1 - x0), "h": max(0, y1 - y0)}


def pick(dets: np.ndarray, prev: np.ndarray | None) -> np.ndarray:
    """Largest confident face; when several are similar, the one nearest the last pick."""
    area = dets[:, 2] * dets[:, 3]
    pool = dets[area > 0.5 * area.max()]
    if prev is None or len(pool) == 1:
        return pool[np.argmax(pool[:, 2] * pool[:, 3])]
    centre = pool[:, :2] + pool[:, 2:4] / 2
    return pool[np.argmin(np.linalg.norm(centre - (prev[:2] + prev[2:4] / 2), axis=1))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=None, help="Default: <project>/work/face.json")
    ap.add_argument("--project-root", type=Path, default=None)
    ap.add_argument("--model", type=Path, default=None, help="Use a local YuNet .onnx instead of downloading.")
    ap.add_argument("--step", type=int, default=3, help="Detect on every Nth frame. Default: 3.")
    ap.add_argument("--min-score", type=float, default=0.7)
    ap.add_argument(
        "--hair", default="0.50,0.30,0.30,0.05",
        help="Growth from face box to whole head: top,left,right,bottom as fractions of the face "
        "height (top, bottom) and width (left, right). Check the preview; raise top for tall hair.",
    )
    ap.add_argument("--preview", type=Path, default=None, help="Optional contact sheet with the boxes drawn.")
    args = ap.parse_args()

    if not args.input.exists():
        print(f"[face] Error: input not found: {args.input}", file=sys.stderr)
        return 1
    root = resolve_project_root(args.project_root)
    out = args.out or root / "work" / "face.json"
    top, left, right, bottom = (float(v) for v in args.hair.split(","))
    name, sha = MODELS[5 if int(cv2.__version__.split(".")[0]) >= 5 else 4]
    model = args.model or fetch_model(root, name, sha, ZOO + name)

    cap = cv2.VideoCapture(str(args.input))
    fps = cap.get(cv2.CAP_PROP_FPS)
    det = None
    prev = None
    boxes, scores, frames, missing, thumbs = [], [], [], [], []
    n = W = H = 0
    while cap.grab():
        if n % max(1, args.step) == 0:
            ok, img = cap.retrieve()
            if not ok:
                break
            if det is None:
                H, W = img.shape[:2]
                k = min(1.0, 960 / max(H, W))  # YuNet is trained for faces up to about 300 px
                size = (round(W * k), round(H * k))
                det = cv2.FaceDetectorYN.create(str(model), "", size, args.min_score, 0.3, 50)
            small = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
            _, found = det.detect(small)
            if found is None or len(found) == 0:
                missing.append(n)
            else:
                prev = pick(found, prev)
                x, y, w, h = prev[:4] * np.array([W / size[0], H / size[1]] * 2)
                boxes.append((x, y, x + w, y + h))
                scores.append(float(prev[-1]))
                frames.append(n)
                if args.preview:
                    thumbs.append(small)
        n += 1
    cap.release()
    if not boxes:
        print("[face] Error: no face found; lower --min-score or check the video.", file=sys.stderr)
        return 1

    raw = np.array(boxes)
    # A 3-sample median drops single-sample detector glitches and keeps real movement.
    pad = np.pad(raw, ((1, 1), (0, 0)), mode="edge")
    face = np.median(np.stack([pad[:-2], pad[1:-1], pad[2:]]), axis=0)
    fw, fh = face[:, 2] - face[:, 0], face[:, 3] - face[:, 1]
    head = np.stack(
        [face[:, 0] - left * fw, face[:, 1] - top * fh, face[:, 2] + right * fw, face[:, 3] + bottom * fh], axis=1
    )

    def union(b: np.ndarray) -> dict[str, int]:
        return as_box(b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max(), W, H)

    result = {
        "version": 1,
        "video": {"width": W, "height": H, "fps": round(fps, 4), "frames": n},
        "detector": {"model": Path(model).name, "step": args.step, "minScore": args.min_score, "hairMargins": [top, left, right, bottom]},
        "faceBox": union(head),
        "union": {"face": union(face), "head": union(head)},
        "coverage": round(len(frames) / (len(frames) + len(missing)), 4),
        "missingFrames": missing,
        "samples": [
            {"frame": f, "score": round(s, 3), "face": as_box(*face[i], W, H), "head": as_box(*head[i], W, H)}
            for i, (f, s) in enumerate(zip(frames, scores))
        ],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result), encoding="utf-8")

    if args.preview:
        # Show the extremes, which decide the union, plus evenly spaced samples.
        ids = {int(head[:, 0].argmin()), int(head[:, 1].argmin()), int(head[:, 2].argmax()), int(head[:, 3].argmax())}
        ids |= set(np.linspace(0, len(frames) - 1, 8).astype(int).tolist())
        k = thumbs[0].shape[1] / W
        tiles = []
        for i in sorted(ids):
            im = thumbs[i].copy()
            for b, col in ((face[i], (0, 255, 255)), (head[i], (0, 255, 0))):
                p = [int(v * k) for v in b]
                cv2.rectangle(im, (p[0], p[1]), (p[2], p[3]), col, 2)
            u = result["faceBox"]
            cv2.rectangle(im, (int(u["x"] * k), int(u["y"] * k)), (int((u["x"] + u["w"]) * k), int((u["y"] + u["h"]) * k)), (255, 0, 255), 2)
            cv2.putText(im, str(frames[i]), (8, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
            tiles.append(cv2.resize(im, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA))
        while len(tiles) % 6:
            tiles.append(np.zeros_like(tiles[0]))
        args.preview.parent.mkdir(parents=True, exist_ok=True)
        ok, enc = cv2.imencode(".jpg", np.vstack([np.hstack(tiles[r : r + 6]) for r in range(0, len(tiles), 6)]))
        args.preview.write_bytes(enc.tobytes())

    print(f"[face] {len(frames)} hits, {len(missing)} misses over {n} frames -> {out}")
    print(f"[face] faceBox (hair included): {result['faceBox']} | bare face union: {result['union']['face']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
