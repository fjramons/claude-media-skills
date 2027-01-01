#!/usr/bin/env python3
"""Remove the background of a video of a person, with or without a green screen.

  remove_background.py check
  remove_background.py analyze FILE                     method, key colour, moments with most movement
  remove_background.py preview FILE -o DIR [--at S ...]  a few seconds, every setting side by side
  remove_background.py run FILE -o OUT [--background B]  the whole video

Methods: `screen` (an even green or blue cloth: colour key) and `ai` (any other background: Robust
Video Matting, people only). `auto` picks one. With `ai`, --analysis sets how large the model sees the
picture: `standard`, or `close` for a person or hands near the camera.
OUT: .mkv (transparent, FFV1, for Kdenlive), .mov (transparent, ProRes 4444, for other editors) or, with
--background IMAGE|VIDEO|#RRGGBB, .mp4. The sound is kept. The original is never written and existing
outputs are not replaced without --force.
Last line: RESULT_OK {json}. Exit codes: 0 ok, 1 failed, 2 usage, 3 needs a decision from the user
(a download, an existing output, HDR), 5 application missing.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parents[2]
sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))
import cleanup  # noqa: E402

KMEDIA = ["bash", str(HERE / "kmedia.sh")]
HOME = cleanup.CACHE / "rvm"
URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/"
MODELS = {  # RVM publishes no checksums and has had no release since 2021: pinned here
    "light": ("rvm_mobilenetv3_fp32.onnx", "88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828", 15),
    "large": ("rvm_resnet50_fp32.onnx", "25db300fcb6ee27f941a1b52c97856e8d1f13c7f35817f81a612f89af0e8a85c", 108),
}
ANALYSIS = {"standard": 480, "close": 240}  # long side in pixels at which the model looks for the person
RATES = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30), Fraction(50), Fraction(60000, 1001), Fraction(60)]
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
WARM_UP = 1.0  # seconds given to the model's memory before a sample starts
TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
BYTES_PER_PIXEL = {".mkv": 0.45, ".mov": 0.9, ".mp4": 0.05}  # measured, rounded up


def die(msg, code=1):
    print(f"[remove_background] ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"[remove_background] WARNING: {msg}", file=sys.stderr)


def done(**data):
    print("RESULT_OK " + json.dumps(data, ensure_ascii=False))
    return 0


def ffmpeg(*args):
    return [*KMEDIA, "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, **kw)
    if r.returncode:
        err = r.stderr if isinstance(r.stderr, str) else r.stderr.decode(errors="replace")
        die("ffmpeg failed: " + err.strip()[-500:])
    return r.stdout


# ---------------------------------------------------------------- the video

def source(path):
    p = Path(os.path.abspath(Path(path).expanduser()))
    if not p.is_file():
        die(f"file not found: {p}", 2)
    return p


def probe(p, count=False):
    r = subprocess.run([*KMEDIA, "ffprobe", "-v", "error", *(["-count_packets"] if count else []), "-show_format", "-show_streams", "-of", "json", str(p)],
                       capture_output=True, text=True)
    if r.returncode:  # the video, or ffprobe itself? A blocked Flatpak must not look like a bad file
        works = subprocess.run([*KMEDIA, "ffprobe", "-version"], capture_output=True, text=True)
        if works.returncode:
            die(f"ffprobe does not start, so no video can be read: {works.stderr.strip()[-300:]}", 5)
    try:
        d = json.loads(r.stdout)
        v = next(s for s in d["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
        audio = [s for s in d["streams"] if s["codec_type"] == "audio"]
        turn = next((int(float(x["rotation"])) for x in v.get("side_data_list", []) if "rotation" in x), 0)
        w, h = (v["height"], v["width"]) if turn % 180 else (v["width"], v["height"])
        fps = Fraction(v.get("avg_frame_rate") or "0/1")
        length = float(d["format"].get("duration") or v.get("duration") or 0)
    except (ValueError, KeyError, StopIteration, ZeroDivisionError):
        die(f"no video found in {p.name}: {r.stderr.strip()[-300:]}", 2)
    if not length or not fps:
        die(f"{p.name} has no known duration or frame rate; pass it through normalize.sh first", 2)
    return {"width": w - w % 2, "height": h - h % 2, "fps": min(RATES, key=lambda r: abs(r - fps)), "duration": length, "audio": audio[0]["codec_name"] if audio else None,
            "matrix": v.get("color_space"), "transfer": v.get("color_transfer"), "pix_fmt": v.get("pix_fmt", ""), "packets": int(v.get("nb_read_packets") or 0),
            "start": float(d["format"].get("start_time") or 0)}


def not_hdr(p, i):
    if i["transfer"] in ("smpte2084", "arib-std-b67"):
        die(f"{p.name} is HDR: make an SDR copy with normalize.sh --sdr and use that one", 3)


def decode(p, i, pix, extra="", start=0.0, length=None, key=None):
    """ffmpeg command that writes raw frames: upright, constant rate, right colours."""
    matrix = i["matrix"] if i["matrix"] not in (None, "unknown", "gbr") else "bt709" if i["height"] >= 720 else "smpte170m"
    vf = [f"fps={i['fps']}:start_time=0"]
    if i["matrix"] != "gbr":
        vf.append(f"setparams=colorspace={matrix}")
    vf.append(f"scale={i['width']}:{i['height']}:flags=bicubic+accurate_rnd+full_chroma_int")
    if key:
        vf += ["format=yuva444p", f"chromakey=0x{key['yuv']}:{key['similarity']}:{key['blend']}:yuv=1", f"format={pix}", f"despill=type={key['screen']}:mix=0.6"]
    return ffmpeg(*(["-ss", f"{start:.3f}"] if start else []), *(["-t", f"{length:.3f}"] if length else []), "-i", p, "-map", "0:v:0", "-an", "-sn",
                  "-vf", ",".join(vf) + extra, "-f", "rawvideo", "-pix_fmt", pix, "-")


def screen(p, i):
    """Is there an even green or blue cloth behind? Looks at the chroma of the top and the sides."""
    w, h, n = 64, 36, 8
    per = w * h * 3
    border = [y * w + x for y in range(h * 2 // 3) for x in range(w) if y < 5 or x < 6 or x >= w - 6]
    votes, us, vs, ys = {"green": 0, "blue": 0}, [], [], []
    frames = 0
    for k in range(n):
        at = i["duration"] * (k + .5) / n
        d = run(ffmpeg("-ss", f"{at:.3f}", "-i", p, "-map", "0:v:0", "-frames:v", 1, "-vf", f"scale={w}:{h}:flags=area,format=yuv444p", "-f", "rawvideo", "-"))
        if len(d) < per:
            continue
        frames += 1
        px = [(d[j], d[w * h + j], d[2 * w * h + j]) for j in border]
        for name, test in (("green", lambda u, v: v < 105 and u < 120), ("blue", lambda u, v: u > 150 and v < 126)):
            hit = [c for c in px if test(c[1], c[2])]
            if len(hit) < .7 * len(px):
                continue
            mu, mv = (sorted(c[k] for c in hit)[len(hit) // 2] for k in (1, 2))
            even = sum(abs(c[1] - mu) + abs(c[2] - mv) < 24 for c in hit)
            if even >= .9 * len(hit):
                votes[name] += 1
                ys.append(sorted(c[0] for c in hit)[len(hit) // 2]); us.append(mu); vs.append(mv)
    best = max(votes, key=votes.get)
    if not frames or votes[best] < .8 * frames:
        return None
    y, u, v = (sorted(x)[len(x) // 2] for x in (ys, us, vs))
    # half of the way from the cloth to grey: skin, hair and neutral clothes stay on the other side
    far = ((u - 128) ** 2 + (v - 128) ** 2) ** .5 / (255 * 2 ** .5)
    return {"screen": best, "yuv": f"{y:02x}{u:02x}{v:02x}", "similarity": round(max(.03, far * .5), 3), "blend": round(max(.02, far * .25), 3)}


def moments(p, i, seconds, count=3):
    """Starts of the samples: around the sharpest changes, such as a hand that comes in. The sum over
    the sample would favour a camera that moves slowly, which is much easier to cut out."""
    total = i["duration"]
    if total <= seconds * 2:
        return [0.0]
    w, h, rate = 48, 27, 4
    sparse = ["-skip_frame", "nokey"] if total > 600 else []
    d = run(ffmpeg(*sparse, "-i", p, "-map", "0:v:0", "-vf", f"fps={rate},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"))
    f = [d[k:k + w * h] for k in range(0, len(d) - w * h + 1, w * h)]
    peaks = sorted(((sum(abs(a - b) for a, b in zip(x, y)), k / rate) for k, (x, y) in enumerate(zip(f, f[1:]), 1)), reverse=True)
    picked = []
    for _, at in peaks:
        at = round(max(0.0, min(at - seconds / 3, total - seconds)), 2)
        if all(abs(at - x) >= seconds for x in picked):
            picked.append(at)
        if len(picked) == count:
            break
    return sorted(picked)


# ---------------------------------------------------------------- Robust Video Matting

def model(name, install):
    file, digest, mb = MODELS[name]
    path = HOME / file
    first = not (HOME / "uv").is_dir()
    if path.is_file() and not first:
        return path
    if not shutil.which("uv"):
        die("uv is not installed", 5)
    if not install:
        what = ([f"its {name} model ({mb} MB, from its GitHub release, checksum verified)"] if not path.is_file() else []) + (["ONNX Runtime and NumPy (about 50 MB, 140 MB on disk)"] if first else [])
        die("Robust Video Matting is not downloaded: " + " and ".join(what) + ". Its licence is GPL-3.0; it is used as a separate download, "
            "not as part of this plugin. Ask the user, then repeat with --install", 3)
    HOME.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        part = path.with_suffix(".part")
        try:
            with urllib.request.urlopen(URL + file, timeout=60) as r, open(part, "wb") as fh:
                shutil.copyfileobj(r, fh)
            if hashlib.sha256(part.read_bytes()).hexdigest() != digest:
                die("the downloaded model does not match its checksum; deleted")
            part.rename(path)
        except OSError as e:
            die(f"could not download the model: {e}")
        finally:
            part.unlink(missing_ok=True)
    return path


def cutter(path, i, analysis, skip):
    ratio = min(1.0, ANALYSIS[analysis] / max(i["width"], i["height"]))
    return ["uv", "run", "-q", "--script", str(HERE / "matte.py"), str(path), str(i["width"]), str(i["height"]), f"{ratio:.5f}", str(skip)]


def chain(cmds):
    """Run programs joined by pipes; stop them all if one fails. Returns what each wrote on stderr."""
    env = os.environ | {"UV_CACHE_DIR": str(HOME / "uv")}
    with tempfile.TemporaryDirectory(prefix="bg-", dir=workdir()) as td:
        logs = [open(Path(td) / str(k), "w+b") for k in range(len(cmds))]
        procs, prev = [], None
        try:
            for k, c in enumerate(cmds):
                last = k == len(cmds) - 1
                q = subprocess.Popen(c, stdin=prev or subprocess.DEVNULL, stdout=subprocess.DEVNULL if last else subprocess.PIPE, stderr=logs[k], env=env)
                if prev:
                    prev.close()
                prev = q.stdout
                procs.append(q)
            for q in reversed(procs):
                q.wait()
        finally:
            for q in procs:
                if q.poll() is None:
                    q.terminate()
                    q.wait()
        text = []
        for f in logs:
            f.seek(0)
            text.append(f.read().decode(errors="replace").strip())
            f.close()
    bad = [t[-400:] for q, t in zip(procs, text) if q.returncode]
    if bad:
        die("the video could not be processed: " + " | ".join(t for t in bad if t))
    return text


# ---------------------------------------------------------------- writing

def workdir():
    d = cleanup.CACHE / "kdenlive"
    d.mkdir(parents=True, exist_ok=True)
    return d


def background(value, i):
    """ffmpeg input and filter for what goes behind."""
    size = f"{i['width']}:{i['height']}"
    fit = f"scale={size}:force_original_aspect_ratio=increase,crop={size},fps={i['fps']},setsar=1,format=gbrp"
    p = Path(os.path.abspath(Path(value).expanduser()))
    if p.is_file():
        return (["-loop", "1", "-framerate", str(i["fps"])] if p.suffix.lower() in IMAGES else ["-stream_loop", "-1"]) + ["-i", str(p)], fit
    if re.fullmatch(r"#?[0-9A-Fa-f]{6}", value):
        return ["-f", "lavfi", "-i", f"color=c=0x{value.lstrip('#')}:s={i['width']}x{i['height']}:r={i['fps']}"], "format=gbrp"
    die(f"the background is neither a file nor a colour like #1E3A5F: {value}", 2)


def raw_input(i):
    return ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{i['width']}x{i['height']}", "-r", str(i["fps"]), "-i", "-"]


def encoder(fps):
    """The plugin's encoder table, in the quality used for YouTube."""
    script = ('. "$PLUGIN_DIR/scripts/lib/portable.sh"; . "$PLUGIN_DIR/scripts/lib/config.sh"; . "$PLUGIN_DIR/scripts/lib/encoders.sh"; '
              'ENC_FFMPEG=(bash "$1" ffmpeg); enc_pick youtube || exit 1; echo "$ENC_CODEC"; enc_vf_suffix; echo; enc_ffmpeg_pre; echo --; enc_ffmpeg_video youtube "$2"')
    r = subprocess.run(["bash", "-c", script, "x", str(HERE / "kmedia.sh"), str(round(fps * 2))], env=os.environ | {"PLUGIN_DIR": str(PLUGIN)}, capture_output=True, text=True)
    if r.returncode:
        die(r.stderr.strip()[-300:] or "no video encoder works")
    name, suffix, *rest = r.stdout.splitlines()
    cut = rest.index("--")
    return name, suffix, rest[:cut], rest[cut + 1:]


