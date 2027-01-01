#!/usr/bin/env python3
"""Clean, separate, master and mix recordings with ffmpeg, DeepFilterNet and Demucs.

  audio_ops.py check                      engines, models and setup state
  audio_ops.py analyze FILE...            loudness, peaks, noise, silences, advice (reads only)
  audio_ops.py clean FILE -o OUT          remove background noise from a voice
  audio_ops.py separate FILE -o DIR       split voice and music (or --stems all)
  audio_ops.py master FILE -o OUT --target podcast|streaming|broadcast   loudness and peaks
  audio_ops.py mix --voice V --music M -o OUT    music that lowers itself under the voice

FILE can be audio or video. With a video output (.mp4 .mov .mkv) the picture is copied untouched
and only the sound changes. Originals are never written and existing outputs are not replaced
without --force. Results are measured before reporting success.
Last line: RESULT_OK {json}. Exit codes: 0 ok, 1 failed, 2 usage, 3 needs a decision from the
user (existing output, a download), 5 application missing.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parents[2]
sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))
import cleanup  # noqa: E402
import mediaconfig  # noqa: E402

TAG = "[audio]"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "claude-media-skills"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "claude-media-skills"
VIDEO = {".mp4", ".mov", ".mkv", ".m4v"}
CODEC = {".wav": ["-c:a", "pcm_s24le"], ".flac": ["-c:a", "flac"], ".mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
         ".m4a": ["-c:a", "aac", "-b:a", "192k"], ".opus": ["-c:a", "libopus", "-b:a", "128k"], ".ogg": ["-c:a", "libvorbis", "-q:a", "6"],
         **{v: ["-c:a", "aac", "-b:a", "256k"] for v in VIDEO}}
TARGETS = {"podcast": (-16.0, -1.0), "streaming": (-14.0, -1.0), "broadcast": (-23.0, -1.0)}
STRENGTH = {"light": 12, "normal": 24, "full": 100}  # most dB of noise taken away
# DeepFilterNet has no release since 2023: version and checksums are pinned
DF_VERSION = "0.5.6"
DF_URL = "https://github.com/Rikorose/DeepFilterNet/releases/download/v{v}/deep-filter-{v}-{t}"
DF_BUILDS = {
    ("Linux", "x86_64"): ("x86_64-unknown-linux-musl", "70775e251eee44c0f2451a1e833326cf8bcbbe304d3e7cd12851e6fce72ef7da", 36),
    ("Linux", "aarch64"): ("aarch64-unknown-linux-gnu", "14e02a1c0028f3ca0bdf83b62b3336e56ba0556894ef295a95e8573f06557166", 39),
    ("Darwin", "x86_64"): ("x86_64-apple-darwin", "d3be84003acb7c23e738ad7f70a158ec779a8d233a82e7fa3e717d112eb5b50f", 30),
    ("Darwin", "arm64"): ("aarch64-apple-darwin", "4601e7f4e4c03e59a4c5b5000216ef3add3e808799cfccd95e14e83ea4611081", 28),
}


def die(msg, code=1):
    print(f"{TAG} ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"{TAG} WARNING: {msg}", file=sys.stderr)


def done(**data):
    print("RESULT_OK " + json.dumps(data, ensure_ascii=False))
    return 0


def tool(name):
    if shutil.which(name):
        return [name]
    kmedia = PLUGIN / "skills/kdenlive/scripts/kmedia.sh"  # the ffmpeg that comes with Kdenlive
    r = subprocess.run(["bash", str(PLUGIN / "scripts/env_detect"), "kdenlive"], capture_output=True, text=True)
    if '"found": true' in r.stdout:
        return ["bash", str(kmedia), name]
    die(f"{name} is not installed (Linux: the distribution package ffmpeg; macOS: brew install ffmpeg)", 5)


def ff(*args, ok=True):
    r = subprocess.run([*tool("ffmpeg"), "-nostdin", "-hide_banner", "-y", *map(str, args)], capture_output=True, text=True, errors="replace")
    if ok and r.returncode:
        die("ffmpeg failed: " + r.stderr.strip()[-500:])
    return r.stderr


# ---------------------------------------------------------------- files

def source(path):
    p = Path(os.path.abspath(Path(path).expanduser()))
    if not p.is_file():
        die(f"file not found: {p}", 2)
    return p


def target(path, sources, force):
    p = Path(os.path.abspath(Path(path).expanduser()))
    if p.suffix.lower() not in CODEC:
        die(f"unsupported output format: {p.name} (use {', '.join(sorted(CODEC))})", 2)
    if any(p.resolve() == s.resolve() for s in sources):
        die(f"the output is the original: {p}. Choose another name; originals are never replaced", 2)
    if p.exists() and not force:
        die(f"the output already exists: {p}. Ask the user, then use another name or --force", 3)
    return p


def deliver(staged, final):
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.with_name(f".{final.name}.part")
    shutil.copyfile(staged, tmp)
    os.replace(tmp, final)


def probe(p):
    r = subprocess.run([*tool("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-of", "json", str(p)], capture_output=True, text=True)
    if r.returncode and not r.stdout.strip():  # with a bad file it still prints "{}"
        die(f"ffprobe could not run, so {p.name} was not examined: {r.stderr.strip()[-300:]}")
    try:
        d = json.loads(r.stdout)
        audio = [s for s in d["streams"] if s["codec_type"] == "audio"]
        video = [s for s in d["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")]
        a = audio[0]
        length = float(a.get("duration") or d["format"].get("duration") or 0)
        return {"duration": round(length, 3), "rate": int(a["sample_rate"]), "channels": int(a["channels"]),
                "codec": a["codec_name"], "tracks": len(audio), "video": bool(video)}
    except (ValueError, KeyError, IndexError):
        die(f"no sound found in {p.name}" + (f": {r.stderr.strip()[-200:]}" if r.stderr.strip() else ""), 2)


def encode(wav, src, info, out, work):
    """Write the final file; for a video output, copy the picture and the subtitles of the source."""
    ext = out.suffix.lower()
    staged = work / f"final{ext}"
    if ext in VIDEO:
        if not info["video"]:
            die(f"{src.name} has no picture; choose an audio format for the output", 2)
        subs = ["-map", "0:s?", "-c:s", "copy"] if ext == ".mkv" or src.suffix.lower() == ext else []
        ff("-i", src, "-i", wav, "-map", "0:v", "-map", "1:a", *subs, "-c:v", "copy", *CODEC[ext],
           "-map_metadata", "0", *(["-movflags", "+faststart"] if ext != ".mkv" else []), staged)
    else:
        ff("-i", wav, *CODEC[ext], staged)
    new = probe(staged)
    if abs(new["duration"] - info["duration"]) > 0.15:
        die(f"the result lasts {new['duration']} s instead of {info['duration']} s; not delivered")
    return staged


# ---------------------------------------------------------------- measuring

def loudness(p, extra=""):
    text = ff("-i", p, "-map", "0:a:0", "-af", f"{extra}ebur128=peak=true:framelog=quiet", "-f", "null", "-")
    text = text[text.rfind("Summary:"):]

    def num(name):
        m = re.search(rf"\b{name}:\s+(-?[\d.]+|-inf|nan)", text)
        return float(m[1]) if m and m[1] not in ("-inf", "nan") else -120.0
    return {"lufs": num("I"), "true_peak": num("Peak"), "range": max(0.0, num("LRA"))}


def noise_floor(p):
    """Level of the quietest 10 % of 50 ms pieces and of the speech (loudest 25 %), in dBFS."""
    r = subprocess.run([*tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(p), "-map", "0:a:0", "-ac", "1", "-ar", "16000",
                        "-f", "s16le", "-"], capture_output=True)
    import array
    import math
    s = array.array("h", r.stdout[:len(r.stdout) // 2 * 2])
    if sys.byteorder == "big":
        s.byteswap()
    step = 800
    lv = sorted(20 * math.log10(max(math.sqrt(sum(x * x for x in s[i:i + step:4]) / (step / 4)) / 32768, 1e-6)) for i in range(0, len(s) - step, step))
    if not lv:
        return -120.0, -120.0
    return round(lv[len(lv) // 10], 1), round(lv[len(lv) * 3 // 4], 1)


def cmd_analyze(a):
    out = []
    for f in a.files:
        p = source(f)
        i = probe(p)
        l = loudness(p)
        floor, speech = noise_floor(p)
        d = {"path": str(p), **i, **l, "noise_floor": floor, "voice_level": speech, "voice_over_noise": round(speech - floor, 1)}
        log = ff("-i", p, "-map", "0:a:0", "-af", f"silencedetect=noise={min(-35, floor + 6):.0f}dB:d=1.5", "-f", "null", "-")
        starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
        lengths = [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", log)]
        d["pauses"] = [[round(max(0, s), 1), round(n, 1)] for s, n in zip(starts, lengths)][:50]
        advice = []
        if i["channels"] == 2:
            sides = [loudness(p, f"pan=mono|c0=c{c},")["lufs"] for c in (0, 1)]
            if abs(sides[0] - sides[1]) > 15:
                advice.append("one side is almost silent: clean and master with --mono " + ("left" if sides[0] > sides[1] else "right"))
        if l["lufs"] <= -70:
            advice.append("the recording is silent")
        else:
            if l["true_peak"] >= 0:
                advice.append("peaks at or over 0 dB: probably clipped, which cannot be undone")
            if d["voice_over_noise"] < 25:
                advice.append("audible background noise: clean")
            if l["lufs"] < -20:
                advice.append("quiet: master")
            if l["range"] > 15:
                advice.append("large jumps in volume: master will not even them out")
        d["advice"] = advice
        out.append(d)
        print(json.dumps(d, ensure_ascii=False))
    return done(files=out)


# ---------------------------------------------------------------- clean

def df_binary(install=False):
    custom = mediaconfig.get("AUDIO_DEEP_FILTER", "")
    if custom:
        return custom if os.access(custom, os.X_OK) else die(f"AUDIO_DEEP_FILTER is not executable: {custom}", 5)
    path = DATA / "bin" / f"deep-filter-{DF_VERSION}"
    if path.is_file():
        return str(path)
    build = DF_BUILDS.get((platform.system(), platform.machine()))
    if not build or not install:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    try:
        with urllib.request.urlopen(DF_URL.format(v=DF_VERSION, t=build[0]), timeout=60) as r, open(tmp, "wb") as fh:
            shutil.copyfileobj(r, fh)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        die(f"could not download DeepFilterNet: {e}. --engine ffmpeg works without it")
    if hashlib.sha256(tmp.read_bytes()).hexdigest() != build[1]:
        tmp.unlink()
        die("the downloaded DeepFilterNet does not match its checksum; deleted")
    tmp.chmod(0o755)
    tmp.rename(path)
    return str(path)


def cmd_clean(a):
    p = source(a.file)
    out = target(a.output, [p], a.force)
    info = probe(p)
    engine = a.engine
    binary = None
    if engine != "ffmpeg":
        binary = df_binary(a.install)
        if not binary:
            build = DF_BUILDS.get((platform.system(), platform.machine()))
            if engine == "deepfilter" and not build:
                die("there is no DeepFilterNet build for this system; use --engine ffmpeg", 5)
            if build:
                die(f"DeepFilterNet is not downloaded ({build[2]} MB, from its GitHub release, checksum verified). Ask the user, "
                    "then repeat with --install; or use --engine ffmpeg, which cleans noticeably less", 3)
            warn("no DeepFilterNet build for this system: using ffmpeg, which cleans noticeably less")
            engine = "ffmpeg"
    pre = [f"pan=mono|c0=c{0 if a.mono == 'left' else 1}"] if a.mono in ("left", "right") else ["pan=mono|c0=0.5*c0+0.5*c1"] if a.mono and info["channels"] == 2 else []
    if a.hum:
        pre += [f"equalizer=f={a.hum * k}:t=q:w=30:g=-30" for k in range(1, 6)]
    pre += [f"highpass=f={a.highpass}"] if a.highpass else []
    with tempfile.TemporaryDirectory(prefix="audio-", dir=workdir()) as td:
        w = Path(td)
        ff("-i", p, "-map", "0:a:0", *(["-af", ",".join(pre)] if pre else []), "-ar", "48000", "-c:a", "pcm_s16le", w / "in.wav")
        if engine != "ffmpeg":
            engine = "deepfilter"
            (w / "o").mkdir()
            r = subprocess.run([binary, "-D", "-a", str(STRENGTH[a.strength]), "-o", str(w / "o"), str(w / "in.wav")], capture_output=True, text=True)
            made = w / "o" / "in.wav"
            if r.returncode or not made.is_file():
                if a.engine == "deepfilter":
                    die("DeepFilterNet failed: " + (r.stderr or r.stdout)[-400:])
                warn("DeepFilterNet failed: using ffmpeg, which cleans noticeably less")
                engine = "ffmpeg"
        if engine == "ffmpeg":
            made = w / "ff.wav"
            nr = {"light": 8, "normal": 12, "full": 20}[a.strength]
            # no tn=1: its automatic tracking left the noise as it was. afftdn delays the sound 1200 samples at 48 kHz; without the trim, lips and voice drift apart
            nf = max(-80, min(-20, noise_floor(w / "in.wav")[0] + 4))
            ff("-i", w / "in.wav", "-af", f"apad=pad_len=1200,afftdn=nr={nr}:nf={nf:.0f},atrim=start_sample=1200,asetpts=PTS-STARTPTS", "-c:a", "pcm_s16le", made)
        b_floor, b_voice = noise_floor(w / "in.wav")
        c_floor, c_voice = noise_floor(made)
        if c_voice < b_voice - 12:
            warn(f"the loud parts lost {b_voice - c_voice:.0f} dB: there may be little voice in this recording, or it was "
                 "taken for noise. Listen to it, or repeat with --strength light")
        if b_floor > -60 and c_floor > b_floor - 3:
            warn("the noise hardly changed" + (": ffmpeg only reduces steady noise (hiss, fans); DeepFilterNet does much better" if engine == "ffmpeg" else ""))
        staged = encode(made, p, info, out, w)
        deliver(staged, out)
    return done(source=str(p), output=str(out), engine=engine, strength=a.strength, noise_before=b_floor, noise_after=c_floor,
                voice_before=b_voice, voice_after=c_voice)


# ---------------------------------------------------------------- separate

def demucs_ready():
    # "uv" is its own package cache: removing one folder removes everything, even while other
    # programs (MCP servers run with uvx) keep the shared uv cache busy
    return (CACHE / "demucs" / "ready").is_file() and (CACHE / "demucs" / "uv").is_dir()


def cmd_separate(a):
    p = source(a.file)
    info = probe(p)
    outdir = Path(os.path.abspath(Path(a.output).expanduser()))
    names = ["voice", "music"] if a.stems == "voice" else ["voice", "drums", "bass", "other"]
    outs = [target(outdir / f"{p.stem}_{n}.{a.format}", [p], a.force) for n in names]
    if not shutil.which("uv"):
        die("uv is not installed", 5)
    if not demucs_ready() and not a.install:
        die("Demucs is not downloaded: PyTorch and its libraries (several GB, about 6 GB on disk with an NVIDIA card's "
            "libraries) and an 84 MB model. Ask the user, then repeat with --install", 3)
    home = CACHE / "demucs"
    home.mkdir(parents=True, exist_ok=True)
    env = os.environ | {"TORCH_HOME": str(home), "HF_HOME": str(home / "hf"), "UV_CACHE_DIR": str(home / "uv")}
    with tempfile.TemporaryDirectory(prefix="audio-", dir=workdir()) as td:
        w = Path(td)
        ff("-i", p, "-map", "0:a:0", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", w / "in.wav")
        base = ["uv", "run", "-q", "--script", str(HERE / "separate.py"), "-n", "htdemucs", "-o", str(w / "out"),
                *(["--two-stems", "vocals"] if a.stems == "voice" else [])]
        r = subprocess.run([*base, *(["-d", a.device] if a.device != "auto" else []), str(w / "in.wav")], env=env, capture_output=True, text=True)
        if r.returncode and a.device == "auto":
            warn("Demucs failed on the graphics card or did not start; trying on the processor (slower)")
            r = subprocess.run([*base, "-d", "cpu", str(w / "in.wav")], env=env, capture_output=True, text=True)
        if r.returncode:
            die("Demucs failed (media-cleanup remove demucs deletes what was downloaded): " + r.stderr[-600:])
        (home / "ready").touch()
        made = {"voice": "vocals", "music": "no_vocals"}
        report = []
        for n, o in zip(names, outs):
            f = w / "out" / "htdemucs" / "in" / f"{made.get(n, n)}.wav"
            deliver(encode(f, p, info, o, w), o)
            report.append({"path": str(o), "stem": n, "lufs": loudness(o)["lufs"]})
            if report[-1]["lufs"] < -50:
                warn(f"{o.name} is practically silent")
    ask = cleanup.offer("demucs")
    return done(source=str(p), outputs=report, **({"cleanup": ask} if ask else {}))


# ---------------------------------------------------------------- master and mix

def workdir():
    d = CACHE / "audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def level(wav, work, lufs, peak):
    """One fixed gain plus a limiter for the peaks: unlike automatic levelling, it does not pump."""
    before = loudness(wav)
    if before["lufs"] <= -70:
        die("the recording is silent")
    gain, made = lufs - before["lufs"], work / "level.wav"
    for _ in range(3):
        over = before["true_peak"] + gain - peak
        # limit at four times the rate, so peaks between samples count too
        limit = f",aresample=192000,alimiter=limit={10 ** ((peak - 0.3) / 20):.4f}:attack=3:release=60:level=disabled:latency=1,aresample=48000" if over > 0 else ""
        ff("-i", wav, "-af", f"volume={gain:.2f}dB{limit}", "-ar", "48000", "-c:a", "pcm_s24le", made)
        after = loudness(made)
        if abs(after["lufs"] - lufs) <= 0.4:
            break
        gain += lufs - after["lufs"]
    if over > 8:
        warn(f"the limiter works hard ({over:.0f} dB on the peaks): the sound may be squashed; listen to it or choose a lower --lufs")
    if abs(after["lufs"] - lufs) > 1:
        warn(f"reached {after['lufs']} LUFS instead of {lufs}: the recording has too little body between peaks")
    return made, before, after, round(gain, 1)


def goal(a):
    lufs, peak = TARGETS[a.target]
    if a.lufs is not None:
        if not -40 <= a.lufs <= -9:
            die("--lufs goes from -40 to -9", 2)
        lufs = a.lufs
    return lufs, peak


def cmd_master(a):
    p = source(a.file)
    out = target(a.output, [p], a.force)
    info = probe(p)
    lufs, peak = goal(a)
    pre = [f"pan=mono|c0=c{0 if a.mono == 'left' else 1}"] if a.mono in ("left", "right") else []
    pre += ["highpass=f=70", "acompressor=threshold=-24dB:ratio=2.5:attack=8:release=150:makeup=1"] if a.voice else []
    # lossy formats raise the peaks when they are decoded
    peak -= 0.0 if out.suffix.lower() in (".wav", ".flac") else 0.5
    with tempfile.TemporaryDirectory(prefix="audio-", dir=workdir()) as td:
        w = Path(td)
        ff("-i", p, "-map", "0:a:0", *(["-af", ",".join(pre)] if pre else []), "-ar", "48000", "-c:a", "pcm_f32le", w / "in.wav")
        made, _, _, gain = level(w / "in.wav", w, lufs, peak)
        before = loudness(p)
        staged = encode(made, p, info, out, w)
        after = loudness(staged)
        deliver(staged, out)
    return done(source=str(p), output=str(out), target_lufs=lufs, gain_db=gain, before=before, after=after)


def cmd_mix(a):
    v, m = source(a.voice), source(a.music)
    out = target(a.output, [v, m], a.force)
    if out.suffix.lower() in VIDEO and not probe(v)["video"]:
        die("the voice file has no picture; choose an audio format for the output", 2)
    vi = probe(v)
    probe(m)
    lufs, peak = goal(a)
    total = vi["duration"] if out.suffix.lower() in VIDEO else vi["duration"] + a.intro + a.outro
    intro = 0 if out.suffix.lower() in VIDEO else a.intro
    with tempfile.TemporaryDirectory(prefix="audio-", dir=workdir()) as td:
        w = Path(td)
        # both at a known loudness first, so --music-level means the same with any file
        for name, f, lv in (("v", v, -18.0), ("m", m, -18.0 + a.music_level)):
            l = loudness(f)["lufs"]
            if l <= -70:
                die(f"{f.name} is silent", 2)
            ff("-i", f, "-map", "0:a:0", "-af", f"volume={lv - l:.2f}dB,aformat=channel_layouts=stereo", "-ar", "48000", "-c:a", "pcm_f32le", w / f"{name}.wav")
        fade = min(a.fade, total / 3)
        ff("-i", w / "v.wav", "-stream_loop", "-1", "-i", w / "m.wav", "-filter_complex",
           f"[0]adelay={int(intro * 1000)}:all=1,apad,atrim=0:{total},asplit[a][key];"
           f"[1]atrim=0:{total},afade=t=in:d={fade},afade=t=out:st={total - fade}:d={fade}[mm];"
           f"[mm][key]sidechaincompress=threshold=0.02:ratio={a.duck}:attack=40:release=500[bed];"
           "[a][bed]amix=2:duration=first:normalize=0", "-t", total, "-c:a", "pcm_f32le", w / "mix.wav")
        made, _, _, _ = level(w / "mix.wav", w, lufs, peak - (0.0 if out.suffix.lower() in (".wav", ".flac") else 0.5))
        staged = encode(made, v, vi | {"duration": total}, out, w)
        after = loudness(staged)
        deliver(staged, out)
    return done(output=str(out), duration=round(total, 2), after=after)


def cmd_check(_a):
    state = "ok"
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        print("ffmpeg: " + subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.split("\n")[0][15:40].strip())
    else:
        r = subprocess.run(["bash", str(PLUGIN / "scripts/env_detect"), "kdenlive"], capture_output=True, text=True)
        state = "ok" if '"found": true' in r.stdout else "missing"
        print("ffmpeg: " + ("the one in Kdenlive" if state == "ok" else "not installed"))
    b = df_binary()
    has = (platform.system(), platform.machine()) in DF_BUILDS
    print(f"DeepFilterNet {DF_VERSION} (clean): " + (b or ("not downloaded, about 36 MB on demand" if has else "no build for this system; ffmpeg is used")))
    print("Demucs (separate): " + ("downloaded" if demucs_ready() else "not downloaded, several GB on demand"))
    if not shutil.which("uv"):
        print("uv: not installed - separate does not work")
        state = "degraded" if state == "ok" else state
    print("setup: " + ("done" if mediaconfig.get("SETUP_DONE_AUDIO") else "pending"))
    print("STATUS " + state)
    return {"ok": 0, "degraded": 1, "missing": 5}[state]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("check").set_defaults(f=cmd_check)
    c = s.add_parser("analyze"); c.add_argument("files", nargs="+"); c.set_defaults(f=cmd_analyze)

    def common(c):
        c.add_argument("-o", "--output", required=True)
        c.add_argument("--force", action="store_true", help="replace an existing output (ask first)")

    def loud(c, default):
        c.add_argument("--target", choices=sorted(TARGETS), default=default, help="podcast -16, streaming (YouTube, Spotify) -14, broadcast -23 LUFS")
        c.add_argument("--lufs", type=float, help="another loudness")

    c = s.add_parser("clean"); c.add_argument("file"); common(c)
    c.add_argument("--strength", choices=list(STRENGTH), default="full", help="light keeps some room sound; full removes all it can")
    c.add_argument("--engine", choices=("auto", "deepfilter", "ffmpeg"), default="auto")
    c.add_argument("--hum", type=int, choices=(50, 60), help="also remove mains hum (50 Hz Europe, 60 Hz America)")
    c.add_argument("--highpass", type=int, default=0, metavar="HZ", help="cut rumble below, e.g. 80")
    c.add_argument("--mono", choices=("left", "right", "both"), help="one channel out of a stereo recording")
    c.add_argument("--install", action="store_true"); c.set_defaults(f=cmd_clean)
    c = s.add_parser("separate"); c.add_argument("file"); common(c)
    c.add_argument("--stems", choices=("voice", "all"), default="voice"); c.add_argument("--format", choices=("wav", "flac", "mp3", "m4a"), default="wav")
    c.add_argument("--device", choices=("auto", "cuda", "mps", "cpu"), default="auto"); c.add_argument("--install", action="store_true"); c.set_defaults(f=cmd_separate)
    c = s.add_parser("master"); c.add_argument("file"); common(c); loud(c, "podcast")
    c.add_argument("--voice", action="store_true", help="for speech: cut rumble and even out the volume gently")
    c.add_argument("--mono", choices=("left", "right")); c.set_defaults(f=cmd_master)
    c = s.add_parser("mix"); common(c); loud(c, "podcast"); c.add_argument("--voice", required=True); c.add_argument("--music", required=True)
    c.add_argument("--music-level", type=float, default=-6.0, metavar="DB", help="music alone, compared with the voice")
    c.add_argument("--duck", type=float, default=6.0, metavar="1-20", help="how much the music lowers under the voice")
    c.add_argument("--intro", type=float, default=0.0, metavar="S", help="music before the voice"); c.add_argument("--outro", type=float, default=0.0, metavar="S")
    c.add_argument("--fade", type=float, default=2.0, metavar="S"); c.set_defaults(f=cmd_mix)
    a = p.parse_args()
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
