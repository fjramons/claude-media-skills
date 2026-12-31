#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "faster-whisper>=1.1,<2",
#   "nvidia-cublas-cu12>=12,<13; sys_platform == 'linux' and platform_machine == 'x86_64'",
#   "nvidia-cudnn-cu12>=9,<10; sys_platform == 'linux' and platform_machine == 'x86_64'",
# ]
# ///
"""Transcribe an audio or video file with faster-whisper (GPU when available).

Usage:
  uv run --script transcribe.py FILE [options]
  uv run --script transcribe.py --check

Writes, next to the original and with the same base name (or in --output-dir / --name):
  .txt   clean text in paragraphs
  .srt   subtitles
  .vtt   WebVTT subtitles
  .json  language, segments and per-word timings

Last line: `RESULT_OK {json}` with the output paths and run data.
--check prints the environment status and a final `STATUS ok|degraded|missing` line.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

TAG = "[transcribe]"
FORMATS = ("txt", "srt", "vtt", "json")
DEFAULT_MODEL = "large-v3-turbo"
# Approximate download sizes of the CTranslate2 models (Hugging Face).
MODEL_SIZES = {
    "tiny": "75 MB", "base": "145 MB", "small": "480 MB", "medium": "1.5 GB",
    "large-v3-turbo": "1.6 GB", "turbo": "1.6 GB", "large-v3": "3.1 GB", "large-v2": "3.1 GB",
}

SKILL_DIR = Path(__file__).resolve().parent.parent
PLUGIN_DIR = SKILL_DIR.parent.parent

# Well punctuated opening text per language. Without it, large-v3-turbo tends to
# return everything lower-case and unpunctuated, which spoils paragraphs and subtitles.
PROMPTS = {
    "es": "Hola, ¿qué tal? Bien, gracias. Bueno, vamos a empezar.",
    "en": "Hello, how are you? Fine, thanks. Okay, let's get started.",
    "ca": "Hola, com estàs? Bé, gràcies. Bé, comencem.",
    "fr": "Bonjour, comment ça va ? Très bien, merci. Bon, on commence.",
    "pt": "Olá, tudo bem? Tudo, obrigado. Bom, vamos começar.",
    "it": "Ciao, come stai? Bene, grazie. Allora, cominciamo.",
    "de": "Hallo, wie geht's? Gut, danke. Also, fangen wir an.",
}


def die(msg, code=1):
    print(f"{TAG} ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"{TAG} WARNING: {msg}", file=sys.stderr)


# ---------------------------------------------------------------- CUDA libs
def _ensure_cuda_libs():
    """The CUDA libraries from the nvidia-* wheels are not on the loader path.
    CTranslate2 finds them with dlopen, so add them to LD_LIBRARY_PATH and
    re-exec the process (the loader reads the variable at start-up).
    No-op when the wheels are absent (macOS, ARM, non-NVIDIA installs)."""
    if os.environ.get("_TRANSCRIBE_CUDA_LIBS") == "1" or not sys.platform.startswith("linux"):
        return
    dirs = []
    try:
        import nvidia  # namespace package of the wheels

        for base in nvidia.__path__:
            for sub in ("cublas", "cudnn"):
                d = Path(base) / sub / "lib"
                if d.is_dir():
                    dirs.append(str(d))
    except ImportError:
        pass
    if not dirs:
        return
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = ":".join(dirs + [env.get("LD_LIBRARY_PATH", "")]).rstrip(":")
    env["_TRANSCRIBE_CUDA_LIBS"] = "1"
    os.execve(sys.executable, [sys.executable] + sys.argv, env)


def cuda_device_count():
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count()
    except Exception:  # noqa: BLE001
        return 0


# ---------------------------------------------------------------- helpers
def ts(sec, sep=","):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def split_lines(text, max_chars):
    """Split a text into at most 2 balanced lines."""
    if len(text) <= max_chars:
        return [text]
    words = text.split()
    best, best_diff = None, None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if len(a) <= max_chars and len(b) <= max_chars:
            diff = abs(len(a) - len(b))
            if best_diff is None or diff < best_diff:
                best, best_diff = [a, b], diff
    return best or [text]


def build_cues(segments, max_chars=42, max_lines=2, max_dur=6.0, gap=0.6):
    """Group words into readable subtitles: cut on length, duration, pauses
    and sentence ends."""
    limit = max_chars * max_lines
    cues, current = [], []

    def close():
        if current:
            text = " ".join(w["word"].strip() for w in current).strip()
            if text:
                cues.append({"start": current[0]["start"], "end": current[-1]["end"], "text": text})
            current.clear()

    for seg in segments:
        words = seg.get("words") or [{"start": seg["start"], "end": seg["end"], "word": seg["text"]}]
        for w in words:
            if current:
                new_text = " ".join(x["word"].strip() for x in current + [w])
                pause = w["start"] - current[-1]["end"]
                if pause > gap:
                    close()
                elif len(new_text) > limit or w["end"] - current[0]["start"] > max_dur:
                    # prefer cutting at the last comma or full stop if the block stays reasonable
                    cut = None
                    for i in range(len(current) - 1, 0, -1):
                        if current[i]["word"].strip()[-1:] in ",.;:?!…" and \
                                len(" ".join(x["word"].strip() for x in current[:i + 1])) >= limit * 0.4:
                            cut = i + 1
                            break
                    if cut and cut < len(current):
                        rest = current[cut:]
                        del current[cut:]
                        close()
                        current.extend(rest)
                    else:
                        close()
            current.append(w)
            if w["word"].strip()[-1:] in ".?!…" and len(" ".join(x["word"] for x in current)) > max_chars / 2:
                close()
        # Whisper segments usually end a sentence: do not force a cut
    close()
    # avoid overlaps and subtitles that are too short
    for i, c in enumerate(cues):
        c["end"] = max(c["end"], c["start"] + 0.8)
        if i + 1 < len(cues):
            c["end"] = min(c["end"], cues[i + 1]["start"])
        c["lines"] = split_lines(c["text"], max_chars)
    return cues


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{ts(c['start'])} --> {ts(c['end'])}\n" + "\n".join(c["lines"]) + "\n\n")


def write_vtt(cues, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for c in cues:
            f.write(f"{ts(c['start'], '.')} --> {ts(c['end'], '.')}\n" + "\n".join(c["lines"]) + "\n\n")


def write_txt(segments, path, paragraph_pause=1.5, max_paragraph=600):
    paragraphs, current, prev_end = [], [], None
    for s in segments:
        t = s["text"].strip()
        if not t:
            continue
        new = prev_end is not None and (s["start"] - prev_end > paragraph_pause
                                        or sum(len(x) for x in current) > max_paragraph)
        if new and current:
            paragraphs.append(" ".join(current))
            current = []
        current.append(t)
        prev_end = s["end"]
    if current:
        paragraphs.append(" ".join(current))
    Path(path).write_text("\n\n".join(paragraphs) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- core
def decode_audio(path, sr=16000):
    """Extract the audio with ffmpeg as float32 mono 16 kHz. This avoids
    faster-whisper's internal decoder (PyAV), which breaks with new PyAV
    versions, and accepts any format ffmpeg understands (videos included)."""
    import numpy as np

    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path),
           "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True).stdout
    except FileNotFoundError:
        die("ffmpeg not found in PATH", 5)
    except subprocess.CalledProcessError as e:
        die(f"ffmpeg could not read the audio: {e.stderr.decode(errors='replace')[-500:]}")
    audio = np.frombuffer(out, dtype=np.float32)
    if audio.size == 0:
        die("the file has no audio track")
    return audio


def load_model(name, device):
    from faster_whisper import WhisperModel

    attempts = []
    if device == "cuda" or (device == "auto" and cuda_device_count() > 0):
        attempts.append(("cuda", "float16"))
    if device in ("auto", "cpu"):
        attempts.append(("cpu", "int8"))
    if device == "auto" and len(attempts) == 1:
        warn("no usable CUDA GPU: using the CPU (int8), which is much slower")
    last = None
    for dev, ct in attempts:
        try:
            m = WhisperModel(name, device=dev, compute_type=ct)
            return m, dev, ct
        except Exception as e:  # noqa: BLE001
            last = e
            warn(f"could not use {dev} ({ct}): {e}")
            if dev == "cuda" and device == "auto":
                warn("falling back to the CPU (int8), which is much slower")
    die(f"loading the model: {last}")


# ---------------------------------------------------------------- check
def hf_cache_dir():
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    if os.environ.get("HF_HOME"):
        return Path(os.environ["HF_HOME"]) / "hub"
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "huggingface" / "hub"


def model_repo(name):
    if "/" in name:
        return name
    try:
        from faster_whisper.utils import _MODELS

        return _MODELS.get(name, f"Systran/faster-whisper-{name}")
    except Exception:  # noqa: BLE001
        return f"Systran/faster-whisper-{name}"


def model_cached(name):
    if Path(name).is_dir():
        return True
    snaps = hf_cache_dir() / ("models--" + model_repo(name).replace("/", "--")) / "snapshots"
    return any(snaps.glob("*/model.bin")) if snaps.is_dir() else False


def setup_status():
    try:
        sys.dont_write_bytecode = True  # nothing is written inside the plugin
        sys.path.insert(0, str(PLUGIN_DIR / "scripts" / "lib"))
        import mediaconfig as mc

        done = mc.get("SETUP_DONE_TRANSCRIBE")
        lim = mc.get("ACCEPTED_LIMITATIONS_TRANSCRIBE")
        return (f"done {done} limitations={lim or 'none'}" if done else "pending"), lim
    except Exception as e:  # noqa: BLE001
        return f"unknown ({e})", ""


def check(model):
    status = "ok"
    print(f"platform: {sys.platform} {os.uname().machine if hasattr(os, 'uname') else ''}".rstrip())
    print(f"python: {sys.version.split()[0]}")
    uv = shutil.which("uv")
    print(f"uv: {uv or 'MISSING'}")
    ff = shutil.which("ffmpeg")
    if ff:
        try:
            v = subprocess.run([ff, "-version"], capture_output=True, text=True).stdout.split("\n")[0]
        except Exception:  # noqa: BLE001
            v = "?"
        print(f"ffmpeg: {ff} ({v})")
    else:
        print("ffmpeg: MISSING")
        status = "missing"
    try:
        import faster_whisper

        print(f"faster-whisper: {faster_whisper.__version__}")
    except Exception as e:  # noqa: BLE001
        print(f"faster-whisper: MISSING ({e})")
        status = "missing"
    n = cuda_device_count()
    cuda_ok = False
    if n > 0:
        try:
            import ctranslate2

            cuda_ok = "float16" in ctranslate2.get_supported_compute_types("cuda")
        except Exception:  # noqa: BLE001
            cuda_ok = False
    print(f"cuda: {'usable' if cuda_ok else 'not usable'} (devices={n})")
    dev, ct = ("cuda", "float16") if cuda_ok else ("cpu", "int8")
    print(f"device (auto): {dev}/{ct}")
    state, lim = setup_status()
    if not cuda_ok:
        print("note: CPU transcription is much slower than real time on long files")
        if sys.platform == "darwin":
            print("note: on Apple Silicon, mlx-whisper is a faster optional alternative (not used by this script)")
        if status == "ok" and "no-gpu" not in [x.strip() for x in lim.split(",")]:
            status = "degraded"
    print(f"model cache: {hf_cache_dir()}")
    cached = model_cached(model)
    print(f"model {model}: {'downloaded' if cached else 'NOT downloaded'}"
          + ("" if cached else f" (download ~{MODEL_SIZES.get(model, 'unknown size')} on first use)"))
    print(f"setup: {state}")
    print(f"STATUS {status}")
    return {"ok": 0, "degraded": 1, "missing": 5}[status]


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path, nargs="?")
    ap.add_argument("--check", action="store_true", help="report the environment and exit")
    ap.add_argument("--formats", default=",".join(FORMATS),
                    help="comma list of: txt,srt,vtt,json (default: all)")
    ap.add_argument("--language", default=None, help="ISO code (es, en…); auto-detected by default")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    ap.add_argument("--output-dir", type=Path, default=None,
                    help="output folder (default: the folder of the original file)")
    ap.add_argument("--name", default=None, help="output base name (default: the original's)")
    ap.add_argument("--max-chars", type=int, default=42, help="characters per subtitle line")
    ap.add_argument("--force", action="store_true", help="overwrite existing outputs")
    ap.add_argument("--no-vad", action="store_true", help="do not filter silences (VAD)")
    ap.add_argument("--prompt", default="", help="proper names or technical terms that must be spelled right")
    a = ap.parse_args()

    if a.check:
        _ensure_cuda_libs()
        sys.exit(check(a.model))
    if a.file is None:
        ap.print_usage(sys.stderr)
        die("FILE is required (or use --check)", 2)

    src = a.file.expanduser().resolve()
    if not src.is_file():
        die(f"not found: {src}", 2)
    formats = [f.strip().lower() for f in a.formats.split(",") if f.strip()]
    bad = set(formats) - set(FORMATS)
    if bad:
        die(f"unknown formats: {', '.join(sorted(bad))}", 2)

    folder = a.output_dir.expanduser().resolve() if a.output_dir else src.parent
    folder.mkdir(parents=True, exist_ok=True)
    base = folder / (a.name or src.stem)
    paths = {f: Path(f"{base}.{f}") for f in formats}
    existing = [str(p) for p in paths.values() if p.exists()]
    if existing and not a.force:
        die("outputs already exist (use --force to overwrite):\n  " + "\n  ".join(existing))

    _ensure_cuda_libs()
    if not model_cached(a.model):
        warn(f"model {a.model} is not in the cache: downloading ~{MODEL_SIZES.get(a.model, '?')}")
    t0 = time.time()
    model, dev, ct = load_model(a.model, a.device)
    t_load = time.time() - t0

    t1 = time.time()
    audio = decode_audio(src)
    language = a.language
    if not language:
        try:
            language, _, _ = model.detect_language(audio)
        except Exception:  # noqa: BLE001 (older versions)
            language = None
    prompt = " ".join(x for x in (PROMPTS.get(language or "", ""), a.prompt) if x) or None
    segs_iter, info = model.transcribe(
        audio, language=language, word_timestamps=True, initial_prompt=prompt,
        vad_filter=not a.no_vad, beam_size=5,
    )
    print(f"{TAG} language: {info.language} (p={info.language_probability:.2f}); "
          f"duration {info.duration:.1f}s; device {dev}/{ct}", file=sys.stderr)
    segments, last_note = [], 0.0
    for s in segs_iter:
        segments.append({
            "start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip(),
            "words": [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word,
                       "prob": round(w.probability, 3)} for w in (s.words or [])],
        })
        if info.duration and time.time() - last_note > 10:
            last_note = time.time()
            print(f"{TAG} {100 * s.end / info.duration:5.1f}%", file=sys.stderr, flush=True)
    t_trans = time.time() - t1

    cues = build_cues(segments, max_chars=a.max_chars)
    if "txt" in paths:
        write_txt(segments, paths["txt"])
    if "srt" in paths:
        write_srt(cues, paths["srt"])
    if "vtt" in paths:
        write_vtt(cues, paths["vtt"])
    if "json" in paths:
        paths["json"].write_text(json.dumps({
            "file": str(src), "language": info.language,
            "language_probability": round(info.language_probability, 3), "duration": round(info.duration, 3),
            "model": a.model, "device": dev, "compute_type": ct,
            "segments": segments,
        }, ensure_ascii=False, indent=1), encoding="utf-8")

    summary = {
        "outputs": {k: str(v) for k, v in paths.items()}, "language": info.language,
        "audio_duration_s": round(info.duration, 1), "load_seconds": round(t_load, 1),
        "transcription_seconds": round(t_trans, 1), "device": dev, "compute_type": ct,
        "speed_x": round(info.duration / t_trans, 1) if t_trans else None,
        "subtitles": len(cues),
    }
    print("RESULT_OK " + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
