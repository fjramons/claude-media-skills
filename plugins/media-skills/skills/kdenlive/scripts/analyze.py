#!/usr/bin/env python3
"""Technical inventory of clips before editing them in Kdenlive.

  python3 analyze.py FILE_OR_FOLDER [...] [--json inventory.json]

For each video, audio or image: duration, display resolution (rotation already applied),
fps, variable frame rate (VFR), codec, HDR, audio and recommendations (normalize, proxy).
At the end it suggests the project profile (most common resolution and fps) and the
orientation. Only uses ffprobe (the system one, or Kdenlive's); never modifies anything.
"""
import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
EXT_VIDEO = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm", ".mts", ".m2ts", ".mxf", ".3gp"}
EXT_AUDIO = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
EXT_IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".exr"}
FFPROBE = ["ffprobe"] if shutil.which("ffprobe") else [str(SCRIPT_DIR / "kmedia.sh"), "ffprobe"]


def probe(path):
    out = subprocess.run(FFPROBE + ["-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                         capture_output=True, text=True)
    if out.returncode:
        return None
    return json.loads(out.stdout)


def fps_of(txt):
    try:
        f = Fraction(txt)
        return float(f) if f else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def is_vfr(path, samples=600):
    """Look at the duration of the first video packets: if it varies, it is VFR."""
    out = subprocess.run(FFPROBE + ["-v", "error", "-select_streams", "v:0", "-read_intervals", f"%+#{samples}",
                                    "-show_entries", "packet=duration_time", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.split()
    dur = [round(float(x), 4) for x in out if x not in ("", "N/A")]
    if len(dur) < 10:
        return False
    c = Counter(dur)
    main_d, n = c.most_common(1)[0]
    return n / len(dur) < 0.95 and (max(dur) - min(dur)) > main_d * 0.2


def rotation(stream):
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            return int(sd["rotation"])
    try:
        return int(stream.get("tags", {}).get("rotate", 0))
    except ValueError:
        return 0


def analyze(path):
    ext = path.suffix.lower()
    info = probe(path)
    if not info:
        return {"file": str(path), "error": "ffprobe cannot read it"}
    v = next((s for s in info["streams"] if s["codec_type"] == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"].get("duration", 0) or 0)
    r = {"file": str(path), "type": "image" if ext in EXT_IMAGE else ("video" if v else "audio"),
         "duration": round(dur, 3), "recommendations": []}
    if a:
        r["audio"] = {"codec": a["codec_name"], "hz": int(a.get("sample_rate", 0)), "channels": a.get("channels")}
    if v and r["type"] == "video":
        rot = rotation(v)
        w, h = v["width"], v["height"]
        if abs(rot) % 180 == 90:
            w, h = h, w
        fps_r, fps_avg = fps_of(v.get("r_frame_rate", "0")), fps_of(v.get("avg_frame_rate", "0"))
        vfr = is_vfr(path)
        hdr = v.get("color_transfer") in ("smpte2084", "arib-std-b67")
        r.update({"codec": v["codec_name"], "width": w, "height": h, "rotation": rot,
                  "fps": round(fps_avg or fps_r, 3), "vfr": vfr, "hdr": hdr,
                  "pix_fmt": v.get("pix_fmt"), "orientation": "vertical" if h > w else "horizontal"})
        if vfr:
            r["recommendations"].append("normalize (VFR -> CFR): with VFR the audio drifts out of sync in Kdenlive")
        if hdr:
            r["recommendations"].append("HDR: convert to SDR while normalizing (tonemap) or colours will look washed out")
        if rot:
            r["recommendations"].append(f"{rot} degree rotation in metadata: normalizing applies it to the pixels")
        if w * h > 1920 * 1080 or v["codec_name"] in ("hevc", "av1"):
            r["recommendations"].append("enable proxies in Kdenlive for smooth editing")
        if not a:
            r["recommendations"].append("no audio")
    elif r["type"] == "image" and v:
        r.update({"width": v["width"], "height": v["height"]})
    return r


def suggested_profile(clips):
    """Dominant orientation (by duration) -> largest resolution of that orientation
    (capped at 4K) -> most used fps, rounded to a standard value."""
    vids = [c for c in clips if c.get("type") == "video" and "width" in c]
    if not vids:
        return None
    orient = Counter()
    for c in vids:
        orient[c["orientation"]] += c["duration"]
    o = orient.most_common(1)[0][0]
    of_o = [c for c in vids if c["orientation"] == o]
    w, h = max(((c["width"], c["height"]) for c in of_o), key=lambda x: x[0] * x[1])
    long_s = max(w, h)
    standard = [(3840, 2160), (2560, 1440), (1920, 1080), (1280, 720)]
    long_s, short_s = next(((L, S) for L, S in standard if long_s >= L * 0.9), (1280, 720))
    long_s, short_s = min(long_s, 3840), min(short_s, 2160)
    w, h = (long_s, short_s) if o == "horizontal" else (short_s, long_s)
    valid_fps = [24, 25, 30, 50, 60]
    weight = Counter()
    for c in vids:
        weight[min(valid_fps, key=lambda f: abs(f - c["fps"]))] += c["duration"]
    fps = weight.most_common(1)[0][0]
    if any(c["vfr"] for c in vids) and fps > 30:
        fps = 30   # phone VFR usually averages 30-45: 30 CFR is the safest choice
    return {"width": w, "height": h, "fps": fps, "dominant_orientation": o,
            "distinct_fps": sorted({round(c["fps"]) for c in vids}),
            "note": "normalize VFR clips and clips with a different fps to the project fps"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--json", type=Path, help="save the full inventory to this file")
    a = ap.parse_args()
    files = []
    for p in a.paths:
        p = p.expanduser().resolve()
        if p.is_dir():
            files += sorted(x for x in p.iterdir() if x.suffix.lower() in EXT_VIDEO | EXT_AUDIO | EXT_IMAGE)
        elif p.is_file():
            files.append(p)
        else:
            print(f"[analyze] WARNING: does not exist: {p}", file=sys.stderr)
    clips = [analyze(p) for p in files]
    res = {"clips": clips, "suggested_profile": suggested_profile(clips)}
    for c in clips:
        if "error" in c:
            print(f"x {Path(c['file']).name}: {c['error']}")
            continue
        desc = f"{c['type']:6} {c['duration']:7.1f}s"
        if c["type"] == "video":
            desc += (f"  {c['width']}x{c['height']} {c['fps']}fps {c['codec']}"
                     f"{' VFR' if c['vfr'] else ''}{' HDR' if c['hdr'] else ''}"
                     f"{' rot' + str(c['rotation']) if c['rotation'] else ''}{'' if 'audio' in c else ' (no audio)'}")
        print(f"- {Path(c['file']).name}: {desc}")
        for rec in c["recommendations"]:
            print(f"    -> {rec}")
    print("suggested profile:", json.dumps(res["suggested_profile"], ensure_ascii=False))
    if a.json:
        a.json.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print("RESULT_OK " + json.dumps({"inventory": str(a.json)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
