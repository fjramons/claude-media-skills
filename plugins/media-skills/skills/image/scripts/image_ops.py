#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11,<3.15"
# dependencies = ["pillow>=11,<13", "pillow-heif>=0.20,<2"]
# ///
"""Photo and bitmap work with the local GIMP, darktable, PhotoCraft, Upscayl and rembg.

  image_ops.py check                         status of every engine
  image_ops.py info FILE...                  size, mode, transparency, GPS, camera (reads only)
  image_ops.py edit FILE -o OUT [-o OUT2] [tone and size options]       (GIMP)
  image_ops.py batch FILE|DIR... -o OUTDIR [--ext jpg] [same options]   (GIMP)
  image_ops.py compose SPEC.json -o OUT [-o OUT2]   thumbnail, collage, text on photo (GIMP)
  image_ops.py cutout FILE... -o OUT|DIR [--model M] [--install]        (rembg, PhotoCraft)
  image_ops.py cutout FILE... --compare -o DIR   both programs side by side in DIR/compare.jpg
  image_ops.py upscale FILE -o OUT [--scale 2|3|4] [--model M]          (Upscayl)
  image_ops.py erase FILE -o OUT --box X,Y,W,H [--box ...] [--try-anyway]   (PhotoCraft)
  image_ops.py psd FILE.psd -o OUT --ops OPS.json   change a PSD keeping it editable (PhotoCraft)
  image_ops.py develop RAW... -o OUT|DIR [--exposure EV] [--match-camera] ...  (darktable)
  image_ops.py sheet FILE... -o OUT.jpg      all of them small in one picture, to review them
  image_ops.py fonts [FILTER]                fonts GIMP can use
  image_ops.py commands [ID|GROUP]           PhotoCraft commands and parameters, for psd

Every engine works on COPIES in a private staging folder, the only one it can see, without
network. The original is never opened for writing and an existing output is never replaced
without --force. Results are opened again and measured before reporting success.
Last line: RESULT_OK {json}. Exit codes: 0 ok, 1 failed, 2 usage, 3 needs a decision from the
user, 4 needs an accepted limitation, 5 application missing.
"""
import argparse
import base64
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parents[2]
sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))
import cleanup  # noqa: E402
import mediaconfig  # noqa: E402
from PIL import ExifTags, Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat  # noqa: E402

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

TAG = "[image]"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"  # macOS
# macOS translates style names ("Arial Negrita"), but not those of this family, which every Mac has
BOLD_FONT = "Avenir Next Bold" if sys.platform == "darwin" else "DejaVu Sans Bold"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "claude-media-skills" / "image"
RAW = {".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".sr2", ".raf", ".orf", ".rw2", ".pef", ".srw", ".dng", ".rwl", ".x3f", ".raw"}
READ = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".bmp", ".gif", ".psd", ".xcf"}
WRITE = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".psd", ".xcf"}
APPS = {  # name: (command, needs the GPU device, what for)
    "gimp": ("gimp-console", False, "edit, batch, compose"),
    "darktable": ("darktable-mcp", False, "develop (RAW)"),
    "photocraft": ("photocraft-cli", False, "erase, psd"),
    "upscayl": ("/app/upscayl/resources/bin/upscayl-bin", True, "upscale"),
}
CUTOUT_MB = {"isnet-general-use": 179, "u2netp": 5, "birefnet-general-lite": 225, "birefnet-portrait": 973}


