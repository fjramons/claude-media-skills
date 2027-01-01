"""What the media-skills leave on disk, and how to remove it. Standard library only.

Three kinds:
  leftover   working folders of a run that was cut short: safe to remove without asking
  download   engines and models fetched on demand: ask the user; they are downloaded again if needed
  shared     models that other programs may also use, or the user's own files: only shown
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

import mediaconfig

BASE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
CACHE = BASE / "claude-media-skills"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "claude-media-skills"
HUB = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME") or BASE / "huggingface") / "hub")
PLUGIN = Path(__file__).resolve().parents[2]
KEEP = "MEDIA_KEEP_DOWNLOADS"
STALE = 3600  # a working folder untouched for an hour does not belong to a running job
DOWNLOADS = {  # id: (skill, what it is, folders or files)
    "demucs": ("audio", "Demucs with PyTorch, to separate voice and music", [CACHE / "demucs"]),
    "rembg": ("image", "rembg with its models, to remove backgrounds", [CACHE / "image" / "rembg"]),
    "rvm": ("kdenlive", "Robust Video Matting, to remove the background of a video", [CACHE / "rvm"]),
    "deepfilternet": ("audio", "DeepFilterNet, to remove noise from a voice", [DATA / "bin"]),
    "objects": ("blender", "lists of names of the free object libraries", [CACHE / "objects"]),
    "drama": ("voiceover", "Drama 3 with its model (saved reference voices are kept)", [CACHE / "drama3"]),
    "kokoro": ("voiceover", "Kokoro voices (their PyTorch packages, several GB, are in uv's cache and not counted)", [HUB / "models--hexgrad--Kokoro-82M"]),
}


def size(path, inside=None):
    """Bytes on disk; a file with several hard links counts once. Links are followed only when they
    stay in the folder `inside` (Hugging Face keeps the files of all models in one common store)."""
    seen, total = set(), 0
    todo = [path]
    while todo:
        p = todo.pop()
        try:
            st = os.lstat(p)
            if (st.st_dev, st.st_ino) in seen:
                continue
            seen.add((st.st_dev, st.st_ino))
            total += st.st_blocks * 512
            if os.path.islink(p):
                to = Path(os.path.realpath(p))
                if inside and to.is_relative_to(os.path.realpath(inside)):
                    todo.append(to)
            elif os.path.isdir(p):
                todo += [e.path for e in os.scandir(p)]
        except OSError:
            continue
    return total


def kept():
    return {x for x in mediaconfig.get(KEEP).split(",") if x}


def set_kept(ids):
    mediaconfig.set_value(KEEP, ",".join(sorted(ids)) or None)


def present(i):
    if i == "kokoro" and (CACHE / "voiceover" / "kokoro_installed").exists():
        return True
    return any(p.exists() and size(p) > 4096 for p in DOWNLOADS[i][2])


def leftovers():
    old = time.time() - STALE
    return [p for d, name in ((CACHE / "image", "job-*"), (CACHE / "audio", "audio-*"), (CACHE / "kdenlive", "bg-*")) if d.is_dir()
            for p in d.glob(name) if p.is_dir() and not p.is_symlink() and p.stat().st_mtime < old]


def report():
    items = []
    lost = leftovers()
    if lost:
        items.append({"id": "leftovers", "kind": "leftover", "mb": round(sum(map(size, lost)) / 1e6, 1), "what": "working folders of runs that were cut short", "paths": [str(p) for p in lost]})
    for i, (skill, what, paths) in DOWNLOADS.items():
        if present(i):
            items.append({"id": i, "kind": "download", "skill": skill, "mb": round(sum(size(p, HUB) for p in paths) / 1e6, 1), "what": what,
                          "keep": i in kept(), "paths": [str(p) for p in paths if p.exists()]})
    voices = Path(os.environ.get("PIPER_VOICES") or BASE / "piper-voices")
    shared = [("transcribe", "Whisper model", p) for p in sorted(HUB.glob("models--*faster-whisper*"))]
    shared += [("voiceover", "Piper voices", voices), ("image", "the user's own files saved through PhotoCraft",
               Path(mediaconfig.get("MEDIA_IMAGE_WORK_DIR") or DATA / "image-work"))]
    items += [{"kind": "shared", "skill": s, "mb": round(size(p, HUB) / 1e6, 1), "what": w, "paths": [str(p)]} for s, w, p in shared if p.is_dir() and any(p.iterdir())]
    return items


def offer(i):
    """For the result of a script that used a large download: what Claude should ask at the end, or None."""
    if i in kept() or not present(i):
        return None
    return {"id": i, "mb": round(sum(size(p, HUB) for p in DOWNLOADS[i][2]) / 1e6), "ask": f"keep it for next time, or delete it? media-cleanup keep {i} | remove {i}"}


def remove(i):
    """Remove one item; returns the bytes freed. Only the fixed paths above are ever touched."""
    if i == "kokoro":  # its packages live in uv's cache, which only voiceover knows how to clean
        before = size(HUB / "models--hexgrad--Kokoro-82M", HUB)
        r = subprocess.run(["uv", "run", "-q", "--script", str(PLUGIN / "skills/voiceover/scripts/voiceover.py"), "--clean-kokoro"], capture_output=True, text=True)
        if r.returncode:
            raise OSError(r.stderr.strip()[-300:])
        return before
    paths = leftovers() if i == "leftovers" else [p for p in DOWNLOADS[i][2] if p.exists() or p.is_symlink()]
    freed = 0
    for p in paths:
        if p.is_symlink():
            raise OSError(f"{p} is a link to another place; remove it by hand if you want")
        n = size(p)
        shutil.rmtree(p)
        freed += n
    return freed
