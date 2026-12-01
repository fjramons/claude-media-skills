#!/usr/bin/env python3
"""Generate or read Kdenlive projects (Kdenlive 26.08 / MLT 7.4x format).

  kdenlive_project.py generate montage.json output.kdenlive [--force]
  kdenlive_project.py read project.kdenlive        # JSON summary of the timeline
  kdenlive_project.py frames project.kdenlive      # last frame with content (used by export.sh)
  kdenlive_project.py font                         # real font family that Kdenlive sees

The montage JSON format is documented in references/montage-format.md. Summary:
{
  "profile": {"width": 1920, "height": 1080, "fps": 25},
  "clips":  [{"file": "media/a.mp4", "in": 3.0, "out": 9.5,
              "crossfade": 0, "volume_db": 0, "mute": false}, ...],
  "titles": [{"text": "Hello", "start": 0, "duration": 4, "position": "center",
              "size": 90, "color": "255,255,255,255", "fade": 0.5}],
  "music":  [{"file": "media/m.wav", "start": 0, "in": 0, "out": null,
              "volume_db": -14, "fade_in": 2, "fade_out": 3}],
  "subtitles": "subs.srt"
}
Times in seconds. A clip's "crossfade" = dissolve with the previous clip: the clip starts
`crossfade` seconds before the previous one ends, on the other video track, so the clips
need no spare frames. Files written with the older Spanish keys are still accepted.
"""
import hashlib
import json
import math
import platform
import random
import re
import shutil
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
KMEDIA = SCRIPT_DIR / "kmedia.sh"
FFPROBE = ["ffprobe"] if shutil.which("ffprobe") else [str(KMEDIA), "ffprobe"]

KDENLIVE_VERSION = "26.08.3"
MLT_VERSION = "7.43.0"
MLT_PROFILES = {  # (width, height, fps) -> standard MLT profile
    (1920, 1080, 24): "atsc_1080p_24", (1920, 1080, 25): "atsc_1080p_25",
    (1920, 1080, 30): "atsc_1080p_30", (1920, 1080, 50): "atsc_1080p_50",
    (1920, 1080, 60): "atsc_1080p_60", (3840, 2160, 24): "uhd_2160p_24",
    (3840, 2160, 25): "uhd_2160p_25", (3840, 2160, 30): "uhd_2160p_30",
    (3840, 2160, 50): "uhd_2160p_50", (3840, 2160, 60): "uhd_2160p_60",
    (1280, 720, 25): "atsc_720p_25", (1280, 720, 30): "atsc_720p_30",
    (1280, 720, 50): "atsc_720p_50", (1280, 720, 60): "atsc_720p_60",
    (1080, 1920, 30): "vertical_hd_30", (1080, 1920, 60): "vertical_hd_60",
}

# Names shown inside Kdenlive. Content is in the user's language: override them with
# "labels" in the montage JSON (e.g. {"music": "Música", "titles": "Títulos"}).
DEFAULT_LABELS = {"sequences_folder": "Sequences", "sequence": "Sequence 1", "subtitles": "Subtitles",
                  "music": "Music", "voice": "Voice", "titles": "Titles", "guide_category": "Category"}

# ------------------------------------------------------------ legacy (Spanish) keys
LEGACY_KEYS = {
    "perfil": "profile", "ancho": "width", "alto": "height", "titulos": "titles", "musica": "music",
    "subtitulos": "subtitles", "locuciones": "voiceovers", "atenuacion_musica_db": "music_ducking_db",
    "archivo": "file", "entrada": "in", "salida": "out", "volumen_db": "volume_db", "silenciar": "mute",
    "encuadre": "framing", "encuadre_x": "framing_x", "encuadre_y": "framing_y", "texto": "text",
    "inicio": "start", "duracion": "duration", "posicion": "position", "tamano": "size",
    "fundido_entrada": "fade_in", "fundido_salida": "fade_out", "hasta_final": "to_end",
}
LEGACY_VALUES = {"rellenar": "fill", "ajustar": "fit", "arriba": "top", "centro": "center", "abajo": "bottom"}


def english_keys(m):
    """Accept montage files written with the original Spanish keys."""
    def conv(obj, ctx=None):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k == "fundido":   # clip -> crossfade, title -> fade
                    k = "crossfade" if ctx == "clips" else "fade"
                else:
                    k = LEGACY_KEYS.get(k, k)
                out[k] = conv(v, k)
            return out
        if isinstance(obj, list):
            return [conv(x, ctx) for x in obj]
        if isinstance(obj, str) and ctx in ("framing", "position"):
            return LEGACY_VALUES.get(obj, obj)
        return obj
    return conv(m)


# ============================================================ helpers
def prop(el, name, value):
    p = ET.SubElement(el, "property", name=name)
    p.text = str(value)
    return p


def props(el):
    return {p.get("name"): (p.text or "") for p in el.findall("property")}


