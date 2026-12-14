#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["piper-tts>=1.5,<2", "numpy>=1.24,<3"]
# ///
"""Text to speech (Spanish, English, ...) with Piper (CPU) or Kokoro (GPU when available, optional).

  uv run voiceover.py FILE.md|.txt [options]             # document -> audio next to the original
  uv run voiceover.py --text "Hello..." --output f.wav   # a sentence or a script
  uv run voiceover.py --list                             # default, favourite and installed voices
  uv run voiceover.py --remember en_F kokoro:af_heart    # add a voice to the user's favourites
  uv run voiceover.py --remember-pronunciation es AKS A-K-S [ENGINE]   # respell a word in the audio
  uv run voiceover.py --clean                            # delete extra voices and Kokoro
  uv run voiceover.py --check                            # environment status, last line STATUS ...

Voices: M, F, piper:<voice>[#speaker] or kokoro:<voice>. Resolution order:
--voice > project voices.json (--project or the output folder) > user voices.json
(<config dir>/voices.json) > plugin defaults (voices.default.json, read-only).
Output: WAV/MP3/Opus, mono 48 kHz, normalised to -16 LUFS, plus <base>.sentences.json with the
start and end of every sentence. Last line: RESULT_OK {json}.
Pronunciations: <config dir>/pronunciations.json < <project>/pronunciations.json respell whole
words in the audio only (per language, optionally per engine); .sentences.json keeps the text.
Exit codes: 0 ok, 1 failed, 2 usage, 3 needs a user decision (overwrite, Kokoro download),
5 a required tool (ffmpeg, uv) is missing.
"""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
PLUGIN_DIR = SKILL_DIR.parent.parent
sys.path.insert(0, str(PLUGIN_DIR / "scripts" / "lib"))
import mediaconfig  # noqa: E402

DEFAULT_VOICES = SCRIPT_DIR / "voices.default.json"      # read-only, ships with the plugin
USER_VOICES = mediaconfig.config_dir() / "voices.json"     # user preferences (--remember)
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
PIPER_DIR = Path(os.environ.get("PIPER_VOICES") or CACHE / "piper-voices")
KOKORO_MARK = CACHE / "claude-media-skills" / "voiceover" / "kokoro_installed"
KOKORO_PACKAGES = (
    "torch triton kokoro misaki spacy spacy-legacy spacy-loggers spacy-curated-transformers curated-transformers "
    "curated-tokenizers thinc blis en-core-web-sm espeakng-loader phonemizer-fork transformers sympy networkx "
    "cuda-bindings cuda-pathfinder cuda-toolkit nvidia-cublas nvidia-cuda-nvrtc nvidia-cuda-runtime nvidia-cuda-cupti "
    "nvidia-cuda-cccl nvidia-cudnn-cu13 nvidia-cufft nvidia-cufile nvidia-cusolver nvidia-cusparse "
    "nvidia-cusparselt-cu13 nvidia-nccl-cu13 nvidia-nvjitlink nvidia-nvshmem-cu13 nvidia-nvtx").split()


def kokoro_size():
    """Approximate first-install download for Kokoro on this platform."""
    system, machine = platform.system(), platform.machine().lower()
    if system == "Linux" and machine in ("x86_64", "amd64"):
        return ("~5.6 GB (PyTorch with its CUDA libraries + the 330 MB model; on Linux x86_64 the CUDA "
                "libraries are downloaded even without an NVIDIA GPU)")
    if system == "Darwin":
        return "~1-2 GB, estimate (PyTorch for macOS + the 330 MB model; Apple Silicon GPU via MPS)"
    return "~1-2 GB, estimate (PyTorch CPU build + the 330 MB model)"


def warn(*a):
    print("[voiceover]", *a, file=sys.stderr, flush=True)