def writer(p, i, out, behind, suffix):
    """ffmpeg command that takes raw rgba frames and writes the result with the original sound."""
    to709 = "scale=out_color_matrix=bt709:out_range=tv:flags=bicubic+accurate_rnd+full_chroma_int"
    sound = ["-map", "1:a:0?"]
    if behind is None:
        video = (["-c:v", "ffv1", "-level", "3", "-g", "1", "-slices", "16"], "yuva420p", "copy") if suffix == ".mkv" else (
            ["-c:v", "prores_ks", "-profile:v", "4444", "-alpha_bits", "8", "-vendor", "apl0"], "yuva444p10le", "pcm_s16le")
        codec, pix, audio = video
        return "ffv1" if suffix == ".mkv" else "prores_ks", ffmpeg(*raw_input(i), "-i", p, "-map", "0:v", *sound, "-vf", f"{to709},format={pix}", *codec, *TAGS, "-c:a", audio, out)
    name, upload, pre, codec = encoder(i["fps"])
    extra, fit = background(behind, i)
    graph = f"[2:v:0]{fit}[b];[0:v]format=gbrap[f];[b][f]overlay=format=gbrp:shortest=1,{to709},format=yuv420p{upload}[v]"
    return name, ffmpeg(*pre, *raw_input(i), "-i", p, *extra, "-filter_complex", graph, "-map", "[v]", *sound, *codec, *TAGS,
                        *(["-c:a", "copy"] if i["audio"] == "aac" else ["-c:a", "aac", "-b:a", "256k"]), "-movflags", "+faststart", out)


