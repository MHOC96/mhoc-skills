#!/usr/bin/env python3
"""Check that this computer has what the skill needs. Read-only: it changes nothing.

    python doctor.py --project remotion --models models

Run it with the Python that will run the other scripts, because it checks the
packages of that Python. Each missing item comes with the command that fixes it.
Exit code 1 when something required is missing. Standard library only.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

WINDOWS = platform.system() == "Windows"
MAC = platform.system() == "Darwin"
MIN_NODE = 18
MIN_PYTHON = (3, 10)
NEED_GB, ENOUGH_GB = 5, 15
RVM_ONNX = "rvm_resnet50_fp32.onnx"  # the default of matte_rvm.py
RVM_HOME = "https://github.com/PeterL1n/RobustVideoMatting"

# import name, pip name, required, what it is for
PACKAGES = [
    ("numpy", "numpy", True, "QA, matting and audio analysis"),
    ("PIL", "pillow", True, "contact sheets"),
    ("av", "av", False, "matting and colour analysis"),
    ("faster_whisper", "faster-whisper", False, "transcription"),
    ("torch", "torch", False, "Sinhala transcription, word alignment, and matting on an NVIDIA card"),
    ("transformers", "transformers", False, "Sinhala transcription, word alignment and full-body cut-outs"),
    ("torchvision", "torchvision", False, "full-body cut-outs for background scenes (matte_rvm.py --body-points)"),
    ("soundfile", "soundfile", False, "word alignment and audio analysis"),
    ("onnxruntime", "onnxruntime", False, "matting without an NVIDIA graphics card"),
    ("tqdm", "tqdm", False, "matting progress"),
    ("cv2", "opencv-python-headless", False, "face box measurement"),
]
FFMPEG_NEEDS = {
    "encoders": {"libx264": "final video", "aac": "final audio", "libvpx-vp9": "transparent speaker clips"},
    "filters": {"loudnorm": "loudness mastering", "alimiter": "peak limiting", "silencedetect": "pause detection"},
}


class Doctor:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str]] = []

    def ok(self, name: str, detail: str) -> None:
        self.rows.append(("ok", name, detail, ""))

    def missing(self, name: str, detail: str, fix: str, required: bool = True) -> None:
        self.rows.append(("MISSING" if required else "optional", name, detail, fix))

    def note(self, name: str, detail: str) -> None:
        self.rows.append(("info", name, detail, ""))


def run(cmd: list[str], timeout: int = 30) -> str | None:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout + done.stderr if done.returncode == 0 else None


def quoted(path: str | Path) -> str:
    return f'"{path}"' if " " in str(path) else str(path)


def check_python(d: Doctor) -> None:
    version = platform.python_version()
    where = "virtual environment" if sys.prefix != sys.base_prefix else "system Python"
    if sys.version_info < MIN_PYTHON:
        d.missing("Python", f"{version} is too old", f"Install Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer from https://www.python.org/downloads/")
    else:
        d.ok("Python", f"{version} ({where})")
    # The py launcher only finds system Pythons, so the fix always names this one.
    pip = f"{quoted(sys.executable)} -m pip install"
    if importlib.util.find_spec("pip") is None and shutil.which("uv"):
        pip = f"uv pip install --python {quoted(sys.executable)}"
    for module, package, required, use in PACKAGES:
        if importlib.util.find_spec(module) is None:
            d.missing(f"Python package {package}", f"needed for {use}", f"{pip} {package}", required)
            continue
        try:
            d.ok(f"Python package {package}", importlib.metadata.version(package))
        except importlib.metadata.PackageNotFoundError:
            d.ok(f"Python package {package}", "installed")


def check_ffmpeg(d: Doctor, folder: Path | None) -> None:
    exe = ".exe" if WINDOWS else ""
    install = "winget install Gyan.FFmpeg" if WINDOWS else "brew install ffmpeg" if MAC else "sudo apt install ffmpeg"
    tools = {}
    for name in ("ffmpeg", "ffprobe"):
        given = folder / f"{name}{exe}" if folder else None
        path = str(given) if given and given.is_file() else shutil.which(name)
        out = run([path, "-version"]) if path else None
        if not out:
            fix = f"{install}   (or unpack a full build and put its bin folder on PATH)"
            if folder and not (given and given.is_file()):
                fix = f"Check --ffmpeg-dir: {folder} has no {name}{exe}. Or: {install}"
            d.missing(name, "not found" if not path else f"found at {path} but it does not start", fix)
            continue
        tools[name] = path
        found = re.search(r"version (\S+)", out)
        d.ok(name, f"{found[1] if found else 'installed'} at {path}")
    if "ffmpeg" not in tools:
        return
    for kind, needs in FFMPEG_NEEDS.items():
        listed = run([tools["ffmpeg"], "-hide_banner", f"-{kind}"]) or ""
        lost = [f"{n} ({use})" for n, use in needs.items() if not re.search(rf"\s{re.escape(n)}\s", listed)]
        if lost:
            d.missing(f"ffmpeg {kind}", f"this build lacks {', '.join(lost)}", f"Install a full build: {install}")
        else:
            d.ok(f"ffmpeg {kind}", ", ".join(needs))


def check_node(d: Doctor, project: Path | None) -> None:
    fix = ("winget install OpenJS.NodeJS.LTS" if WINDOWS else "brew install node" if MAC else "https://nodejs.org/en/download")
    node = shutil.which("node")
    out = run([node, "--version"]) if node else None
    if not out:
        d.missing("Node.js", "not found", fix)
    elif int(re.sub(r"\D.*", "", out.strip().lstrip("v")) or 0) < MIN_NODE:
        d.missing("Node.js", f"{out.strip()} is too old for Remotion", fix)
    else:
        d.ok("Node.js", out.strip())
    if not (shutil.which("npm") or shutil.which("npm.cmd")):
        d.missing("npm", "not found", fix)
    if project is None:
        d.note("Remotion project", "not checked; pass --project <folder with package.json>")
        return
    if not (project / "package.json").is_file():
        d.missing("Remotion project", f"no package.json in {project}", "Copy the skill's templates/remotion-starter there first, then run npm install in it")
        return
    install = f"cd {quoted(project)} && npm install"
    try:
        wanted = json.loads((project / "package.json").read_text(encoding="utf-8"))
        remotion = json.loads((project / "node_modules/remotion/package.json").read_text(encoding="utf-8"))["version"]
    except FileNotFoundError:
        d.missing("Remotion", "packages are not installed", install)
        return
    except (json.JSONDecodeError, KeyError):
        d.missing("Remotion", "package.json cannot be read", f"Repair {project / 'package.json'}, then: {install}")
        return
    versions, lost = set(), []
    for name in {**wanted.get("dependencies", {}), **wanted.get("devDependencies", {})}:
        path = project / "node_modules" / name / "package.json"
        if not path.is_file():
            lost.append(name)
        elif name == "remotion" or name.startswith("@remotion/"):
            versions.add(json.loads(path.read_text(encoding="utf-8"))["version"])
    if lost:
        d.missing("npm packages", f"not installed: {', '.join(lost)}", install)
    if len(versions) > 1:
        d.missing("Remotion", f"mixed versions {', '.join(sorted(versions))}; they must match", f"cd {quoted(project)} && npx remotion upgrade")
    elif not lost:
        d.ok("Remotion", remotion)
    folder = project / "node_modules/.remotion/chrome-headless-shell"
    pattern = "chrome-headless-shell*.exe" if WINDOWS else "chrome-headless-shell"
    if any(p.is_file() for p in folder.rglob(pattern)) if folder.is_dir() else False:
        d.ok("Remotion browser", "Chrome Headless Shell installed")
    else:
        d.missing("Remotion browser", "Chrome Headless Shell is not downloaded yet", f"cd {quoted(project)} && npx remotion browser ensure")


def check_internet(d: Doctor) -> None:
    """Caption fonts are fetched from Google Fonts while rendering."""
    lost = []
    for url in ("https://fonts.googleapis.com/css2?family=Anton", "https://fonts.gstatic.com/"):
        try:
            urllib.request.urlopen(url, timeout=8).close()
        except urllib.error.HTTPError:
            pass  # the server answered, so it can be reached
        except (OSError, ValueError):
            lost.append(url.split("/")[2])
    if lost:
        d.missing("Internet", f"cannot reach {', '.join(lost)}; caption fonts are downloaded while rendering",
                  f"Connect to the internet, or allow {' and '.join(lost)} in the firewall or proxy (HTTPS_PROXY)")
    else:
        d.ok("Internet", "Google Fonts can be reached")


def memory_gb() -> float | None:
    try:
        if WINDOWS:
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("total", "free", "ptotal", "pfree", "vtotal", "vfree", "ext")]
            s = Status()
            s.length = ctypes.sizeof(s)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return s.total / 1024**3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (AttributeError, OSError, ValueError):
        return None


def check_machine(d: Doctor, work: Path) -> None:
    where = work.resolve()
    while not where.exists() and where != where.parent:
        where = where.parent
    free = shutil.disk_usage(where).free / 1024**3
    if free < NEED_GB:
        d.missing("Disk space", f"only {free:.1f} GB free at {where}", f"Free up at least {NEED_GB} GB, or use a work folder on another drive")
    elif free < ENOUGH_GB:
        d.missing("Disk space", f"{free:.1f} GB free at {where}; models and frames can need {ENOUGH_GB} GB", "Free up some space before downloading models", False)
    else:
        d.ok("Disk space", f"{free:.0f} GB free")
    cores, ram = os.cpu_count() or 1, memory_gb()
    small = cores <= 8 or (ram is not None and ram < 12)
    d.note("Processor and memory", f"{cores} threads" + (f", {ram:.0f} GB" if ram else "") +
           ("; render with --concurrency=1" if small else f"; render with --concurrency={max(2, cores // 2)}"))


def check_models(d: Doctor, models: Path | None) -> None:
    gpu, torch_cuda = None, False
    if importlib.util.find_spec("torch") is not None:
        try:
            import torch
            if torch.cuda.is_available():
                gpu, torch_cuda = torch.cuda.get_device_name(0), True
            elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                gpu = "Apple GPU"
        except Exception as err:  # a broken install must not stop the report
            d.missing("PyTorch", f"installed but does not start: {err}", f"{quoted(sys.executable)} -m pip install --force-reinstall torch", False)
    smi = shutil.which("nvidia-smi")
    if gpu:
        d.ok("GPU", gpu)
    elif smi and run([smi]):
        d.missing("GPU", "NVIDIA card found but PyTorch cannot use it", "Install the CUDA build: https://pytorch.org/get-started/locally/", False)
    else:
        d.note("GPU", "none usable; everything works on the processor, only transcription and matting are slower")
    if models is None:
        d.note("Models", "not checked; pass --models <folder>")
        return
    files = [p for p in models.rglob("*") if p.is_file()] if models.is_dir() else []
    weights = [p for p in files if p.suffix in (".pth", ".pt", ".onnx", ".bin", ".safetensors")]
    if weights:
        d.ok("Models", f"{len(weights)} weight files, {sum(p.stat().st_size for p in weights) / 1024**3:.1f} GB in {models}")
    else:
        d.note("Models", f"none in {models} yet; the scripts say what to download when they need it")
    check_matting(d, models, torch_cuda)


def check_matting(d: Doctor, models: Path, torch_cuda: bool) -> None:
    """Same choice and same places as matte_rvm.py: PyTorch on an NVIDIA card, ONNX everywhere else."""
    def find(name: str) -> Path | None:
        return next((p for p in (models / name, models / "rvm" / name) if p.exists()), None)

    name, onnx = "Matting model (RVM, GPL-3.0)", find(RVM_ONNX)
    if torch_cuda:
        lost = [n for n in ("rvm_code", "rvm_resnet50.pth") if not find(n)]
        if lost:
            d.missing(name, f"the NVIDIA engine lacks {' and '.join(lost)}; only needed to cut out the speaker",
                      f"Run matte_rvm.py with --engine onnx, or get them from {RVM_HOME} into {models}", False)
        else:
            d.ok(name, "PyTorch model for the NVIDIA card")
    elif onnx:
        d.ok(name, str(onnx))
    else:
        d.note(name, f"{RVM_ONNX} is not here yet; matte_rvm.py downloads it (about 100 MB) when it first needs it")


def main() -> int:
    ap = argparse.ArgumentParser(description="Check dependencies. Changes nothing.")
    ap.add_argument("--project", type=Path, help="Remotion project folder")
    ap.add_argument("--models", type=Path, help="folder with downloaded models")
    ap.add_argument("--work", type=Path, default=Path("."), help="folder where frames and renders go")
    ap.add_argument("--ffmpeg-dir", type=Path, help="folder with ffmpeg and ffprobe, when they are not on PATH")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args()
    d = Doctor()
    check_python(d)
    check_ffmpeg(d, args.ffmpeg_dir)
    check_node(d, args.project.resolve() if args.project else None)
    check_internet(d)
    check_machine(d, args.work)
    check_models(d, args.models)
    missing = [r for r in d.rows if r[0] == "MISSING"]
    if args.json:
        print(json.dumps([dict(zip(("status", "name", "detail", "fix"), r)) for r in d.rows], indent=1))
        return 1 if missing else 0
    for status, name, detail, fix in d.rows:
        print(f"[doctor] {status:8s} {name}: {detail}")
        if fix:
            print(f"[doctor]            fix: {fix}")
    print(f"[doctor] {'NOT READY' if missing else 'READY'}: {len(missing)} required items missing, "
          f"{sum(r[0] == 'optional' for r in d.rows)} optional")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