def fail(msg, code=1):
    print(f"[voiceover] ERROR: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


# ------------------------------------------------------------------ text
def clean_markdown(t):
    t = re.sub(r"```.*?```", " ", t, flags=re.S)                 # code blocks
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)                  # images
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)               # links -> text
    t = re.sub(r"<[^>]+>", " ", t)                               # html
    lines = []
    raw = t.splitlines()
    for i, line in enumerate(raw):
        s = line.strip()
        nxt = raw[i + 1].strip() if i + 1 < len(raw) else ""
        if s.startswith("|") and re.match(r"^\|?\s*:?-{3,}", nxt):
            continue                                             # table header: not read
        if re.match(r"^\|?\s*:?-{3,}", s) or re.match(r"^[-*_]{3,}$", s):
            continue                                             # separators
        if s.startswith("|"):                                    # tables: each row is a sentence
            s = ", ".join(c.strip() for c in s.strip("|").split("|") if c.strip())
            s += "."
        s = re.sub(r"^#{1,6}\s*(.*)$", r"\1.", s)                # headings -> sentence
        s = re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", s)             # bullets
        s = re.sub(r"^>\s?", "", s)
        s = re.sub(r"[*_~]{1,3}([^*_~]+)[*_~]{1,3}", r"\1", s)    # emphasis
        lines.append(s)
    t = "\n".join(lines)
    t = re.sub(r"\.\.(\s|$)", r".\1", t)
    return t


def paragraphs(t):
    """Paragraphs -> sentences. Single lines of a list count as sentences."""
    res = []
    for p in re.split(r"\n\s*\n", t):
        sentences = []
        for line in p.splitlines():
            line = line.strip()
            if not line:
                continue
            if line[-1] not in ".!?…:;,)»\"'":
                line += "."
            sentences += [f.strip() for f in re.split(r"(?<=[.!?…])\s+(?=[\"«¿¡(A-ZÁÉÍÓÚÑ0-9])", line) if f.strip()]
        # join very short sentences to the previous one (sounds less choppy)
        joined = []
        for f in sentences:
            if joined and len(f) < 25 and len(joined[-1]) < 200:
                joined[-1] += " " + f
            else:
                joined.append(f)
        if joined:
            res.append(joined)
    return res


def detect_language(t):
    """Only tells Spanish from English. Pass --language for anything else or for short mixed texts."""
    words = re.findall(r"[a-záéíóúñü']+", t.lower())
    es = sum(w in {"el", "la", "de", "que", "y", "en", "los", "las", "del", "por", "con", "una", "para", "es", "se", "no"} for w in words)
    en = sum(w in {"the", "and", "of", "to", "is", "in", "that", "it", "for", "with", "on", "this", "we", "you", "are", "be"} for w in words)
    es += 3 * len(re.findall(r"[áéíóúñ¿¡]", t))
    return "es" if es >= en else "en"