def die(msg, code=1):
    print(f"{TAG} ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"{TAG} WARNING: {msg}", file=sys.stderr)


def done(**data):
    print("RESULT_OK " + json.dumps(data, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- sandboxed engines

def detect(app):
    r = subprocess.run(["bash", str(PLUGIN / "scripts" / "env_detect"), app], capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"found": False}


def tool_path(app, info):
    """The command-line tool of an application that is not a Flatpak, or None when it does not bring it."""
    name = os.path.basename(APPS[app][0])
    if info["kind"] == "macapp":
        inside = Path(info["path"]) / "Contents"
        return next((str(p) for p in (inside / "MacOS" / name, inside / "Resources" / "bin" / name) if p.is_file()), None)
    return shutil.which(name) or next((str(p) for p in [Path(info["path"]).parent / name] if p.exists()), None)


def confined(info):
    """Whether the programs of this installation can be closed to one folder without network."""
    return info["kind"] == "flatpak" or (sys.platform == "linux" and bool(shutil.which("bwrap"))) \
        or (sys.platform == "darwin" and os.access(SANDBOX_EXEC, os.X_OK))


def sandbox(app, stage, info=None):
    """Command prefix that runs `app` seeing only `stage`, without network."""
    info = info or detect(app)
    if not info.get("found"):
        die(f"{app} is not installed (needed for: {APPS[app][2]}). See the install hints in SKILL.md", 5)
    command, gpu, _ = APPS[app]
    if info["kind"] == "flatpak":
        return ["flatpak", "run", "--sandbox", f"--filesystem={stage}", *(["--device=dri"] if gpu else []),
                *[f"--env={k}={v}" for k, v in stage_env(stage).items()], f"--command={command}", info["path"]]
    binary = tool_path(app, info)
    if not binary:
        die(f"{app} was found at {info['path']} but its command-line tool {os.path.basename(command)} was not"
            + (". darktable 5.8.0 for macOS was published without it: it needs a later version" if app == "darktable" and info["kind"] == "macapp" else ""), 5)
    env = ["env", *[f"{k}={v}" for k, v in stage_env(stage).items()]]
    if sys.platform == "linux" and shutil.which("bwrap"):
        hide = [x for d in ("/home", "/root", "/tmp", "/media", "/mnt", "/run") if os.path.isdir(d) for x in ("--tmpfs", d)]
        real = os.path.realpath(binary)
        return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", *hide,
                "--ro-bind", real, real, "--bind", str(stage), str(stage), "--unshare-all", "--die-with-parent",
                "--setenv", "HOME", str(stage), *env, real]
    if sys.platform == "darwin" and confined(info):
        real = os.path.realpath(binary)
        bundle = os.path.realpath(info["path"]) if info["kind"] == "macapp" else os.path.dirname(real)
        params = {"HOME": os.path.realpath(Path.home()), "WORK": os.path.realpath(stage), "STATE": os.path.realpath(stage), "APP": bundle}
        return [SANDBOX_EXEC, "-f", str(PLUGIN / "scripts" / "lib" / "macos.sb"), *[x for k, v in params.items() for x in ("-D", f"{k}={v}")],
                *env, *[f"{k}={stage}" for k in ("HOME", "CFFIXED_USER_HOME", "TMPDIR")], real]
    if "no-sandbox" not in mediaconfig.get("ACCEPTED_LIMITATIONS_IMAGE", "").split(","):
        die(f"{app} cannot be sandboxed here (install bubblewrap or the Flatpak). Continue without a sandbox "
            "only if the user accepts the limitation no-sandbox", 4)
    return [*env, binary]


def stage_env(stage):
    return {"GIMP3_DIRECTORY": f"{stage}/.gimp", "GIMP_JOB": f"{stage}/job.json"}


def engine(cmd, timeout, what):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        die(f"{what} did not finish in {timeout} s")
    return r


def gimp(stage, jobs, timeout=None):
    shutil.copy(HERE / "gimp_job.py", stage / "gimp_job.py")
    (stage / "job.json").write_text(json.dumps(jobs), encoding="utf-8")
    code = f"exec(compile(open({str(stage / 'gimp_job.py')!r}).read(), 'gimp_job.py', 'exec'))"
    r = engine([*sandbox("gimp", stage), "-i", "-d", "--batch-interpreter=python-fu-eval", "-b", code, "--quit"],
               timeout or 90 + 20 * len(jobs), "GIMP")
    result = stage / "job.json.result"
    if not result.is_file():
        die("GIMP produced no result: " + (r.stderr or r.stdout)[-600:])
    return json.loads(result.read_text(encoding="utf-8"))


class DarktableMCP:
    """Minimal MCP stdio client for darktable-mcp: the only way to set darktable modules by name."""

    def __init__(self, stage, timeout):
        cfg = stage / ".darktable"
        cfg.mkdir()
        self.p = subprocess.Popen([*sandbox("darktable", stage), "--configdir", str(cfg)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.timer = threading.Timer(timeout, self.p.kill)
        self.timer.start()
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                "clientInfo": {"name": "media-skills", "version": "1"}})
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, msg):
        try:
            self.p.stdin.write(json.dumps(msg) + "\n")
            self.p.stdin.flush()
        except BrokenPipeError:
            raise RuntimeError("darktable stopped unexpectedly") from None

    def rpc(self, method, params):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        for line in self.p.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("id") == self.n:
                if "error" in d:
                    raise RuntimeError(d["error"].get("message", "darktable error"))
                return d["result"]
        raise RuntimeError("darktable stopped or took too long")

    def call(self, tool, **args):
        r = self.rpc("tools/call", {"name": tool, "arguments": args})
        if r.get("isError"):
            raise RuntimeError(" ".join(c.get("text", "") for c in r["content"])[:400])
        return r["content"]

    def close(self):
        self.timer.cancel()
        try:
            self.p.stdin.close()
            self.p.wait(15)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()


# ---------------------------------------------------------------- files

def source(path, kinds=READ):
    p = Path(os.path.abspath(Path(path).expanduser()))
    if not p.is_file():
        die(f"file not found: {p}", 2)
    if p.suffix.lower() not in kinds:
        hint = " (RAW: use develop)" if p.suffix.lower() in RAW else ""
        die(f"unsupported format: {p.name}{hint}", 2)
    return p


def target(path, sources, force, kinds=WRITE):
    p = Path(os.path.abspath(Path(path).expanduser()))
    if p.suffix.lower() not in kinds:
        die(f"unsupported output format: {p.name} (use {', '.join(sorted(kinds))})", 2)
    if any(p.resolve() == s.resolve() for s in sources):
        die(f"the output is the original: {p}. Choose another name; originals are never replaced", 2)
    if p.exists() and not force:
        die(f"the output already exists: {p}. Ask the user, then use another name or --force", 3)
    return p


def deliver(staged, final):
    """Copy next to the destination and rename, so a failure never leaves half a file."""
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.with_name(f".{final.name}.part")
    shutil.copyfile(staged, tmp)
    os.replace(tmp, final)


def measure(path):
    """Open the result for real. PSD and XCF: Pillow reads the PSD composite; XCF only by size."""
    if path.suffix.lower() == ".xcf":
        if path.stat().st_size < 100 or not path.read_bytes()[:9] == b"gimp xcf ":
            die(f"the result is not a valid XCF: {path.name}")
        return {"path": str(path), "bytes": path.stat().st_size}
    try:
        with Image.open(path) as im:
            im.load()
            d = {"path": str(path), "size": list(im.size), "mode": im.mode, "bytes": path.stat().st_size}
            if "A" in im.getbands():
                lo, hi = im.getchannel("A").getextrema()
                d["transparent"] = lo < 255
                if hi == 0:
                    die(f"the result is completely transparent: {path.name}")
            return d
    except (OSError, SyntaxError) as e:
        die(f"the result cannot be opened: {path.name}: {e}")


class Stage:
    def __enter__(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        self.path = Path(tempfile.mkdtemp(prefix="job-", dir=CACHE))
        return self.path

    def __exit__(self, *_):
        shutil.rmtree(self.path, ignore_errors=True)


def numbers(text, n, what, kind=int):
    try:
        v = [kind(x) for x in text.replace("x", ",").split(",")]
        assert len(v) == n
        return v
    except (ValueError, AssertionError):
        die(f"{what}: expected {n} numbers, got {text!r}", 2)


# ---------------------------------------------------------------- commands

def cmd_check(_a):
    missing = []
    for app, (_c, _g, use) in APPS.items():
        i = detect(app)
        if i.get("found"):
            lacks = "" if i["kind"] == "flatpak" or tool_path(app, i) else f", WITHOUT {os.path.basename(_c)}: it cannot be used"
            if lacks:
                missing.append(app)
            box = "sandbox ok" if confined(i) else "NO SANDBOX"
            print(f"{app}: {i.get('version') or '?'} ({i['kind']}, {box}{lacks}) - {use}")
        else:
            missing.append(app)
            print(f"{app}: not installed - {use}")
    model = model_dir() / "models" / "isnet-general-use"
    print("rembg model isnet-general-use: " + ("downloaded" if model.is_dir() and (model_dir() / "uv").is_dir() else "not downloaded (179 MB, plus about 500 MB of packages, on demand) - cutout"))
    print("setup: " + ("done" if mediaconfig.get("SETUP_DONE_IMAGE") else "pending"))
    print("STATUS " + ("missing" if "gimp" in missing else "degraded" if missing else "ok"))
    return 5 if "gimp" in missing else 1 if missing else 0


def cmd_info(a):
    out = []
    for f in a.files:
        p = source(f, READ | RAW)
        d = {"path": str(p), "bytes": p.stat().st_size}
        if p.suffix.lower() in RAW:
            d["raw"] = True
        elif p.suffix.lower() == ".xcf":
            d["layers"] = "GIMP project"
        else:
            try:
                with Image.open(p) as im:
                    exif = im.getexif()
                    d |= {"size": list(im.size), "shown_size": list(ImageOps.exif_transpose(im).size), "mode": im.mode,
                          "format": im.format, "alpha": "A" in im.getbands(),
                          "gps": bool(exif.get_ifd(ExifTags.IFD.GPSInfo)),
                          "camera": str(exif.get(272, "")).strip("\0 ") or None,
                          "color_profile": bool(im.info.get("icc_profile"))}
            except (OSError, SyntaxError) as e:
                die(f"cannot read {p.name}: {e}")
        out.append(d)
        print(json.dumps(d, ensure_ascii=False))
    return done(files=out)


def tone_ops(a):
    ops = []
    if a.crop:
        x, y, w, h = numbers(a.crop, 4, "--crop")
        ops.append({"op": "crop", "x": x, "y": y, "w": w, "h": h})
    if a.resize:
        w, h = numbers(a.resize, 2, "--resize")
        if min(w, h) < 1:
            die("--resize: the size must be positive", 2)
        ops.append({"op": "resize", "w": w, "h": h, "fit": a.fit, "focus": numbers(a.focus, 2, "--focus", float), "enlarge": a.enlarge})
    if a.auto:
        ops.append({"op": "auto"})
    if a.exposure:
        ops.append({"op": "exposure", "ev": a.exposure})
    if a.black or a.white != 1:
        if not 0 <= a.black < a.white <= 1:
            die("--black and --white: 0 <= black < white <= 1", 2)
        ops.append({"op": "levels", "black": a.black, "white": a.white})
    if a.gamma != 1:
        ops.append({"op": "gamma", "value": a.gamma})
    if a.contrast:
        if not -1 <= a.contrast <= 1:
            die("--contrast goes from -1 to 1", 2)
        ops.append({"op": "contrast", "value": a.contrast})
    if a.saturation != 1:
        ops.append({"op": "saturation", "scale": a.saturation})
    if a.kelvin:
        ops.append({"op": "kelvin", "value": a.kelvin})
    if a.sharpen:
        ops.append({"op": "sharpen", "amount": a.sharpen})
    return ops


def staged_input(p, stage, name):
    """HEIC/AVIF go through Pillow (GIMP builds differ in the codecs they carry), and so do photos
    with an EXIF rotation, which GIMP ignores without a window: a portrait would come out lying down."""
    heif = p.suffix.lower() in (".heic", ".heif", ".avif")
    turned = False
    if not heif and p.suffix.lower() in (".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".png"):
        try:
            with Image.open(p) as im:
                turned = im.getexif().get(274, 1) != 1 and im.mode in ("RGB", "RGBA", "L")
        except (OSError, SyntaxError):
            pass  # a broken file: the program reports it
    if heif or turned:
        dst = stage / f"{name}.tif"
        with Image.open(p) as im:
            baked = ImageOps.exif_transpose(im)  # also clears the rotation tag
            baked.save(dst, icc_profile=im.info.get("icc_profile"), exif=baked.getexif())
    else:
        dst = stage / f"{name}{p.suffix.lower()}"
        shutil.copyfile(p, dst)
    return str(dst)


def staged_item(p, stage, name, trim):
    """Layers are trimmed to what is visible, so x, y, w and h refer to the subject, not to empty margins."""
    path = staged_input(p, stage, name)
    if trim and p.suffix.lower() in (".png", ".webp", ".tif", ".tiff"):
        with Image.open(path) as im:
            if "A" in im.getbands():
                box = im.getchannel("A").point(lambda v: 255 if v > 25 else 0).getbbox()
                if box and box != (0, 0, *im.size):
                    path = str(stage / f"{name}_trim.png")
                    im.crop(box).save(path)
    return path


def cmd_edit(a):
    p = source(a.file)
    outs = [target(o, [p], a.force) for o in a.output]
    ops = tone_ops(a)
    with Stage() as st:
        staged = [st / f"out{i}{o.suffix.lower()}" for i, o in enumerate(outs)]
        r = gimp(st, [{"input": staged_input(p, st, "in"), "ops": ops, "strip": a.strip_metadata,
                       "outputs": [{"path": str(s), "quality": a.quality} for s in staged]}])[0]
        if not r["ok"]:
            die(r["error"])
        for s, o in zip(staged, outs):
            measure(s)
            deliver(s, o)
    return done(source=str(p), outputs=[measure(o) for o in outs], ops=[o["op"] for o in ops])


def cmd_batch(a):
    files = []
    for f in a.files:
        d = Path(os.path.abspath(Path(f).expanduser()))
        files += sorted(x for x in d.iterdir() if x.suffix.lower() in READ and x.is_file()) if d.is_dir() else [source(f)]
    if not files:
        die("no images found", 2)
    outdir = Path(os.path.abspath(Path(a.output).expanduser()))
    outs = [target(outdir / f"{f.stem}{a.suffix}.{(a.ext or f.suffix.lstrip('.')).lower().replace('heic', 'jpg').replace('heif', 'jpg')}", files, a.force) for f in files]
    if len({str(o).lower() for o in outs}) != len(outs):
        die("two inputs would get the same output name; process them in separate folders", 2)
    ops = tone_ops(a)
    with Stage() as st:
        staged = [st / f"out{i}{o.suffix.lower()}" for i, o in enumerate(outs)]
        rs = gimp(st, [{"input": staged_input(f, st, f"in{i}"), "ops": ops, "strip": a.strip_metadata,
                        "outputs": [{"path": str(s), "quality": a.quality}]} for i, (f, s) in enumerate(zip(files, staged))])
        good, bad = [], []
        for f, s, o, r in zip(files, staged, outs, rs):
            if r["ok"]:
                measure(s)
                deliver(s, o)
                good.append({"file": o.name, "size": measure(o).get("size")})
            else:
                bad.append({"file": str(f), "error": r["error"]})
                warn(f"{f.name}: {r['error']}")
    if bad:
        print(json.dumps({"done": len(good), "failed": bad}, ensure_ascii=False))
        die(f"{len(bad)} of {len(files)} images failed; the other {len(good)} are in {outdir}")
    return done(count=len(good), folder=str(outdir), files=good, ops=[o["op"] for o in ops])


def cmd_compose(a):
    spec_path = Path(os.path.abspath(Path(a.spec).expanduser()))
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        w, h = spec["size"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        die(f"cannot read the spec: {e!r} (format in references/recipes.md)", 2)
    root = spec_path.parent
    used = []

    def asset(name):
        q = source(root / Path(name).expanduser())
        used.append(q)
        return q

    bg = asset(spec["background"]) if spec.get("background") else None
    items = spec.get("items", [])
    paths = [asset(i["image"]) if "image" in i else None for i in items]
    outs = [target(o, used, a.force) for o in a.output]
    with Stage() as st:
        ops = []
        if bg:
            ops.append({"op": "resize", "w": w, "h": h, "fit": "cover", "focus": spec.get("focus", [0.5, 0.5])})
            if spec.get("darken"):
                ops.append({"op": "exposure", "ev": -abs(float(spec["darken"]))})
        for n, (i, p) in enumerate(zip(items, paths)):
            if p:
                ops.append({"op": "layer", "path": staged_item(p, st, f"item{n}", i.get("trim", True)), "name": i.get("name", p.stem),
                            **{k: i[k] for k in ("x", "y", "w", "h", "shadow") if k in i}})
            elif "text" in i:
                ops.append({"op": "text", "text": i["text"], "font": i.get("font", BOLD_FONT), "size": i.get("size", h // 9),
                            "x": i.get("x", w // 20), "y": i.get("y", h // 20), "max_w": i.get("max_w", w - 2 * (w // 20)),
                            **{k: i[k] for k in ("color", "align", "shadow") if k in i}})
            else:
                die(f"item {n + 1} needs \"image\" or \"text\"", 2)
        staged = [st / f"out{i}{o.suffix.lower()}" for i, o in enumerate(outs)]
        r = gimp(st, [{"input": staged_input(bg, st, "bg") if bg else None, "canvas": [w, h, spec.get("color")], "ops": ops, "strip": True,
                       "outputs": [{"path": str(s), "quality": a.quality} for s in staged]}])[0]
        if not r["ok"]:
            die(r["error"])
        for s, o in zip(staged, outs):
            measure(s)
            deliver(s, o)
    for t in r["placed"]:
        if t.get("inside") is False:
            warn(f"the text {t['text']!r} does not fit inside the image: {t['box']}")
    return done(outputs=[measure(o) for o in outs], placed=r["placed"])


def model_dir():
    return Path(os.environ.get("REMBG_HOME") or CACHE / "rembg")


def many_outputs(files, output, ext, force):
    o = Path(os.path.abspath(Path(output).expanduser()))
    if len(files) == 1 and o.suffix:
        return [target(o, files, force)]
    if o.suffix:
        die("with several files, -o must be a folder", 2)
    outs = [target(o / f"{f.stem}{ext}", files, force) for f in files]
    if len({str(x).lower() for x in outs}) != len(outs):
        die("two inputs would get the same output name; process them separately", 2)
    return outs


def rembg(st, files, model, home, tag):
    """Cut out the staged files with one rembg model; returns the staged results."""
    outs = [st / f"{tag}{i}.png" for i in range(len(files))]
    pairs = [x for f, o in zip(files, outs) for x in (f, str(o))]
    env = os.environ | {"REMBG_HOME": str(home), "U2NET_HOME": str(home), "UV_CACHE_DIR": str(home / "uv")}  # its own cache, so it can be removed
    r = subprocess.run(["uv", "run", "-q", "--script", str(HERE / "cutout.py"), model, *pairs], env=env, capture_output=True, text=True)
    if r.returncode:
        die("rembg failed: " + r.stderr[-600:])
    return outs


def offer_rembg():
    ask = None if os.environ.get("REMBG_HOME") else cleanup.offer("rembg")  # a folder the user chose is theirs
    return {"cleanup": ask} if ask else {}


def subject(s, name):
    """(kept %, half-transparent %, mask) of a cut-out, or None when nothing was recognised."""
    with Image.open(s) as im:
        if "A" not in im.getbands():
            return None
        alpha = im.getchannel("A")
    hist = alpha.histogram()
    kept = round(100 * sum(hist[128:]) / sum(hist), 1)
    soft = round(100 * sum(hist[25:230]) / max(1, sum(hist[25:])), 1)
    if kept < 1 or kept > 98:
        warn(f"{name}: the subject covers {kept} % of the image; it was probably not recognised; try another --model")
    elif soft > 15:
        warn(f"{name}: {soft} % of the subject is half transparent; look at it over a solid colour")
    return kept, soft, alpha.point(lambda v: 255 if v > 127 else 0)


def compare_cutouts(a, files, home):
    """Cut out with rembg and with PhotoCraft, side by side: neither is best on every photo."""
    folder = Path(os.path.abspath(Path(a.output).expanduser()))
    names = ["rembg", "photocraft"]
    stems = [f.stem if [g.stem for g in files].count(f.stem) == 1 else f.name.replace(".", "_") for f in files]
    finals = {(i, n): folder / f"{stems[i]}_{n}.png" for i in range(len(files)) for n in names}
    page = folder / "compare.jpg"
    old = [str(p) for p in [*finals.values(), page] if p.exists()]
    if old and not a.force:
        die(f"already exists: {', '.join(old[:3])}. Use an empty folder or --force", 3)
    with Stage() as st:
        ins = [staged_input(f, st, f"in{i}") for i, f in enumerate(files)]
        got = {(i, "rembg"): p for i, p in enumerate(rembg(st, ins, a.model, home, "r"))}
        for i, src in enumerate(ins):
            try:
                photocraft(st, src, [("layer.removeBackground", {})], st / f"p{i}.png")
                got[i, "photocraft"] = st / f"p{i}.png"
            except SystemExit:
                warn(f"{files[i].name}: no result from PhotoCraft, so there is nothing to compare with")
        report, shown = [], []
        for i, f in enumerate(files):
            found = {n: subject(got[i, n], f"{stems[i]}_{n}.png") for n in names if (i, n) in got}
            row = {"file": f.name, "candidates": []}
            shown.append(f)
            for n in names:
                if not found.get(n):
                    shown.append(None)
                    continue
                measure(got[i, n])
                deliver(got[i, n], finals[i, n])
                shown.append(finals[i, n])
                row["candidates"].append({"model": n, "path": str(finals[i, n]), "subject_pct": found[n][0], "soft_pct": found[n][1]})
            if not row["candidates"]:
                die(f"no subject was recognised in {f.name}")
            if len(row["candidates"]) == 2:
                m = [found[n][2] for n in names]
                both, either = (ImageStat.Stat(op(*m)).sum[0] for op in (ImageChops.darker, ImageChops.lighter))
                row["agreement_pct"] = round(100 * both / max(1, either), 1)
            report.append(row)
        draw_sheet(shown, 3, st / "compare.jpg")
        deliver(st / "compare.jpg", page)
    return done(compare=str(page), columns=["original", *names], results=report, **offer_rembg())


def cmd_cutout(a):
    files = [source(f) for f in a.files]
    home = model_dir()
    other = a.model == "photocraft"  # no download: PhotoCraft's own subject detection
    if a.compare and other:
        die("--compare already includes PhotoCraft; --model chooses the rembg model", 2)
    folder = Path(a.output).expanduser()
    if a.compare and (folder.suffix or (folder.exists() and not folder.is_dir())):
        die("--compare writes several files: -o must be a folder", 2)
    if not a.compare:
        outs = many_outputs(files, a.output, "_cutout.png", a.force)
        if any(o.suffix.lower() not in (".png", ".webp") for o in outs):
            die("a cut-out needs transparency: use .png or .webp", 2)
    lacks = []
    if not other and not (home / "models" / a.model).is_dir():
        lacks.append(f"the model {a.model} (about {CUTOUT_MB[a.model]} MB)")
    if not other and not (home / "uv").is_dir():
        lacks.append("the rembg packages (about 500 MB on disk)")
    if lacks and not a.install:
        die(f"not downloaded: {' and '.join(lacks)}. Ask the user, then repeat with --install; --model photocraft needs no download", 3)
    if not other and not shutil.which("uv"):
        die("uv is not installed", 5)
    if a.compare:
        return compare_cutouts(a, files, home)
    with Stage() as st:
        ins = [staged_input(f, st, f"in{i}") for i, f in enumerate(files)]
        if other:
            staged = [st / f"out{i}.png" for i in range(len(files))]
            for src, s in zip(ins, staged):
                photocraft(st, src, [("layer.removeBackground", {})], s)
        else:
            staged = rembg(st, ins, a.model, home, "out")
        report = []
        for s, o in zip(staged, outs):
            found = subject(s, o.name)
            if not found:
                die(f"no subject was recognised in {o.name}")
            if o.suffix.lower() == ".webp":
                with Image.open(s) as im:
                    im.save(s.with_suffix(".webp"), lossless=True)
                s = s.with_suffix(".webp")
            measure(s)
            deliver(s, o)
            report.append(measure(o) | {"subject_pct": found[0], "soft_pct": found[1]})
    return done(model=a.model, outputs=report, **({} if other else offer_rembg()))


def cmd_upscale(a):
    p = source(a.file)
    out = target(a.output, [p], a.force, {".png", ".jpg", ".jpeg", ".webp"})
    with Image.open(p) as im:
        im = ImageOps.exif_transpose(im)
        w, h = im.size
        if w * h * a.scale ** 2 > 200e6:
            die(f"the result would be {w * a.scale}x{h * a.scale}; reduce the scale or crop first", 2)
        icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None
        alpha = im.getchannel("A") if "A" in im.getbands() else None
        with Stage() as st:
            im.convert("RGB").save(st / "in.png")
            info = detect("upscayl")
            cmd = sandbox("upscayl", st, info)
            models = f"{info['path']}/Contents/Resources/models" if info["kind"] == "macapp" else "/app/upscayl/resources/models"
            r = engine([*cmd, "-i", str(st / "in.png"), "-o", str(st / "out.png"), "-s", str(a.scale), "-n", a.model,
                        "-m", models], 600, "Upscayl")
            if not (st / "out.png").is_file():
                die("Upscayl produced no image: " + (r.stderr or r.stdout)[-400:])
            with Image.open(st / "out.png") as big:
                big.load()
            if big.size != (w * a.scale, h * a.scale):
                die(f"unexpected size {big.size}")
            if alpha:  # the model has no alpha channel: enlarge it apart so transparency is kept
                big.putalpha(alpha.resize(big.size, Image.LANCZOS))
                if out.suffix.lower() in (".jpg", ".jpeg"):
                    die("the image has transparency: use .png or .webp", 2)
            final = st / f"final{out.suffix.lower()}"
            big.save(final, quality=a.quality, icc_profile=icc)
            deliver(final, out)
    return done(source=str(p), outputs=[measure(out)], scale=a.scale, model=a.model)


def photocraft(st, src, cmds, out):
    args = [x for c, params in cmds for x in ("--cmd", c, "--params", json.dumps(params))]
    r = engine([*sandbox("photocraft", st), "run", src, *args, "--out", str(out)], 300, "PhotoCraft")
    if r.returncode or not out.is_file():
        die("PhotoCraft failed: " + (r.stderr or r.stdout)[-600:])


def surroundings(grey, x, y, w, h):
    """How much detail there is around a box: about 2-20 for sky, wall or blur; 35-60 for shop fronts or writing."""
    m = max(8, round(0.25 * max(w, h)))
    left, top = max(0, x - m), max(0, y - m)
    c = grey.crop((left, top, min(grey.width, x + w + m), min(grey.height, y + h + m)))
    k = min(1, 256 / max(c.size))
    c = c.resize((max(8, round(c.width * k)), max(8, round(c.height * k))), Image.LANCZOS)
    ring = Image.new("L", c.size, 255)
    draw = ImageDraw.Draw(ring)
    draw.rectangle(((x - left) * k - 3, (y - top) * k - 3, (x + w - left) * k + 3, (y + h - top) * k + 3), fill=0)
    draw.rectangle((0, 0, c.width - 1, c.height - 1), outline=0)
    return ImageStat.Stat(c.filter(ImageFilter.FIND_EDGES), ring).mean[0] if ring.getbbox() else 0.0


def cmd_erase(a):
    p = source(a.file)
    out = target(a.output, [p], a.force)
    with Image.open(p) as im:
        w, h = ImageOps.exif_transpose(im).size
        if im.getexif().get(274, 1) != 1:  # bake the rotation: the box refers to what the user sees
            baked = ImageOps.exif_transpose(im)
            baked.load()
        else:
            baked = None
        grey = ImageOps.exif_transpose(im).convert("L")
    cmds, risky = [], []
    for b in a.box:
        x, y, bw, bh = numbers(b, 4, "--box")
        if x < 0 or y < 0 or bw < 1 or bh < 1 or x + bw > w or y + bh > h:
            die(f"--box {b} is outside the {w}x{h} image", 2)
        share, detail = 100 * bw * bh / (w * h), surroundings(grey, x, y, bw, bh)
        if share > 25 or (share > 5 and detail > 25):
            risky.append(f"--box {b} covers {share:.0f} % of the image" + (" and has a lot of detail around it" if detail > 25 else ""))
        cmds += [("select.rect", {"x": x, "y": y, "width": bw, "height": bh}), ("edit.fill", {"contents": "contentAware"}), ("select.deselect", {})]
    if risky and not a.try_anyway:
        die("; ".join(risky) + ": the fill copies nearby pieces and will probably look wrong. Tell the user, and offer to crop "
            "it out or to try; repeat with --try-anyway if they want to see it", 3)
    with Stage() as st:
        if baked:
            baked.save(st / "in.png")
            src = str(st / "in.png")
        else:
            src = staged_input(p, st, "in")
        s = st / f"out{out.suffix.lower()}"
        photocraft(st, src, cmds, s)
        if measure(s)["size"] != [w, h]:
            die("the result has another size")
        deliver(s, out)
    return done(source=str(p), outputs=[measure(out)], boxes=a.box)


def cmd_psd(a):
    p = source(a.file, {".psd"})
    out = target(a.output, [p], a.force)
    try:
        ops = json.loads(Path(a.ops).read_text(encoding="utf-8")) if a.ops != "-" else json.load(sys.stdin)
        ops = [(o[0], o[1] if len(o) > 1 else {}) for o in ops]
    except (OSError, ValueError, IndexError, TypeError, KeyError) as e:
        die(f"--ops must be a JSON list of [command, params]: {e!r}", 2)
    bad = [c for c, _ in ops if c.split(".")[0] in ("file", "plugin", "prefs", "actions")]
    if bad:
        die(f"commands that open, save or load other files are not allowed here: {', '.join(bad)}", 2)

    def layers(st, f):
        r = engine([*sandbox("photocraft", st), "info", str(f)], 120, "PhotoCraft")
        found = []

        def walk(items):
            for x in items or []:
                found.append({k: x[k] for k in ("id", "name", "kind") if k in x} | ({"text": x["text"].get("text")} if x.get("text") else {}))
                walk(x.get("children") or x.get("layers"))
        try:
            walk(json.loads(r.stdout)["layers"])
        except (ValueError, KeyError):
            die("PhotoCraft could not read the PSD: " + r.stderr[-400:])
        return found

    with Stage() as st:
        src = st / "in.psd"
        shutil.copyfile(p, src)
        before = layers(st, src)
        if not ops:
            return done(source=str(p), layers=before)
        s = st / f"out{out.suffix.lower()}"
        photocraft(st, str(src), ops, s)
        after = layers(st, s) if s.suffix == ".psd" else None
        measure(s)
        deliver(s, out)
    if after is not None:
        lost = [k for k in {x.get("kind") for x in before} if sum(x.get("kind") == k for x in after) < sum(x.get("kind") == k for x in before)]
        if lost:
            warn(f"there are fewer layers of kind {', '.join(map(str, lost))} than in the original; check that this was asked for")
    return done(source=str(p), outputs=[measure(out)], layers_before=before, layers_after=after)


def camera_preview(raw):
    """The JPEG the camera stored inside the RAW, the reference of what the photographer saw."""
    if not shutil.which("exiftool"):
        return None
    for tag in ("-JpgFromRaw", "-PreviewImage"):
        r = subprocess.run(["exiftool", "-b", tag, str(raw)], capture_output=True)
        try:
            with Image.open(io.BytesIO(r.stdout)) as im:
                if min(im.size) >= 200:
                    im = im.convert("RGB")
                    im.thumbnail((400, 400))
                    return im
        except (OSError, SyntaxError):
            continue
    return None


def brightness(im):
    """Median linear luminance (robust to small lights and dark borders)."""
    h = im.convert("L").histogram()
    half, acc = sum(h) / 2, 0
    for v, n in enumerate(h):
        acc += n
        if acc >= half:
            return max((v / 255) ** 2.2, 1e-4)
    return 1.0


def cmd_develop(a):
    files = [source(f, RAW) for f in a.files]
    outs = many_outputs(files, a.output, f".{a.ext}", a.force)
    if any(o.suffix.lower() not in (".jpg", ".jpeg", ".png", ".tif", ".tiff") for o in outs):
        die("develop writes .jpg, .png or .tif", 2)
    fixed = []
    if a.shadows or a.highlights:
        fixed.append({"operation": "shadhi", "params": {"shadows": a.shadows, "highlights": a.highlights}})
    if a.denoise:
        fixed.append({"operation": "denoiseprofile"})
    report = []
    with Stage() as st:
        dt = DarktableMCP(st, 120 + 90 * len(files))
        try:
            for i, (f, o) in enumerate(zip(files, outs)):
                src = st / f"in{i}{f.suffix.lower()}"
                shutil.copyfile(f, src)
                got = json.loads(dt.call("import_images", paths=[str(src)])[0]["text"])["images"][0]
                if "imgid" not in got:
                    die(f"darktable cannot read {f.name}: {got.get('status')}")
                ref = {"imgid": got["imgid"]}

                def render(ev):
                    stack = [{"operation": "exposure", "params": {"exposure": 0.7 + ev}}, *fixed]
                    c = [x for x in dt.call("render", input=ref, width=400, height=400, stack=stack) if x["type"] == "image"]
                    if not c:
                        raise RuntimeError("darktable returned no preview")
                    with Image.open(io.BytesIO(base64.b64decode(c[0]["data"]))) as im:
                        return im.convert("RGB")

                ev, matched = a.exposure, None
                cam = camera_preview(f) if a.match_camera else None
                if a.match_camera and cam is None:
                    warn(f"{f.name}: no camera preview inside the RAW (or exiftool missing); exposure not matched")
                if cam:
                    goal = brightness(cam)
                    base_ev = 0.0
                    for _ in range(4):
                        diff = math.log2(goal / brightness(render(base_ev)))
                        if abs(diff) < 0.08:
                            break
                        base_ev = max(-3.0, min(3.0, base_ev + 0.8 * diff))
                    matched = round(base_ev, 2)
                    ev += base_ev
                render(ev)  # commits the edit to the history of the staged copy
                s = st / f"out{i}{o.suffix.lower()}"
                size = {"width": a.size, "height": a.size} if a.size else {}
                dt.call("export_images", input=ref, out_path=str(s), quality=a.quality, high_quality=True, **size)
                if not s.is_file():
                    die(f"darktable wrote no file for {f.name}")
                measure(s)
                deliver(s, o)
                src.unlink()
                report.append(measure(o) | {"exposure": round(ev, 2)} | ({"matched_ev": matched} if matched is not None else {}))
        except RuntimeError as e:
            die(f"darktable: {e}")
        finally:
            dt.close()
    return done(outputs=report)


def draw_sheet(files, cols, out):
    """Pictures in columns; None leaves an empty place."""
    cell = 1500 // cols
    rows = -(-len(files) // cols)
    sheet = Image.new("RGB", (cell * cols, (cell + 24) * rows), "white")
    draw = ImageDraw.Draw(sheet)
    for n, f in enumerate(files):
        if f is None:
            continue
        try:
            with Image.open(f) as im:
                small = ImageOps.exif_transpose(im)
                text = f"{f.name}  {small.width}x{small.height}"
                small = small.convert("RGBA")
        except (OSError, SyntaxError) as e:
            die(f"cannot read {f.name}: {e}")
        small.thumbnail((cell - 8, cell - 8))
        back = Image.new("RGBA", small.size, (255, 0, 255, 255))
        back.alpha_composite(small)
        x, y = n % cols * cell, n // cols * (cell + 24)
        draw.text((x + 4, y + 3), text, fill="black", font=ImageFont.load_default(15))
        sheet.paste(back.convert("RGB"), (x + 4, y + 24))
    sheet.save(out, quality=88)


def cmd_sheet(a):
    """Contact sheet. Transparent areas are shown in magenta, where halos and holes are visible."""
    files = [source(f) for f in a.files]
    if len(files) > 60:
        die("60 pictures at most per sheet", 2)
    out = target(a.output, files, a.force, {".jpg", ".jpeg", ".png"})
    out.parent.mkdir(parents=True, exist_ok=True)
    draw_sheet(files, min(len(files), 1 if len(files) == 1 else 2 if len(files) < 5 else 3 if len(files) < 10 else 5), out)
    return done(output=str(out), count=len(files))


def cmd_fonts(a):
    with Stage() as st:
        names = gimp(st, "fonts", 90)
    names = [n for n in names if a.filter.lower() in n.lower()]
    print("\n".join(names))
    return done(count=len(names))


def cmd_commands(a):
    with Stage() as st:
        r = engine([*sandbox("photocraft", st), "commands", *([a.id] if a.id else [])], 60, "PhotoCraft")
    print((r.stdout or r.stderr).strip())
    return r.returncode and 1


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("check").set_defaults(f=cmd_check)
    c = s.add_parser("info"); c.add_argument("files", nargs="+"); c.set_defaults(f=cmd_info)

    def common(c, multi=False):
        c.add_argument("-o", "--output", required=True, action="append" if multi else "store")
        c.add_argument("--force", action="store_true", help="replace an existing output (ask first)")
        c.add_argument("--quality", type=int, default=92, choices=range(1, 101), metavar="1-100")

    def tone(c):
        c.add_argument("--crop", metavar="X,Y,W,H")
        c.add_argument("--resize", metavar="WxH", help="after the crop")
        c.add_argument("--fit", choices=("inside", "cover"), default="inside", help="inside keeps everything; cover fills and trims")
        c.add_argument("--focus", default="0.5,0.5", metavar="FX,FY", help="part to keep with cover (0-1)")
        c.add_argument("--enlarge", action="store_true", help="let --resize enlarge (upscale does it better)")
        c.add_argument("--auto", action="store_true", help="automatic levels per channel")
        c.add_argument("--exposure", type=float, default=0.0, metavar="EV")
        c.add_argument("--black", type=float, default=0.0); c.add_argument("--white", type=float, default=1.0)
        c.add_argument("--gamma", type=float, default=1.0, help=">1 lightens the midtones")
        c.add_argument("--contrast", type=float, default=0.0, metavar="-1..1")
        c.add_argument("--saturation", type=float, default=1.0, help="0 is black and white")
        c.add_argument("--kelvin", type=float, default=0.0, help="6500 is neutral; lower is warmer")
        c.add_argument("--sharpen", type=float, default=0.0, metavar="0-2")
        c.add_argument("--strip-metadata", action="store_true", help="remove EXIF, GPS, XMP and IPTC")

    c = s.add_parser("edit"); c.add_argument("file"); common(c, True); tone(c); c.set_defaults(f=cmd_edit)
    c = s.add_parser("batch"); c.add_argument("files", nargs="+"); common(c); tone(c)
    c.add_argument("--ext", choices=("jpg", "png", "webp", "tif")); c.add_argument("--suffix", default="", help="added to each name"); c.set_defaults(f=cmd_batch)
    c = s.add_parser("compose"); c.add_argument("spec"); common(c, True); c.set_defaults(f=cmd_compose)
    c = s.add_parser("cutout"); c.add_argument("files", nargs="+"); common(c)
    c.add_argument("--model", choices=[*sorted(CUTOUT_MB), "photocraft"], default="isnet-general-use"); c.add_argument("--install", action="store_true")
    c.add_argument("--compare", action="store_true", help="rembg and PhotoCraft side by side; -o is a folder"); c.set_defaults(f=cmd_cutout)
    c = s.add_parser("upscale"); c.add_argument("file"); common(c); c.add_argument("--scale", type=int, choices=(2, 3, 4), default=2)
    c.add_argument("--model", default="upscayl-standard-4x", choices=("upscayl-standard-4x", "upscayl-lite-4x", "high-fidelity-4x", "digital-art-4x", "remacri-4x", "ultramix-balanced-4x", "ultrasharp-4x")); c.set_defaults(f=cmd_upscale)
    c = s.add_parser("erase"); c.add_argument("file"); common(c); c.add_argument("--box", required=True, action="append", metavar="X,Y,W,H")
    c.add_argument("--try-anyway", action="store_true", help="also when the area is large or complicated"); c.set_defaults(f=cmd_erase)
    c = s.add_parser("psd"); c.add_argument("file"); common(c); c.add_argument("--ops", required=True, help="JSON file or - ; [] only lists the layers"); c.set_defaults(f=cmd_psd)
    c = s.add_parser("develop"); c.add_argument("files", nargs="+"); common(c)
    c.add_argument("--exposure", type=float, default=0.0, metavar="EV"); c.add_argument("--match-camera", action="store_true", help="match the brightness of the camera's own JPEG")
    c.add_argument("--shadows", type=float, default=0.0, metavar="-100..100"); c.add_argument("--highlights", type=float, default=0.0, metavar="-100..100")
    c.add_argument("--denoise", action="store_true"); c.add_argument("--size", type=int, default=0, help="longest side in pixels"); c.add_argument("--ext", choices=("jpg", "png", "tif"), default="jpg"); c.set_defaults(f=cmd_develop)
    c = s.add_parser("sheet"); c.add_argument("files", nargs="+"); c.add_argument("-o", "--output", required=True)
    c.add_argument("--force", action="store_true"); c.set_defaults(f=cmd_sheet)
    c = s.add_parser("fonts"); c.add_argument("filter", nargs="?", default=""); c.set_defaults(f=cmd_fonts)
    c = s.add_parser("commands"); c.add_argument("id", nargs="?", default=""); c.set_defaults(f=cmd_commands)
    a = p.parse_args()
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