def probe(path):
    """Duration and whether it has video/audio, with ffprobe."""
    out = subprocess.run(FFPROBE + ["-v", "error", "-show_entries",
                                    "format=duration:stream=index,codec_type,width,height:stream_disposition=attached_pic:stream_side_data=rotation",
                                    "-of", "json", str(path)], capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(f"[kdenlive] ERROR: ffprobe cannot read {path}")
    d = json.loads(out.stdout)
    st = d.get("streams", [])
    vs = [s for s in st if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")]
    audio = any(s["codec_type"] == "audio" for s in st)
    w, h = (vs[0].get("width", 0), vs[0].get("height", 0)) if vs else (0, 0)
    rot = 0
    for sd in (vs[0].get("side_data_list") or []) if vs else []:
        rot = int(sd.get("rotation", 0) or 0) or rot
    if abs(rot) % 180 == 90:
        w, h = h, w
    aud = [s for s in st if s["codec_type"] == "audio"]
    return {"duration": float(d["format"].get("duration", 0) or 0), "video": bool(vs), "audio": audio,
            "width": w, "height": h, "vidx": vs[0]["index"] if vs else -1, "aidx": aud[0]["index"] if aud else -1}


_FONT = None


def real_font(preferred=("Noto Sans", "Ubuntu", "DejaVu Sans", "Liberation Sans", "Helvetica", "Arial")):
    """Exact name of an installed font family that Kdenlive sees (fc-list of the same backend
    as kmedia.sh: Flatpak or native). A generic name such as "Sans" makes Kdenlive warn about a
    font substitution when opening the project. macOS without fontconfig: Helvetica."""
    global _FONT
    if _FONT:
        return _FONT
    families = set()
    try:
        out = subprocess.run([str(KMEDIA), "fc-list", ":", "family"], capture_output=True, text=True,
                             timeout=60).stdout
        families = {f.strip() for line in out.splitlines() for f in line.split(",")}
    except (OSError, subprocess.TimeoutExpired):
        pass
    default = "Helvetica" if platform.system() == "Darwin" else "DejaVu Sans"
    _FONT = next((f for f in preferred if f in families), default)
    return _FONT


def file_hash(path):
    """kdenlive:file_hash: MD5 of the first and last MB (or of the whole file if it is
    2 MB or less). If missing, Kdenlive computes it on open and marks the project modified."""
    h = hashlib.md5()
    size = path.stat().st_size
    with open(path, "rb") as f:
        if size > 2_000_000:
            h.update(f.read(1_000_000))
            f.seek(-1_000_000, 2)
            h.update(f.read())
        else:
            h.update(f.read())
    return h.hexdigest(), size


def new_uuid():
    return "{" + str(uuid.uuid4()) + "}"


def title_xml(text, width, height, frames, position="center", size=None, color="255,255,255,255",
              font=None, outline=3):
    font = font or real_font()
    size = size or round(min(width, height) / 12)
    lines = text.split("\n")
    box_w = max(len(ln) for ln in lines) * size * 0.55
    if box_w > width * 0.9:                      # always fit horizontally
        size = int(size * width * 0.9 / box_w)
        box_w = max(len(ln) for ln in lines) * size * 0.55
    box_h = len(lines) * size * 1.25
    x = (width - box_w) / 2
    y = {"top": height * 0.08, "bottom": height * 0.80 - box_h}.get(position, (height - box_h) / 2)
    esc = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return (
        f'<kdenlivetitle LC_NUMERIC="C" duration="{frames}" height="{height}" out="{frames - 1}" width="{width}">\n'
        f'  <item type="QGraphicsTextItem" z-index="0">\n'
        f'   <position x="{x:.0f}" y="{y:.0f}">\n    <transform>1,0,0,0,1,0,0,0,1</transform>\n   </position>\n'
        f'   <content alignment="4" box-height="{box_h:.0f}" box-width="{box_w:.0f}" font="{font}" '
        f'font-color="{color}" font-italic="0" font-outline="{outline}" font-outline-color="0,0,0,255" '
        f'font-pixel-size="{size}" font-underline="0" font-weight="600" letter-spacing="0" '
        f'shadow="0;#64000000;3;3;3" tab-width="80" typewriter="0;2;1;0;0">{esc}</content>\n'
        f'  </item>\n <startviewport rect="0,0,{width},{height}"/>\n <endviewport rect="0,0,{width},{height}"/>\n'
        f' <background color="0,0,0,0"/>\n</kdenlivetitle>\n')


def srt_to_ass(srt, ass, width, height):
    """Convert SRT to ASS with the header and style that Kdenlive uses."""
    vertical = height > width
    fs = round((width if vertical else height) / 18)
    mv = round(height * (0.12 if vertical else 0.04))
    head = (
        "[Script Info]\n; Script generated by Kdenlive " + KDENLIVE_VERSION + "\n"
        f"LayoutResX: {width}\nLayoutResY: {height}\nPlayResX: {width}\nPlayResY: {height}\n"
        "ScaledBorderAndShadow: yes\nScriptType: v4.00+\nWrapStyle: 0\nYCbCr Matrix: None\n\n"
        "[Kdenlive Extradata]\nMaxLayer: 0\nDefaultStyles: Default\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{real_font()},{fs}.00,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100.00,100.00,0.00,"
        f"0.00,1,3.00,0.00,2,40,40,{mv},1\n\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

    def t(s):  # 00:00:01,500 -> 0:00:01.50
        h, m, rest = s.strip().split(":")
        sec, ms = rest.replace(".", ",").split(",")
        return f"{int(h)}:{m}:{sec}.{int(ms) // 10:02d}"

    events = []
    for block in re.split(r"\n\s*\n", Path(srt).read_text(encoding="utf-8-sig").strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if idx is None:
            continue
        start, end = [x.strip() for x in lines[idx].split("-->")]
        text = r"\N".join(lines[idx + 1:])
        events.append(f"Dialogue: 0,{t(start)},{t(end.split()[0])},Default,,0,0,0,,{text}")
    Path(ass).write_text(head + "\n".join(events) + "\n", encoding="utf-8")
    return len(events)


# ============================================================ generator
class Generator:
    def __init__(self, montage, output):
        self.m = english_keys(montage)
        self.output = Path(output).resolve()
        self.root = self.output.parent
        p = self.m.get("profile", {})
        self.W, self.H, self.fps = int(p.get("width", 1920)), int(p.get("height", 1080)), int(p.get("fps", 25))
        self.labels = dict(DEFAULT_LABELS, **(self.m.get("labels") or {}))
        self.mlt = ET.Element("mlt", {"LC_NUMERIC": "C", "producer": "main_bin", "root": str(self.root),
                                      "version": MLT_VERSION})
        self.n = {"chain": 0, "producer": 0, "playlist": 0, "tractor": 0, "filter": 0, "transition": 0}
        self.bin = {}       # path -> {"id", "info", "clip_type"}
        self.next_id = 4    # 2 = Sequences folder, 3 = sequence
        self.titles_bin = []
        self.groups = []
        self._track_cache = {}

    # --- time
    def f(self, sec):
        return int(round(float(sec) * self.fps))

    def tc(self, frames):
        s = frames / self.fps
        return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:06.3f}"

    def id(self, kind):
        i = self.n[kind]
        self.n[kind] += 1
        return f"{kind}{i}"

    def resource(self, path):
        path = Path(path)
        path = (self.root / path).resolve() if not path.is_absolute() else path
        if not path.exists():
            raise SystemExit(f"[kdenlive] ERROR: does not exist: {path}")
        try:
            return path, str(path.relative_to(self.root))
        except ValueError:
            return path, str(path)

    def bin_clip(self, file):
        path, rel = self.resource(file)
        if rel not in self.bin:
            info = probe(path)
            ctype = 0 if (info["video"] and info["audio"]) else (1 if info["audio"] else 2)
            hsh, size = file_hash(path)
            self.bin[rel] = {"id": self.next_id, "info": info, "clip_type": ctype, "rel": rel,
                             "hash": hsh, "size": size, "uuid": new_uuid()}
            self.next_id += 1
        return self.bin[rel]

    def chain(self, parent, b, for_audio, bin_=False):
        c = ET.SubElement(parent, "chain", id=self.id("chain"), out=self.tc(self.f(b["info"]["duration"]) - 1))
        prop(c, "length", self.f(b["info"]["duration"]))
        prop(c, "eof", "pause")
        prop(c, "resource", b["rel"])
        prop(c, "mlt_service", "avformat-novalidate")
        prop(c, "seekable", 1)
        prop(c, "kdenlive:id", b["id"])
        prop(c, "kdenlive:clip_type", b["clip_type"])
        prop(c, "kdenlive:folderid", -1)
        prop(c, "kdenlive:control_uuid", b["uuid"])
        # stream indexes as Kdenlive writes them (if missing, it fills them in and marks the project modified)
        inf = b["info"]
        if inf["video"]:
            prop(c, "format", 3)
            prop(c, "video_index", inf["vidx"])
            prop(c, "vstream", 0)
        prop(c, "audio_index", inf["aidx"] if inf["audio"] else 0)
        if inf["audio"]:
            prop(c, "astream", 0)
        if bin_:
            prop(c, "kdenlive:file_hash", b["hash"])
            prop(c, "kdenlive:file_size", b["size"])
        if not b["info"]["video"]:
            prop(c, "video_index", -1)
        if not bin_:
            prop(c, "set.test_audio", 0 if for_audio else 1)
            prop(c, "set.test_image", 1 if for_audio else 0)
        return c

    def track_chain(self, b, for_audio, pending):
        """Kdenlive uses one chain per file and track; with several it merges them on open
        and marks the project modified."""
        cache = self._track_cache
        if b["rel"] not in cache:
            cache[b["rel"]] = self.chain(ET.Element("x"), b, for_audio)
            pending.append(cache[b["rel"]])
        return cache[b["rel"]]

    def fade_filter(self, entry, kind, start_f, end_f):
        fl = ET.SubElement(entry, "filter", id=self.id("filter"), **{"in": self.tc(start_f), "out": self.tc(end_f)})
        for k, v in (("window", 75), ("max_gain", "20dB"), ("channel_mask", -1), ("mlt_service", "volume"),
                     ("kdenlive_id", kind), ("gain", 0 if kind == "fadein" else 1),
                     ("end", 1 if kind == "fadein" else 0), ("kdenlive:collapsed", 0)):
            prop(fl, k, v)

    def ducking_keys(self, base, duck, spans, music_start, m_in, m_out):
        """Volume keyframes (dB) that lower the music while the voice speaks.
        Positions are in music-file time (as Kdenlive writes them)."""
        ramp = self.f(0.3)
        keys = {m_in: base}
        spans = sorted(spans)
        merged = []
        for a, b in spans:                        # merge spans that are almost contiguous (short pauses)
            if merged and a - merged[-1][1] < 2 * ramp + self.f(0.5):
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        for a, b in merged:
            a_s, b_s = m_in + (a - music_start), m_in + (b - music_start)   # to file time
            for pos, val in ((a_s - ramp, base), (a_s, base + duck), (b_s, base + duck), (b_s + ramp, base)):
                if m_in <= pos < m_out:
                    keys[pos] = val
        return sorted(keys.items())

    def volume_kf_filter(self, entry, keys):
        fl = ET.SubElement(entry, "filter", id=self.id("filter"))
        level = ";".join(f"{self.tc(p)}={v:.2f}" for p, v in keys)
        for k, v in (("window", 75), ("max_gain", "20dB"), ("channel_mask", -1), ("mlt_service", "volume"),
                     ("kdenlive_id", "volume"), ("level", level)):
            prop(fl, k, v)

    def volume_filter(self, entry, db, in_f=0):
        # Kdenlive stores the level as a keyframe at the clip's in point
        fl = ET.SubElement(entry, "filter", id=self.id("filter"))
        for k, v in (("window", 75), ("max_gain", "20dB"), ("channel_mask", -1), ("mlt_service", "volume"),
                     ("kdenlive_id", "volume"), ("level", f"{self.tc(in_f)}={float(db):.2f}")):
            prop(fl, k, v)

    def fill_filter(self, entry, info, dx=0.0, dy=0.0):
        """Scale the clip to fill the frame (cropping the rest) with the Transform effect
        (qtblend). dx/dy in [-1, 1] move the crop (-1 = show the left/top edge, 1 = right/bottom)."""
        sw, sh = info.get("width") or self.W, info.get("height") or self.H
        sc = max(self.W / sw, self.H / sh)
        w, h = round(sw * sc), round(sh * sc)
        x = round((self.W - w) / 2 * (1 + dx))
        y = round((self.H - h) / 2 * (1 + dy))
        fl = ET.SubElement(entry, "filter", id=self.id("filter"))
        for k, v in (("mlt_service", "qtblend"), ("kdenlive_id", "qtblend"), ("rect", f"{x} {y} {w} {h} 1"),
                     ("compositing", 0), ("distort", 0), ("rotate_center", 1), ("rotation", 0),
                     ("kdenlive:collapsed", 0)):
            prop(fl, k, v)

    def internal_audio_filters(self, tractor):
        for k in ("volume", "panner", "audiolevel"):
            fl = ET.SubElement(tractor, "filter", id=self.id("filter"))
            if k == "volume":
                for a, v in (("window", 75), ("max_gain", "20dB"), ("channel_mask", -1)):
                    prop(fl, a, v)
            elif k == "panner":
                prop(fl, "channel", -1)
                prop(fl, "start", 0.5)
            else:
                prop(fl, "iec_scale", 0)
                prop(fl, "prefix", "meta.media.audio_level.")
                prop(fl, "dbpeak", 1)
            prop(fl, "mlt_service", k)
            prop(fl, "internal_added", 237)
            prop(fl, "disable", 1)

    def track(self, items, audio, name=None):
        """items: list of (start_f, make_entry(playlist, pending) -> dur_f). Returns (tractor id, end)."""
        self._track_cache = {}
        pl = ET.Element("playlist", id=self.id("playlist"))
        if audio:
            prop(pl, "kdenlive:audio_track", 1)
        pos = 0
        pending = []
        for start, make in sorted(items, key=lambda x: x[0]):
            if start < pos:
                raise SystemExit(f"[kdenlive] ERROR: overlap on track {name or ''} at frame {start}")
            if start > pos:
                ET.SubElement(pl, "blank", length=self.tc(start - pos))
            dur = make(pl, pending)
            pos = start + dur
        for el in pending:             # producers created by the entries go before the playlist
            self.mlt.append(el)
        self.mlt.append(pl)
        pl2 = ET.SubElement(self.mlt, "playlist", id=self.id("playlist"))
        if audio:
            prop(pl2, "kdenlive:audio_track", 1)
        tr = ET.SubElement(self.mlt, "tractor", id=self.id("tractor"), **{"in": "00:00:00.000", "out": self.tc(max(pos - 1, 0))})
        if audio:
            prop(tr, "kdenlive:audio_track", 1)
        prop(tr, "kdenlive:trackheight", 67)
        prop(tr, "kdenlive:timeline_active", 1)
        prop(tr, "kdenlive:collapsed", 0)
        prop(tr, "kdenlive:thumbs_format", "")
        prop(tr, "kdenlive:audio_rec", "")
        if name:
            prop(tr, "kdenlive:track_name", name)
        ET.SubElement(tr, "track", hide="video" if audio else "audio", producer=pl.get("id"))
        ET.SubElement(tr, "track", hide="video" if audio else "audio", producer=pl2.get("id"))
        if audio:
            self.internal_audio_filters(tr)
        return tr.get("id"), pos

    # --- montage
    def generate(self):
        W, H, fps = self.W, self.H, self.fps
        L = self.labels
        ET.SubElement(self.mlt, "profile", {
            "colorspace": "709", "description": f"{W}x{H} {fps:.2f}fps", "display_aspect_den": str(H // math.gcd(W, H)),
            "display_aspect_num": str(W // math.gcd(W, H)), "frame_rate_den": "1", "frame_rate_num": str(fps),
            "height": str(H), "progressive": "1", "sample_aspect_den": "1", "sample_aspect_num": "1", "width": str(W)})
        black = ET.SubElement(self.mlt, "producer", id=self.id("producer"), **{"in": "00:00:00.000", "out": "00:05:00.000"})
        for k, v in (("length", 2147483647), ("eof", "continue"), ("resource", "black"), ("aspect_ratio", 1),
                     ("mlt_service", "color"), ("kdenlive:playlistid", "black_track"), ("mlt_image_format", "rgba"),
                     ("set.test_audio", 0)):
            prop(black, k, v)

        # 1) place clips on V1/V2 with crossfades
        placed, xfades = [], []   # (track 0/1, start_f, b, in_f, out_f, clip)
        pos, cur_track = 0, 0
        for i, c in enumerate(self.m.get("clips", [])):
            b = self.bin_clip(c["file"])
            c_in = self.f(c.get("in", 0))
            c_out = self.f(c["out"]) if c.get("out") is not None else self.f(b["info"]["duration"])
            c_out = min(c_out, self.f(b["info"]["duration"]))
            if c_out - c_in < 2:
                raise SystemExit(f"[kdenlive] ERROR: clip {i} too short: {c}")
            xf = self.f(c.get("crossfade", 0)) if i else 0
            if xf:
                prev = placed[-1]
                xf = min(xf, (prev[4] - prev[3]) // 2, (c_out - c_in) // 2)
                cur_track = 1 - cur_track
                start = pos - xf
                xfades.append((start, pos, cur_track))
            else:
                start = pos
            placed.append((cur_track, start, b, c_in, c_out, c))
            pos = start + (c_out - c_in)
        total = pos

        # 2) clip audio tracks (A1 <-> V1, A2 <-> V2) and video tracks
        def clip_items(track_n, for_audio):
            items = []
            for k, (p, start, b, c_in, c_out, c) in enumerate(placed):
                if p != track_n:
                    continue
                if for_audio and (not b["info"]["audio"] or c.get("mute")):
                    continue
                if not for_audio and not b["info"]["video"]:
                    continue

                def make(pl, pend, b=b, c_in=c_in, c_out=c_out, c=c, start=start, k=k):
                    ch = self.track_chain(b, for_audio, pend)
                    e = ET.SubElement(pl, "entry", producer=ch.get("id"),
                                      **{"in": self.tc(c_in), "out": self.tc(c_out - 1)})
                    prop(e, "kdenlive:id", b["id"])
                    if not for_audio and c.get("framing") == "fill":
                        self.fill_filter(e, b["info"], float(c.get("framing_x", 0)), float(c.get("framing_y", 0)))
                    if for_audio:
                        if c.get("volume_db"):
                            self.volume_filter(e, c["volume_db"], c_in)
                        # audio fades on crossfades (positions in source-clip time)
                        for fi, ff, _ in xfades:
                            if fi == start:          # this clip comes in with a crossfade
                                self.fade_filter(e, "fadein", c_in, c_in + (ff - fi) - 1)
                            if ff == start + (c_out - c_in) and fi < ff:  # this clip goes out with one
                                self.fade_filter(e, "fadeout", c_out - (ff - fi), c_out - 1)
                    return c_out - c_in
                items.append((start, make))
            return items

        # 3a) voice-overs (e.g. generated with the voiceover skill)
        voice_items, voice_spans = [], []
        for vo in self.m.get("voiceovers", []):
            b = self.bin_clip(vo["file"])
            start = self.f(vo.get("start", 0))
            dur = self.f(b["info"]["duration"])
            voice_spans.append((start, start + dur))

            def make(pl, pend, b=b, dur=dur, vo=vo):
                ch = self.track_chain(b, True, pend)
                e = ET.SubElement(pl, "entry", producer=ch.get("id"), **{"in": "00:00:00.000", "out": self.tc(dur - 1)})
                prop(e, "kdenlive:id", b["id"])
                if vo.get("volume_db"):
                    self.volume_filter(e, vo["volume_db"], 0)
                return dur
            voice_items.append((start, make))
        ducking = float(self.m.get("music_ducking_db", -12))

        # 3b) music
        music_items = []
        for mu in self.m.get("music", []):
            b = self.bin_clip(mu["file"])
            m_in = self.f(mu.get("in", 0))
            max_f = self.f(b["info"]["duration"])
            m_out = self.f(mu["out"]) if mu.get("out") is not None else max_f
            start = self.f(mu.get("start", 0))
            if mu.get("to_end", True) and mu.get("out") is None:
                m_out = min(max_f, m_in + max(total - start, 1))
            m_out = min(m_out, max_f)

            def make(pl, pend, b=b, m_in=m_in, m_out=m_out, mu=mu, start=start):
                ch = self.track_chain(b, True, pend)
                e = ET.SubElement(pl, "entry", producer=ch.get("id"), **{"in": self.tc(m_in), "out": self.tc(m_out - 1)})
                prop(e, "kdenlive:id", b["id"])
                base = float(mu.get("volume_db") or 0)
                if voice_spans and ducking:
                    self.volume_kf_filter(e, self.ducking_keys(base, ducking, voice_spans, start, m_in, m_out))
                elif mu.get("volume_db") is not None:
                    self.volume_filter(e, mu["volume_db"], m_in)
                if mu.get("fade_in"):
                    self.fade_filter(e, "fadein", m_in, m_in + self.f(mu["fade_in"]) - 1)
                if mu.get("fade_out"):
                    self.fade_filter(e, "fadeout", m_out - self.f(mu["fade_out"]), m_out - 1)
                return m_out - m_in
            music_items.append((start, make))

        # 4) titles
        title_items = []
        for t in self.m.get("titles", []):
            start, dur = self.f(t.get("start", 0)), self.f(t.get("duration", 4))
            bid = self.next_id
            self.next_id += 1
            xmld = title_xml(t["text"], W, H, dur, t.get("position", "center"), t.get("size"),
                             t.get("color", "255,255,255,255"))
            t = dict(t, _uuid=new_uuid())
            self.titles_bin.append((bid, t, dur, xmld))

            def make(pl, pend, bid=bid, dur=dur, xmld=xmld, t=t):
                pr = ET.Element("producer", id=self.id("producer"), **{"in": "00:00:00.000", "out": self.tc(dur - 1)})
                self.title_props(pr, bid, dur, xmld, t)
                pend.append(pr)
                e = ET.SubElement(pl, "entry", producer=pr.get("id"), **{"in": "00:00:00.000", "out": self.tc(dur - 1)})
                prop(e, "kdenlive:id", bid)
                if t.get("fade"):
                    self.video_fade(e, self.f(t["fade"]), dur)
                return dur
            title_items.append((start, make))

        # MLT order: audio bottom to top (music, voice, A2, A1), then video (V1, V2, titles)
        tracks = []   # (tractor_id, is_audio, name)
        if music_items:
            tid, _ = self.track(music_items, True, L["music"])
            tracks.append((tid, True, L["music"]))
        if voice_items:
            tid, _ = self.track(voice_items, True, L["voice"])
            tracks.append((tid, True, L["voice"]))
        has_v2 = any(p == 1 for p, *_ in placed)
        track_idx = {}
        if has_v2:
            tid, _ = self.track(clip_items(1, True), True, "A2")
            tracks.append((tid, True, "A2"))
            track_idx["A2"] = len(tracks)
        tid, _ = self.track(clip_items(0, True), True, "A1")
        tracks.append((tid, True, "A1"))
        track_idx["A1"] = len(tracks)
        tid, _ = self.track(clip_items(0, False), False, "V1")
        tracks.append((tid, False, "V1"))
        track_idx["V1"] = len(tracks)
        if has_v2:
            tid, _ = self.track(clip_items(1, False), False, "V2")
            tracks.append((tid, False, "V2"))
            track_idx["V2"] = len(tracks)
        if title_items:
            tid, _ = self.track(title_items, False, L["titles"])
            tracks.append((tid, False, L["titles"]))

        # AV groups (so Kdenlive moves the audio and video of each clip together)
        for p, start, b, c_in, c_out, c in placed:
            if b["info"]["video"] and b["info"]["audio"] and not c.get("mute"):
                va = track_idx["V2" if p else "V1"] - 1
                aa = track_idx["A2" if p else "A1"] - 1
                self.groups.append({"children": [
                    {"data": f"{va}:{start}:-1", "leaf": "clip", "type": "Leaf"},
                    {"data": f"{aa}:{start}:-1", "leaf": "clip", "type": "Leaf"}], "type": "AVSplit"})

        # 5) subtitles
        ass = None
        if self.m.get("subtitles"):
            srt, _ = self.resource(self.m["subtitles"])
            ass = Path(str(self.output) + ".ass")
            n = srt_to_ass(srt, ass, W, H)
            print(f"[kdenlive] {n} subtitles -> {ass.name}", file=sys.stderr)

        # 6) sequence
        length = max([total] + [self.f(m.get("start", 0)) for m in self.m.get("music", [])] +
                     [self.f(t.get("start", 0)) + self.f(t.get("duration", 4)) for t in self.m.get("titles", [])] +
                     [b for _, b in voice_spans])
        su = new_uuid()
        seq = ET.SubElement(self.mlt, "tractor", id=su, **{"in": "00:00:00.000", "out": self.tc(length)})
        black.set("out", self.tc(300 * fps + length))  # Kdenlive: 5 min + duration
        for k, v in (("kdenlive:uuid", su), ("kdenlive:clipname", L["sequence"]),
                     ("kdenlive:sequenceproperties.hasAudio", 1), ("kdenlive:sequenceproperties.hasVideo", 1),
                     ("kdenlive:sequenceproperties.activeTrack", -2),
                     ("kdenlive:sequenceproperties.tracksCount", len(tracks)),
                     ("kdenlive:sequenceproperties.documentuuid", su), ("kdenlive:control_uuid", su),
                     ("kdenlive:duration", self.tc(length)), ("kdenlive:maxduration", length),
                     ("kdenlive:producer_type", 17), ("kdenlive:id", 3), ("kdenlive:clip_type", 0),
                     ("kdenlive:file_size", 0), ("kdenlive:folderid", 2),
                     ("kdenlive:sequenceproperties.audioTarget", track_idx["A1"] - 1),
                     ("kdenlive:sequenceproperties.videoTarget", track_idx["V1"] - 1),
                     ("kdenlive:sequenceproperties.disablepreview", 0),
                     ("kdenlive:sequenceproperties.position", 0), ("kdenlive:sequenceproperties.scrollPos", 0),
                     ("kdenlive:sequenceproperties.tracks", len(tracks)),
                     ("kdenlive:sequenceproperties.verticalzoom", 1), ("kdenlive:sequenceproperties.zonein", 0),
                     ("kdenlive:sequenceproperties.zoneout", min(length, 75)),
                     ("kdenlive:sequenceproperties.zoom", 8),
                     ("kdenlive:sequenceproperties.groups", json.dumps(self.groups, indent=4)),
                     ("kdenlive:sequenceproperties.guides", "[\n]\n"),
                     ("kdenlive:sequenceproperties.globalSubtitleStyles", "[\n]\n"),
                     ("kdenlive:sequenceproperties.hidesubtitle", 0)):
            prop(seq, k, v)
        if ass:
            prop(seq, "kdenlive:sequenceproperties.subtitlesList",
                 json.dumps([{"file": str(ass), "id": 0, "name": L["subtitles"]}], indent=4, ensure_ascii=False) + "\n")
        ET.SubElement(seq, "track", producer=black.get("id"))
        for tid, _, _ in tracks:
            ET.SubElement(seq, "track", producer=tid)
        # video crossfades (dissolve between V1 and V2)
        if has_v2:
            v1, v2 = track_idx["V1"], track_idx["V2"]
            for fi, ff, incoming in xfades:
                tr = ET.SubElement(seq, "transition", id=self.id("transition"),
                                   **{"in": self.tc(fi), "out": self.tc(ff - 1)})
                for k, v in (("a_track", v1), ("b_track", v2), ("factory", "loader"), ("resource", ""),
                             ("mlt_service", "luma"), ("kdenlive_id", "dissolve"), ("softness", 0),
                             ("reverse", 0 if incoming == 1 else 1), ("alpha_over", 0),
                             ("fix_background_alpha", 1)):
                    prop(tr, k, v)
        # internal audio mix and video compositing of each track
        for i, (tid, is_audio, _) in enumerate(tracks, start=1):
            tr = ET.SubElement(seq, "transition", id=self.id("transition"))
            if is_audio:
                for k, v in (("a_track", 0), ("b_track", i), ("duck_threshold", 0), ("duck_attenuation", -12),
                             ("duck_level", 0), ("duck_fade_in", 1500), ("duck_fade_out", 250), ("prefix", ""),
                             ("mlt_service", "mix"), ("kdenlive_id", "mix"), ("internal_added", 237),
                             ("always_active", 1), ("accepts_blanks", 1), ("sum", 1)):
                    prop(tr, k, v)
            else:
                for k, v in (("a_track", 0), ("b_track", i), ("compositing", 0), ("distort", 0),
                             ("rotate_center", 0), ("mlt_service", "qtblend"), ("kdenlive_id", "qtblend"),
                             ("internal_added", 237), ("always_active", 1)):
                    prop(tr, k, v)
        for k in ("volume", "panner"):
            fl = ET.SubElement(seq, "filter", id=self.id("filter"))
            if k == "volume":
                for a, v in (("window", 75), ("max_gain", "20dB"), ("channel_mask", -1)):
                    prop(fl, a, v)
            else:
                prop(fl, "channel", -1)
                prop(fl, "start", 0.5)
            prop(fl, "mlt_service", k)
            prop(fl, "internal_added", 237)
            prop(fl, "disable", 1)
        if ass:
            fl = ET.SubElement(seq, "filter", id=self.id("filter"))
            for k, v in (("mlt_service", "avfilter.subtitles"), ("av.alpha", 1), ("internal_added", 237),
                         ("av.filename", ass.name)):
                prop(fl, k, v)

        # 7) project bin
        bin_chains = []
        for b in self.bin.values():
            bin_chains.append(self.chain(self.mlt, b, False, bin_=True))
        bin_titles = []
        for bid, t, dur, xmld in self.titles_bin:
            pr = ET.SubElement(self.mlt, "producer", id=self.id("producer"), **{"in": "00:00:00.000", "out": self.tc(dur - 1)})
            self.title_props(pr, bid, dur, xmld, t)
            bin_titles.append((pr, dur))
        doc_id = str(random.randint(10**12, 10**13 - 1))
        # Kdenlive keeps thumbnails, proxies and previews in <project>/<documentid>/ and, if it
        # does not exist on open, asks for the "storage folder".
        (self.root / doc_id).mkdir(parents=True, exist_ok=True)
        guide_cats = json.dumps([{"color": c, "comment": f"{L['guide_category']} {i + 1}", "index": i} for i, c in enumerate(
            ("#9b59b6", "#3daee9", "#1abc9c", "#1cdc9a", "#c9ce3b", "#fdbc4b", "#f39c1f", "#f47750", "#da4453"))],
            indent=4, ensure_ascii=False) + "\n"
        mb = ET.SubElement(self.mlt, "playlist", id="main_bin")
        for k, v in (("kdenlive:folder.-1.2", L["sequences_folder"]), ("kdenlive:sequenceFolder", 2),
                     ("kdenlive:docproperties.audioChannels", 2), ("kdenlive:docproperties.binsort", 0),
                     ("kdenlive:docproperties.browserurl", ""),
                     ("kdenlive:docproperties.guidesCategories", guide_cats),
                     ("kdenlive:docproperties.documentid", doc_id),
                     ("kdenlive:docproperties.enableTimelineZone", 0),
                     ("kdenlive:docproperties.enableexternalproxy", 0), ("kdenlive:docproperties.enableproxy", 1),
                     ("kdenlive:docproperties.externalproxyparams", ""),
                     ("kdenlive:docproperties.generateimageproxy", 0), ("kdenlive:docproperties.generateproxy", 0),
                     ("kdenlive:docproperties.kdenliveversion", KDENLIVE_VERSION),
                     ("kdenlive:docproperties.patchversion", 1), ("kdenlive:docproperties.previewextension", ""),
                     ("kdenlive:docproperties.previewparameters", ""),
                     ("kdenlive:docproperties.profile", MLT_PROFILES.get((W, H, fps), "")),
                     ("kdenlive:docproperties.proxyextension", ""), ("kdenlive:docproperties.proxyimageminsize", 2000),
                     ("kdenlive:docproperties.proxyimagesize", 800), ("kdenlive:docproperties.proxyminsize", 1000),
                     ("kdenlive:docproperties.proxyparams", ""), ("kdenlive:docproperties.proxyresize", 640),
                     ("kdenlive:docproperties.seekOffset", 30000),
                     ("kdenlive:docproperties.sessionid", new_uuid()),
                     ("kdenlive:docproperties.storagefolder", doc_id),
                     ("kdenlive:docproperties.uuid", su), ("kdenlive:docproperties.version", "1.1"),
                     ("kdenlive:expandedFolders", ""), ("kdenlive:binZoom", 4),
                     ("kdenlive:extraBins", "project_bin:-1:0"), ("kdenlive:documentnotes", ""),
                     ("kdenlive:documentnotesversion", 2), ("kdenlive:docproperties.opensequences", su),
                     ("kdenlive:docproperties.activetimeline", su), ("xml_retain", 1)):
            prop(mb, k, v)
        ET.SubElement(mb, "entry", producer=su, **{"in": "00:00:00.000", "out": self.tc(length)})
        for ch in bin_chains:
            ET.SubElement(mb, "entry", producer=ch.get("id"), **{"in": "00:00:00.000", "out": ch.get("out")})
        for pr, dur in bin_titles:
            ET.SubElement(mb, "entry", producer=pr.get("id"), **{"in": "00:00:00.000", "out": self.tc(dur - 1)})
        fin = ET.SubElement(self.mlt, "tractor", id=self.id("tractor"), **{"in": "00:00:00.000", "out": self.tc(length - 1)})
        prop(fin, "kdenlive:projectTractor", 1)
        ET.SubElement(fin, "track", producer=su, **{"in": "00:00:00.000", "out": self.tc(length)})

        ET.indent(self.mlt, space=" ")
        self.output.write_text("<?xml version='1.0' encoding='utf-8'?>\n" + ET.tostring(self.mlt, encoding="unicode") + "\n",
                               encoding="utf-8")
        return {"project": str(self.output), "duration_s": round(length / fps, 3), "tracks": [p[2] for p in tracks],
                "clips": len(placed), "crossfades": len(xfades), "titles": len(self.titles_bin),
                "subtitles": str(ass) if ass else None, "cache_folder": str(self.root / doc_id)}

    def title_props(self, pr, bid, dur, xmld, t):
        for k, v in (("length", dur), ("eof", "pause"), ("resource", ""), ("meta.media.progressive", 1),
                     ("aspect_ratio", 1), ("seekable", 1), ("mlt_service", "kdenlivetitle"),
                     ("kdenlive:duration", self.tc(dur)), ("kdenlive:clipname", t["text"][:40]),
                     ("xmldata", xmld), ("kdenlive:folderid", -1), ("kdenlive:id", bid), ("kdenlive:clip_type", 2),
                     ("kdenlive:uniqueId", t["_uuid"]), ("kdenlive:control_uuid", t["_uuid"]),
                     ("force_reload", 0), ("meta.media.width", self.W), ("meta.media.height", self.H)):
            prop(pr, k, v)

    def video_fade(self, entry, n, dur):
        """Fade in and out with transparency (brightness acting on alpha too)."""
        for kind, start, end, a, b in (("fade_from_black", 0, n - 1, 0, 1), ("fade_to_black", dur - n, dur - 1, 1, 0)):
            fl = ET.SubElement(entry, "filter", id=self.id("filter"), **{"in": self.tc(start), "out": self.tc(end)})
            for k, v in (("mlt_service", "brightness"), ("kdenlive_id", kind), ("start", a), ("end", b),
                         ("level", f"00:00:00.000={a};{self.tc(end - start)}={b}"), ("alpha", -1)):
                prop(fl, k, v)


# ============================================================ reader
def read(path):
    r = ET.parse(path).getroot()
    profile = r.find("profile").attrib
    fps = int(profile["frame_rate_num"]) / int(profile.get("frame_rate_den", 1))
    by_id = {e.get("id"): e for e in r}

    def sec(v):
        if v is None:
            return None
        if ":" in v:
            h, m, s = v.split(":")
            return round(int(h) * 3600 + int(m) * 60 + float(s), 3)
        return round(int(v) / fps, 3)

    seq = next(e for e in r if e.tag == "tractor" and e.get("id", "").startswith("{"))
    sp = props(seq)
    tracks = []
    for i, tr_ref in enumerate(seq.findall("track")):
        tr = by_id.get(tr_ref.get("producer"))
        if tr is None or tr.tag != "tractor":
            continue
        tp = props(tr)
        audio = tp.get("kdenlive:audio_track") == "1"
        elements = []
        for sub in tr.findall("track"):
            pl = by_id[sub.get("producer")]
            pos = 0.0
            for el in pl:
                if el.tag == "blank":
                    pos += sec(el.get("length"))
                elif el.tag == "entry":
                    prod = by_id.get(el.get("producer"))
                    pp = props(prod) if prod is not None else {}
                    e_in, e_out = sec(el.get("in")), sec(el.get("out"))
                    d = round(e_out - e_in + 1 / fps, 3)
                    item = {"start": round(pos, 3), "duration": d, "in": e_in, "out": round(e_out + 1 / fps, 3)}
                    if pp.get("mlt_service") == "kdenlivetitle":
                        m = re.search(r">([^<]*)</content>", pp.get("xmldata", ""))
                        item["title"] = m.group(1) if m else pp.get("kdenlive:clipname")
                    else:
                        item["file"] = pp.get("resource")
                    effects = [props(f).get("kdenlive_id") or props(f).get("mlt_service") for f in el.findall("filter")]
                    if effects:
                        item["effects"] = effects
                    elements.append(item)
                    pos += d
        tracks.append({"index": i, "name": tp.get("kdenlive:track_name"), "type": "audio" if audio else "video",
                       "elements": elements})
    trans = []
    for t in seq.findall("transition"):
        tp = props(t)
        if tp.get("internal_added") == "237":
            continue
        trans.append({"type": tp.get("kdenlive_id") or tp.get("mlt_service"), "start": sec(t.get("in")),
                      "end": sec(t.get("out")), "a_track": tp.get("a_track"), "b_track": tp.get("b_track")})
    subs = json.loads(sp.get("kdenlive:sequenceproperties.subtitlesList") or "[]")
    return {"profile": {"width": int(profile["width"]), "height": int(profile["height"]), "fps": fps},
            "duration": sp.get("kdenlive:duration"), "tracks": tracks, "transitions": trans,
            "subtitles": [s.get("file") for s in subs]}


def content_frames(path):
    """Last frame with content of the main sequence. Kdenlive saves the sequence with one
    frame too many; melt would export it (black)."""
    d = read(path)
    end = max((e["start"] + e["duration"] for p in d["tracks"] for e in p["elements"]), default=0)
    return int(round(end * d["profile"]["fps"]))


def main():
    a = sys.argv[1:]
    if a[:1] == ["font"]:
        print(real_font())
        return
    if len(a) >= 2 and a[0] == "frames":
        print(content_frames(a[1]))
        return
    if len(a) < 2 or a[0] not in ("generate", "read"):
        print(__doc__)
        sys.exit(2)
    if a[0] == "read":
        print(json.dumps(read(a[1]), ensure_ascii=False, indent=1))
        return
    if len(a) < 3:
        print("[kdenlive] ERROR: usage: kdenlive_project.py generate montage.json output.kdenlive [--force]", file=sys.stderr)
        sys.exit(2)
    montage = json.loads(Path(a[1]).read_text(encoding="utf-8"))
    output = Path(a[2])
    if output.exists() and "--force" not in a:
        print(f"[kdenlive] ERROR: {output} already exists; use --force (and keep a copy first if the user edited it)",
              file=sys.stderr)
        sys.exit(1)
    res = Generator(montage, output).generate()
    print("RESULT_OK " + json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