# ------------------------------------------------------------------ voices
def _read_json(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as e:
        warn(f"WARNING: ignoring unreadable {p}: {e}")
        return {}


def load_voices(project=None):
    """Plugin defaults < user voices.json < project voices.json (defaults only)."""
    base = _read_json(DEFAULT_VOICES)
    cfg = {"default": dict(base.get("default", {})), "favourites": {}, "tried_not_chosen": [],
           "source": {g: "plugin" for g in base.get("default", {})}}
    for g, lst in base.get("favourites", {}).items():
        cfg["favourites"][g] = list(lst)
    user = _read_json(USER_VOICES)
    for g, v in user.get("default", {}).items():
        cfg["default"][g] = v
        cfg["source"][g] = "user"
    for g, lst in user.get("favourites", {}).items():
        cfg["favourites"][g] = list(dict.fromkeys(cfg["favourites"].get(g, []) + list(lst)))
    cfg["tried_not_chosen"] = list(user.get("tried_not_chosen", []))
    if project:
        pj = Path(project) / "voices.json"
        if pj.is_file():
            loc = _read_json(pj)
            loc = loc.get("default", loc)                         # accepts {"en_F": "..."} directly
            for g, v in loc.items():
                if isinstance(v, str) and not g.startswith("_"):
                    cfg["default"][g] = v
                    cfg["source"][g] = "project"
            warn(f"project voices: {pj}")
    return cfg


def resolve_voice(arg, language, cfg):
    if arg and ":" in arg:
        return arg
    gender = (arg or "M").upper()[0]
    group = f"{language}_{gender}"
    if group not in cfg["default"]:
        fail(f"no default voice for group {group}. Pass an explicit --voice piper:<voice> or kokoro:<voice>, "
             f"or add {group} to a voices.json", 2)
    return cfg["default"][group]


# ------------------------------------------------------------------ pronunciations
USER_PRON = mediaconfig.config_dir() / "pronunciations.json"   # user respellings (--remember-pronunciation)
PRON_HELP = ("Respellings for the voiceover skill, per language: {\"es\": {\"WORD\": \"SPELLING\"}} for every engine, "
             "or {\"es\": {\"WORD\": {\"drama\": \"SPELLING\", \"*\": \"SPELLING\"}}} per engine ('*' = any other). "
             "Whole words, case-sensitive. Only the audio changes: .sentences.json keeps the original text.")


def load_pronunciations(project=None):
    """User pronunciations.json < project pronunciations.json, merged per language and word."""
    merged = {}
    sources = [USER_PRON] + ([Path(project) / "pronunciations.json"] if project else [])
    for p in sources:
        data = _read_json(p)
        if data and p != USER_PRON:
            warn(f"project pronunciations: {p}")
        for lang, words in data.items():
            if lang.startswith("_") or not isinstance(words, dict):
                continue
            for w, v in words.items():
                if isinstance(v, (str, dict)) and w and not w.startswith("_"):
                    merged.setdefault(lang.lower(), {})[w] = v
    return merged


def pronunciation_rules(prons, language, engine):
    """[(compiled regex, word, spelling)] for this language and engine, longest words first."""
    rules = []
    for w, v in prons.get(language, {}).items():
        s = v if isinstance(v, str) else v.get(engine, v.get("*"))
        if isinstance(s, str) and s and s != w:
            rules.append((re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)"), w, s))
    return sorted(rules, key=lambda r: -len(r[1]))


def respell(sentence, rules, used):
    for rx, w, s in rules:
        sentence, n = rx.subn(s, sentence)
        if n:
            used[w] = s
    return sentence


def remember_pronunciation(args):
    if len(args) not in (3, 4):
        fail("use --remember-pronunciation LANG WORD SPELLING [ENGINE]", 2)
    lang, word, spelling = args[0].lower(), args[1], args[2]
    engine = args[3] if len(args) == 4 else None
    if not re.match(r"^[a-z]{2,3}$", lang):
        fail("LANG must look like es, en, fr...", 2)
    if engine is not None and not re.match(r"^(\*|[a-z][a-z0-9_-]*)$", engine):
        fail("ENGINE must be an engine name (piper, kokoro...) or '*'", 2)
    user = _read_json(USER_PRON)
    user.setdefault("_help", PRON_HELP)
    words = user.setdefault(lang, {})
    if engine is None:
        words[word] = spelling
    else:
        cur = words.get(word)
        entry = dict(cur) if isinstance(cur, dict) else ({"*": cur} if isinstance(cur, str) else {})
        entry[engine] = spelling
        words[word] = entry
    USER_PRON.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=USER_PRON.parent, prefix=".pronunciations.json.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(user, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, USER_PRON)
    print("RESULT_OK " + json.dumps({"language": lang, "word": word, "entry": words[word], "file": str(USER_PRON)},
                                    ensure_ascii=False))


def piper_voice(name):
    PIPER_DIR.mkdir(parents=True, exist_ok=True)
    onnx = PIPER_DIR / f"{name}.onnx"
    if not onnx.exists():
        warn(f"downloading Piper voice {name} (60-120 MB)...")
        r = subprocess.run([sys.executable, "-m", "piper.download_voices", "--data-dir", str(PIPER_DIR), name],
                           capture_output=True, text=True)
        if r.returncode or not onnx.exists():
            fail(f"could not download Piper voice {name}: {(r.stderr or r.stdout)[-400:]}")
    return onnx


def synth_piper(spec, sentences, speed, tmp):
    from piper import PiperVoice, SynthesisConfig
    name, _, spk = spec.partition("#")
    voice = PiperVoice.load(str(piper_voice(name)))
    cfg = SynthesisConfig(speaker_id=int(spk) if spk else None, length_scale=1.0 / speed)
    sr = None
    for i, f in enumerate(sentences):
        with wave.open(str(tmp / f"f{i:04d}.wav"), "wb") as w:
            voice.synthesize_wav(f, w, syn_config=cfg)
        if sr is None:
            with wave.open(str(tmp / f"f{i:04d}.wav")) as r:
                sr = r.getframerate()
        if len(sentences) > 20 and i % 20 == 0:
            warn(f"{i}/{len(sentences)} sentences")
    return sr


def synth_kokoro(voice, sentences, speed, tmp, install):
    if not KOKORO_MARK.exists() and not install:
        fail(f"voice kokoro:{voice} needs Kokoro installed first: download {kokoro_size()}, stored in the uv "
             "and Hugging Face caches. Ask the user and repeat with --install-kokoro.", 3)
    if install and not KOKORO_MARK.exists():
        warn(f"installing Kokoro: {kokoro_size()}. This takes a few minutes...")
    r = subprocess.run(["uv", "run", "--script", str(SCRIPT_DIR / "kokoro_worker.py")],
                       input=json.dumps({"voice": voice, "speed": speed, "sentences": sentences, "dir": str(tmp)}),
                       capture_output=True, text=True)
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT_OK")), None)
    if r.returncode or not line:
        fail(f"Kokoro failed: {r.stderr[-800:]}")
    KOKORO_MARK.parent.mkdir(parents=True, exist_ok=True)
    KOKORO_MARK.touch()
    res = json.loads(line[10:])
    warn(f"Kokoro device: {res.get('device')}")
    return res["sr"]


# ------------------------------------------------------------------ audio
def read_any(p, sr_target):
    """Read Piper (int16) or Kokoro (float) WAV with ffmpeg, as int16 mono."""
    import numpy as np
    out = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(p), "-ac", "1", "-ar", str(sr_target),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.int16)


def assemble(par_sentences, tmp, sr, sentence_pause, paragraph_pause):
    import numpy as np
    chunks, timings, t, k = [], [], 0.0, 0
    for ip, sentences in enumerate(par_sentences):
        for js, s in enumerate(sentences):
            a = read_any(tmp / f"f{k:04d}.wav", sr)
            k += 1
            # trim silence at both ends (low threshold)
            nz = np.nonzero(np.abs(a) > 200)[0]
            if nz.size:
                a = a[max(nz[0] - int(0.03 * sr), 0): nz[-1] + int(0.08 * sr)]
            chunks.append(a)
            timings.append({"start": round(t, 3), "end": round(t + len(a) / sr, 3), "text": s})
            t += len(a) / sr
            pause = paragraph_pause if js == len(sentences) - 1 and ip < len(par_sentences) - 1 else sentence_pause
            if not (ip == len(par_sentences) - 1 and js == len(sentences) - 1):
                chunks.append(np.zeros(int(pause * sr), dtype=np.int16))
                t += pause
    return np.concatenate(chunks), timings


def export(pcm, sr, output, fmt):
    raw = output.with_suffix(".raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    codec = {"wav": ["-c:a", "pcm_s16le"], "mp3": ["-c:a", "libmp3lame", "-q:a", "3"],
             "opus": ["-c:a", "libopus", "-b:a", "64k"]}[fmt]
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(raw),
                        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "1", *codec, str(output)],
                       check=True)
    finally:
        raw.unlink(missing_ok=True)