def target(path, used, behind, force):
    p = Path(os.path.abspath(Path(path).expanduser()))
    good = {".mp4"} if behind else {".mkv", ".mov"}
    if p.suffix.lower() not in good:
        die(f"{'with a background the output is' if behind else 'a transparent video is'} {' or '.join(sorted(good))}, not {p.suffix or 'a name without extension'}", 2)
    if any(p.resolve() == s.resolve() for s in used):
        die(f"the output is the original: {p}. Choose another name; originals are never replaced", 2)
    if p.exists() and not force:
        die(f"the output already exists: {p}. Ask the user, then use another name or --force", 3)
    return p


def choose(a, p, i):
    """(method, key): what the clip needs, or what the user asked for."""
    key = screen(p, i) if a.method != "ai" else None
    if a.method == "screen" and not key:
        die("no even green or blue cloth fills the top and the sides of this video; use --method ai", 1)
    return ("screen", key) if key else ("ai", None)


def space(i, suffix):
    return i["width"] * i["height"] * float(i["fps"]) * i["duration"] * BYTES_PER_PIXEL[suffix]


# ---------------------------------------------------------------- commands

def cmd_check(a):
    r = subprocess.run([*KMEDIA, "ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True)
    lacks = [f for f in ("chromakey", "despill", "overlay") if f" {f} " not in r.stdout]
    for n, (file, _, mb) in MODELS.items():
        print(f"RVM {n} model: " + ("downloaded" if (HOME / file).is_file() else f"not downloaded ({mb} MB, on demand)"))
    print("uv: " + ("OK" if shutil.which("uv") else "MISSING (only the green screen works)"))
    print("ffmpeg filters: " + ("OK" if not lacks else "MISSING " + " ".join(lacks)))
    st = 5 if r.returncode else 1 if lacks or not shutil.which("uv") else 0
    print("STATUS " + {0: "ok", 1: "degraded", 5: "missing"}[st])
    return st


def cmd_analyze(a):
    p = source(a.file)
    i = probe(p)
    key = screen(p, i)
    return done(source=str(p), width=i["width"], height=i["height"], fps=str(i["fps"]), duration=round(i["duration"], 2), sound=bool(i["audio"]),
                hdr=i["transfer"] in ("smpte2084", "arib-std-b67"), method="screen" if key else "ai", screen=key, most_movement_at=moments(p, i, a.seconds),
                estimated_mb={k: round(space(i, k) / 1e6) for k in BYTES_PER_PIXEL})


def cmd_preview(a):
    p = source(a.file)
    i = probe(p)
    not_hdr(p, i)
    outdir = Path(os.path.abspath(Path(a.output).expanduser()))
    finals = [outdir / f"{p.stem}_background_preview.{x}" for x in ("mp4", "jpg")]
    for f in finals:
        if f.exists() and not a.force:
            die(f"the output already exists: {f}. Use another folder or --force", 3)
    method, key = choose(a, p, i)
    net = model(a.model, a.install) if method == "ai" else None
    versions = ["screen"] if method == "screen" else list(ANALYSIS)
    at = [min(max(0.0, x), max(0.0, i["duration"] - .5)) for x in a.at] if a.at else moments(p, i, a.seconds)
    length = min(a.seconds, i["duration"])
    behind = a.background or "#FF00FF"  # a colour that nobody wears, so that every fault shows
    short = dict(i, audio=None)
    speed, empty = {}, False
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bg-", dir=workdir()) as td:
        w = Path(td)
        pieces = []
        for k, t in enumerate(at):
            before = min(t, WARM_UP) if method == "ai" else 0.0
            skip = round(before * i["fps"])
            made = []
            for v in versions:
                f = w / f"{k}_{v}.mp4"
                name, write = writer(p, short, f, behind, ".mp4")
                begin = time.time()
                if method == "ai":
                    log = chain([decode(p, i, "rgb24", start=t - before, length=before + length), cutter(net, i, v, skip), write])
                    info = json.loads(log[1].split("MATTE ")[-1])
                    empty = empty or info["coverage"] < .02
                    count = info["frames"] + skip
                else:
                    chain([decode(p, i, "rgba", start=t, length=length, key=key), write])
                    count = length * i["fps"]
                speed.setdefault(v, []).append((time.time() - begin) / max(1, count))
                made.append(f)
            o = w / f"{k}_o.mp4"
            run(ffmpeg(*(["-ss", f"{t:.3f}"] if t else []), "-t", f"{length:.3f}", "-i", p, "-map", "0:v:0", "-vf", f"fps={i['fps']}:start_time=0,scale={i['width']}:{i['height']},format=yuv420p", "-c:v", "libx264", "-crf", 14, "-preset", "veryfast", o))
            row = [o, *made]
            n = len(row)
            side = f"scale=-2:{540 if i['width'] >= i['height'] else 960},setsar=1"
            s = w / f"{k}.mp4"
            run(ffmpeg(*[x for f in row for x in ("-i", f)], "-filter_complex", ";".join(f"[{j}:v]{side}[p{j}]" for j in range(n)) + ";" + "".join(f"[p{j}]" for j in range(n)) + f"hstack={n}:shortest=1[v]",
                       "-map", "[v]", "-c:v", "libx264", "-crf", 16, "-preset", "veryfast", "-pix_fmt", "yuv420p", s))
            pieces.append(s)
        (w / "list.txt").write_text("".join(f"file '{x.name}'\n" for x in pieces))
        run(ffmpeg("-f", "concat", "-i", w / "list.txt", "-c", "copy", "-movflags", "+faststart", w / "all.mp4"))
        total = length * len(at)
        run(ffmpeg("-i", w / "all.mp4", "-vf", f"fps={6 / total:.5f},scale=1800:-2,tile=1x6", "-frames:v", 1, "-q:v", 3, w / "all.jpg"))
        for f, made in zip(finals, (w / "all.mp4", w / "all.jpg")):
            shutil.copyfile(made, f)
    if empty:
        warn("almost nothing was kept: the model only finds people. It does not work for objects or animals")
    ask = cleanup.offer("rvm") if method == "ai" else None
    return done(source=str(p), method=method, screen=key, columns=["original", *versions], samples_at=at, seconds=length, video=str(finals[0]), sheet=str(finals[1]),
                estimated_minutes={v: round(sum(s) / len(s) * i["duration"] * float(i["fps"]) / 60, 1) for v, s in speed.items()},
                estimated_mb={k: round(space(i, k) / 1e6) for k in BYTES_PER_PIXEL}, **({"cleanup": ask} if ask else {}))


def cmd_run(a):
    p = source(a.file)
    i = probe(p)
    not_hdr(p, i)
    used = [p]
    if a.background:
        background(a.background, i)
        used += [Path(os.path.abspath(Path(a.background).expanduser()))]
    out = target(a.output, used, a.background, a.force)
    method, key = choose(a, p, i)
    net = model(a.model, a.install) if method == "ai" else None
    out.parent.mkdir(parents=True, exist_ok=True)
    suffix = out.suffix.lower()
    need, free = space(i, suffix), shutil.disk_usage(out.parent).free
    if need > free * .9:
        die(f"not enough space in {out.parent}: about {need / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free")
    part = out.with_name(f".{out.stem}.part{suffix}")  # next to the result: it may not fit anywhere else
    begin = time.time()
    try:
        name, write = writer(p, i, part, a.background, suffix)
        if method == "ai":
            log = chain([decode(p, i, "rgb24"), cutter(net, i, a.analysis, 0), write])
            info = json.loads(log[1].split("MATTE ")[-1])
        else:
            chain([decode(p, i, "rgba", key=key), write])
            info = None
        new = probe(part, count=True)
        if info and new["packets"] != info["frames"]:
            die(f"{new['packets']} frames were written instead of {info['frames']}; not delivered")
        if abs(new["packets"] / float(i["fps"]) - i["duration"]) > .2 or abs(new["duration"] - i["duration"]) > .2:
            die(f"the result lasts {new['duration']:.2f} s instead of {i['duration']:.2f} s; not delivered")
        if bool(new["audio"]) != bool(i["audio"]):
            die("the sound was lost; not delivered")
        if not a.background and "yuva" not in new["pix_fmt"]:
            die("the result has no transparency; not delivered")
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
    if info and info["coverage"] < .02:
        warn("almost nothing was kept: the model only finds people. It does not work for objects or animals")
    ask = cleanup.offer("rvm") if method == "ai" else None
    return done(source=str(p), output=str(out), method=method, **({"analysis": a.analysis, "model": a.model, "coverage": info["coverage"]} if info else {"screen": key}),
                transparent=not a.background, encoder=name, frames=new["packets"], fps=str(i["fps"]), duration=round(new["duration"], 2), sound=new["audio"],
                mb=round(out.stat().st_size / 1e6, 1), minutes=round((time.time() - begin) / 60, 1), **({"cleanup": ask} if ask else {}))


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so that a stopped job also removes its files
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.set_defaults(f=cmd_check)
    c = sub.add_parser("analyze"); c.add_argument("file"); c.add_argument("--seconds", type=float, default=3.0); c.set_defaults(f=cmd_analyze)
    for name, f in (("preview", cmd_preview), ("run", cmd_run)):
        c = sub.add_parser(name)
        c.add_argument("file")
        c.add_argument("-o", "--output", required=True, help="a folder" if name == "preview" else ".mkv, .mov or, with --background, .mp4")
        c.add_argument("--method", choices=["auto", "screen", "ai"], default="auto")
        c.add_argument("--model", choices=list(MODELS), default="light")
        c.add_argument("--background", help="image, video or #RRGGBB")
        c.add_argument("--install", action="store_true", help="download what is missing; only after the user says yes")
        c.add_argument("--force", action="store_true", help="replace an existing output")
        if name == "preview":
            c.add_argument("--at", type=float, nargs="+", help="seconds where the samples start")
            c.add_argument("--seconds", type=float, default=3.0)
        else:
            c.add_argument("--analysis", choices=list(ANALYSIS), default="close")
        c.set_defaults(f=f)
    a = ap.parse_args()
    if getattr(a, "seconds", 1) <= 0:
        die("--seconds must be positive", 2)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