# ------------------------------------------------------------------ maintenance
def uv_cache_dir():
    try:
        r = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=True)
        return Path(r.stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return None


def list_voices():
    cfg = load_voices()
    print("Defaults:")
    for g, v in cfg["default"].items():
        print(f"  {g}: {v}  ({cfg['source'].get(g, 'plugin')})")
    print("Favourites (offer first):")
    for g in sorted(set(cfg["default"]) | set(cfg["favourites"])):
        print(f"  {g}: {', '.join(cfg['favourites'].get(g, [])) or '-'}")
    print(f"Tried and not chosen (offer only if asked for more): {len(cfg['tried_not_chosen'])}")
    print(f"User preferences file: {USER_VOICES}{'' if USER_VOICES.is_file() else ' (not created yet)'}")
    prons = load_pronunciations()
    print(f"Pronunciations file: {USER_PRON}{'' if USER_PRON.is_file() else ' (not created yet)'}")
    for lang, words in sorted(prons.items()):
        print(f"  {lang}: " + "; ".join(f"{w} -> {json.dumps(v, ensure_ascii=False)}" for w, v in words.items()))
    inst = sorted(p.stem for p in PIPER_DIR.glob("*.onnx"))
    print("Piper voices installed:", ", ".join(inst) or "-")
    print("Kokoro installed:", "yes" if KOKORO_MARK.exists() else f"no (installed on demand, {kokoro_size()})")


def remember(group, voice):
    if not re.match(r"^[a-z]{2,3}_[MF]$", group):
        fail("GROUP must look like es_M, es_F, en_M, en_F...", 2)
    if not re.match(r"^(piper|kokoro):\S+$", voice):
        fail("VOICE must be piper:<voice>[#speaker] or kokoro:<voice>", 2)
    user = _read_json(USER_VOICES)
    user.setdefault("_help", "User voice preferences for the voiceover skill. 'default' overrides plugin "
                             "defaults per group; 'favourites' are offered first, in order; "
                             "'tried_not_chosen' were heard and not liked: do not offer unless asked.")
    effective_default = load_voices()["default"].get(group)
    lst = user.setdefault("favourites", {}).setdefault(group, [])
    if voice not in lst and voice != effective_default:
        lst.append(voice)
    if voice in user.get("tried_not_chosen", []):
        user["tried_not_chosen"].remove(voice)
    USER_VOICES.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=USER_VOICES.parent, prefix=".voices.json.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(user, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, USER_VOICES)
    print("RESULT_OK " + json.dumps({"group": group, "favourites": lst, "file": str(USER_VOICES)}, ensure_ascii=False))


def clean():
    cfg = load_voices()
    keep = {v.split(":", 1)[1].split("#")[0] for v in cfg["default"].values() if v.startswith("piper:")}
    freed = 0
    for onnx in PIPER_DIR.glob("*.onnx"):
        if onnx.stem not in keep:
            for f in (onnx, onnx.with_suffix(".onnx.json")):
                if f.exists():
                    freed += f.stat().st_size
                    f.unlink()
            warn(f"Piper voice deleted: {onnx.stem}")
    # Kokoro: its heavy packages (PyTorch, CUDA, spaCy...). Fixed, explicit list: computing it as a
    # difference of environments would include generic packages (pydantic, httpx...) that other
    # tools may be using, such as blender-mcp. --force because MCP servers run with uvx keep the
    # cache locked; none of them use these packages. The uv cache location comes from uv itself.
    uvc = uv_cache_dir()
    if uvc is None:
        warn("WARNING: 'uv cache dir' failed; Kokoro packages in the uv cache were not touched")
    else:
        envs = uvc / "environments-v2"
        for e in list(envs.glob("kokoro-worker-*")) + list(envs.glob("kokoro_worker-*")):
            shutil.rmtree(e, ignore_errors=True)
        if KOKORO_MARK.exists() or any((uvc / "archive-v0").glob("*/torch-*.dist-info")):
            warn("removing Kokoro packages from the uv cache (may take a few minutes)...")
            r = subprocess.run(["uv", "cache", "clean", "--force", *KOKORO_PACKAGES], capture_output=True, text=True)
            out = (r.stderr or r.stdout).strip()
            warn(out.splitlines()[-1] if out else "done")
    hub = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME") or CACHE / "huggingface") / "hub")
    km = hub / "models--hexgrad--Kokoro-82M"
    if km.exists():
        for ln in km.glob("snapshots/*/**/*"):
            if ln.is_symlink():
                target = ln.resolve()
                if target.exists():
                    freed += target.stat().st_size
                    target.unlink()
        shutil.rmtree(km, ignore_errors=True)
        warn("Kokoro model deleted")
    KOKORO_MARK.unlink(missing_ok=True)
    print("RESULT_OK " + json.dumps({"freed_mb_approx": round(freed / 1e6), "piper_kept": sorted(keep)}))


def check():
    """Environment report. Last line: STATUS ok|degraded|missing."""
    status = "ok"
    uv = shutil.which("uv")
    ff = shutil.which("ffmpeg")
    print(f"uv: {uv or 'MISSING'}")
    if not uv:
        status = "missing"
    if ff:
        enc = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True,
                             env={**os.environ, "LC_ALL": "C"}).stdout
        mp3, opus = " libmp3lame " in enc, " libopus " in enc
        print(f"ffmpeg: {ff} (mp3: {'yes' if mp3 else 'no'}, opus: {'yes' if opus else 'no'})")
        if not (mp3 and opus):
            status = "degraded" if status == "ok" else status
    else:
        print("ffmpeg: MISSING")
        status = "missing"
    try:
        from importlib.metadata import version
        import piper  # noqa: F401
        print(f"piper: ok (piper-tts {version('piper-tts')})")
    except Exception as e:  # noqa: BLE001
        print(f"piper: FAILED ({e})")
        status = "missing"
    defaults = load_voices()["default"]
    have = {p.stem for p in PIPER_DIR.glob("*.onnx")}
    need = sorted({v.split(":", 1)[1].split("#")[0] for v in defaults.values() if v.startswith("piper:")})
    print(f"piper default voices downloaded: {sum(n in have for n in need)}/{len(need)} "
          f"(missing ones download on first use, 60-120 MB each) in {PIPER_DIR}")
    gpu = "cpu"
    try:
        r = subprocess.run([str(PLUGIN_DIR / "scripts" / "env_detect")], capture_output=True, text=True, timeout=60)
        gpu = json.loads(r.stdout).get("gpu", {}).get("best", "cpu")
    except Exception:  # noqa: BLE001
        if shutil.which("nvidia-smi"):
            gpu = "nvidia"
        elif platform.system() == "Darwin" and platform.machine() == "arm64":
            gpu = "apple"
    device = {"nvidia": "cuda", "apple": "mps"}.get(gpu, "cpu")
    print(f"kokoro: {'installed' if KOKORO_MARK.exists() else 'not installed (optional, ' + kokoro_size() + ')'}")
    print(f"kokoro device: {device} (gpu.best={gpu}; order cuda > mps > cpu)")
    print(f"user voices: {USER_VOICES}{'' if USER_VOICES.is_file() else ' (none yet)'}")
    try:
        r = subprocess.run([sys.executable, str(PLUGIN_DIR / "scripts" / "media-config"), "setup-status", "voiceover"],
                           capture_output=True, text=True)
        setup = r.stdout.strip() or "unknown"
    except OSError:
        setup = "unknown"
    print(f"setup: {setup}")
    print(f"STATUS {status}")
    return {"ok": 0, "degraded": 1, "missing": 5}[status]


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", type=Path, help="Markdown or text document to read aloud")
    ap.add_argument("--text", help="text to speak instead of a FILE")
    ap.add_argument("--output", type=Path, help="output file (required with --text)")
    ap.add_argument("--language", help="es, en... Detected (es/en only) if omitted")
    ap.add_argument("--voice", help="M, F or a specific voice (piper:... / kokoro:...)")
    ap.add_argument("--project", type=Path, help="folder with a project voices.json (default: the output folder)")
    ap.add_argument("--speed", type=float, default=1.0, help="1.0 normal; 0.9 slower; 1.1 faster")
    ap.add_argument("--format", choices=("wav", "mp3", "opus"), help="default: mp3 for documents, the --output extension with --text")
    ap.add_argument("--sentence-pause", type=float, default=0.3, help="seconds between sentences")
    ap.add_argument("--paragraph-pause", type=float, default=0.7, help="seconds between paragraphs")
    ap.add_argument("--keep-old", action="store_true", help="if the output exists, rename the old one with an _OLD suffix")
    ap.add_argument("--force", action="store_true", help="overwrite the output if it exists")
    ap.add_argument("--install-kokoro", action="store_true", help="allow installing Kokoro (large download, see --check)")
    ap.add_argument("--list", action="store_true", help="list default, favourite and installed voices")
    ap.add_argument("--remember", nargs=2, metavar=("GROUP", "VOICE"), help="add VOICE to the user's favourites for GROUP")
    ap.add_argument("--remember-pronunciation", nargs="+", metavar="ARG",
                    help="LANG WORD SPELLING [ENGINE]: respell WORD in the audio (user config)")
    ap.add_argument("--no-pronunciations", action="store_true", help="ignore pronunciations.json for this run")
    ap.add_argument("--clean", action="store_true", help="keep only the default Piper voices and remove Kokoro")
    ap.add_argument("--check", action="store_true", help="environment status; last line STATUS ok|degraded|missing")
    a = ap.parse_args()

    if a.check:
        sys.exit(check())
    if a.list:
        return list_voices()
    if a.remember:
        return remember(*a.remember)
    if a.remember_pronunciation:
        return remember_pronunciation(a.remember_pronunciation)
    if a.clean:
        return clean()
    if not shutil.which("ffmpeg"):
        fail("ffmpeg not found; run --check", 5)

    if a.text is None and a.file is None:
        ap.error("give a FILE or --text")
    if a.text is not None:
        text = a.text
        if not a.output:
            ap.error("--output is required with --text")
        ext = a.output.suffix.lstrip(".").lower()
        fmt = a.format or (ext if ext in ("wav", "mp3", "opus") else "wav")
    else:
        src = a.file.expanduser().resolve()
        if not src.is_file():
            fail(f"file not found: {src}", 2)
        text = src.read_text(encoding="utf-8")
        if src.suffix.lower() in (".md", ".markdown"):
            text = clean_markdown(text)
        fmt = a.format or "mp3"
        a.output = a.output or src.with_suffix("." + fmt)
    output = a.output.expanduser().resolve().with_suffix("." + fmt)
    output.parent.mkdir(parents=True, exist_ok=True)
    timings_json = output.with_suffix(".sentences.json")
    if output.exists() and not a.force:
        if not a.keep_old:
            fail(f"{output} already exists. Use --keep-old (renames the old one to _OLD) or --force.", 3)
        base = output.stem
        for p in (output, timings_json):
            if p.exists():
                p.rename(p.with_name(p.name.replace(base, base + "_OLD", 1)))

    language = (a.language or detect_language(text)).lower()
    cfg = load_voices(a.project or output.parent)
    spec = resolve_voice(a.voice, language, cfg)
    engine, _, voice = spec.partition(":")
    pars = paragraphs(text)
    sentences = [s for p in pars for s in p]
    if not sentences:
        fail("no text to read")
    warn(f"{len(sentences)} sentences in {len(pars)} paragraphs | language {language} | voice {spec}")
    rules = [] if a.no_pronunciations else pronunciation_rules(load_pronunciations(a.project or output.parent),
                                                                language, engine)
    used = {}
    spoken = [respell(s, rules, used) for s in sentences]
    if used:
        warn("pronunciations applied: " + ", ".join(f"{w} -> {s}" for w, s in used.items()))

    t0 = time.time()
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".voiceover-") as td:
        tmp = Path(td)
        if engine == "piper":
            sr = synth_piper(voice, spoken, a.speed, tmp)
        elif engine == "kokoro":
            sr = synth_kokoro(voice, spoken, a.speed, tmp, a.install_kokoro)
        else:
            fail(f"unknown engine: {engine}", 2)
        pcm, timings = assemble(pars, tmp, sr, a.sentence_pause, a.paragraph_pause)   # original text, not spoken
        export(pcm, sr, output, fmt)
    dur = len(pcm) / sr
    timings_json.write_text(json.dumps({"voice": spec, "language": language, "duration": round(dur, 3),
                                        "pronunciations": used, "sentences": timings}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("RESULT_OK " + json.dumps({"output": str(output), "sentences_json": str(timings_json), "voice": spec,
                                     "language": language, "duration_s": round(dur, 1), "sentences": len(sentences),
                                     "pronunciations": used, "seconds": round(time.time() - t0, 1)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
