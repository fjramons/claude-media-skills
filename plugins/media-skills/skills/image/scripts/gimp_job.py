"""Runs INSIDE GIMP 3 (python-fu-eval), started by image_ops.py in a sandbox. Not a command.

Reads the job list from $GIMP_JOB and writes $GIMP_JOB.result (one entry per job). A job:
  {"input": FILE | null, "canvas": [w, h, "#rrggbb" | null], "ops": [{"op": ...}],
   "outputs": [{"path": FILE, "quality": 1-100}], "strip": bool}
Paths are inside the staging folder, the only one GIMP can see.
"""
import json
import os
import traceback

import gi

gi.require_version("Gimp", "3.0")
gi.require_version("Gegl", "0.4")
from gi.repository import Gegl, Gimp, Gio  # noqa: E402

NI = Gimp.RunMode.NONINTERACTIVE
FLAT = (".jpg", ".jpeg")
LAYERED = (".xcf", ".psd", ".ora")


def gfile(path):
    return Gio.File.new_for_path(path)


def gegl(drawable, operation, **props):
    f = Gimp.DrawableFilter.new(drawable, operation, operation)
    if f is None:
        raise RuntimeError(f"GEGL operation not available: {operation}")
    cfg = f.get_config()
    for key, value in props.items():
        cfg.set_property(key.replace("_", "-"), value)
    f.update()
    drawable.merge_filter(f)


def base(img):
    """The photo itself: the bottom layer. Tone changes never touch the text or layers above it."""
    return img.get_layers()[-1]


def op_crop(img, o):
    x, y, w, h = o["x"], o["y"], o["w"], o["h"]
    if x < 0 or y < 0 or w < 1 or h < 1 or x + w > img.get_width() or y + h > img.get_height():
        raise ValueError(f"crop {x},{y},{w},{h} is outside the {img.get_width()}x{img.get_height()} image")
    img.crop(w, h, x, y)


def op_resize(img, o):
    w, h = o.get("w"), o.get("h")
    iw, ih = img.get_width(), img.get_height()
    if o.get("fit") == "cover":
        k = max(w / iw, h / ih)
        nw, nh = max(w, round(iw * k)), max(h, round(ih * k))
        img.scale(nw, nh)
        fx, fy = o.get("focus", (0.5, 0.5))
        img.crop(w, h, round((nw - w) * fx), round((nh - h) * fy))
        return
    k = min((w or 1e9) / iw, (h or 1e9) / ih)
    if not o.get("enlarge"):
        k = min(k, 1.0)
    img.scale(max(1, round(iw * k)), max(1, round(ih * k)))


def op_auto(img, _o):
    base(img).levels_stretch()


def op_levels(img, o):
    gegl(base(img), "gegl:levels", in_low=float(o.get("black", 0)), in_high=float(o.get("white", 1)))


def op_gamma(img, o):
    base(img).levels(Gimp.HistogramChannel.VALUE, 0.0, 1.0, True, float(o["value"]), 0.0, 1.0, True)


def op_exposure(img, o):
    gegl(base(img), "gegl:exposure", exposure=float(o["ev"]))


def op_contrast(img, o):
    base(img).brightness_contrast(0.0, float(o["value"]))


def op_saturation(img, o):
    gegl(base(img), "gegl:saturation", scale=float(o["scale"]))


def op_kelvin(img, o):
    gegl(base(img), "gegl:color-temperature", original_temperature=6500.0, intended_temperature=float(o["value"]))


def op_sharpen(img, o):
    gegl(base(img), "gegl:unsharp-mask", std_dev=float(o.get("radius", 1.0)), scale=float(o["amount"]))


def op_layer(img, o):
    layer = Gimp.file_load_layer(NI, img, gfile(o["path"]))
    if layer is None:
        raise RuntimeError("cannot load layer")
    img.insert_layer(layer, None, 0)
    layer.set_name(o.get("name", "layer"))
    if o.get("w") or o.get("h"):
        k = min(o.get("w", 1e9) / layer.get_width(), o.get("h", 1e9) / layer.get_height())
        layer.scale(max(1, round(layer.get_width() * k)), max(1, round(layer.get_height() * k)), False)
    layer.set_offsets(o.get("x", 0), o.get("y", 0))
    box = [o.get("x", 0), o.get("y", 0), layer.get_width(), layer.get_height()]
    if o.get("shadow"):
        gegl(layer, "gegl:dropshadow", x=8.0, y=8.0, radius=14.0, opacity=0.6)
    return {"name": layer.get_name(), "box": box}


def op_text(img, o):
    font = Gimp.Font.get_by_name(o["font"])
    if font is None:
        raise ValueError(f"font not found: {o['font']} (list them with `image_ops.py fonts`)")
    size = float(o["size"])
    unit = Gimp.Unit.pixel()
    layer = Gimp.TextLayer.new(img, o["text"], font, size, unit)
    img.insert_layer(layer, None, 0)
    limit = o.get("max_w")
    while limit and layer.get_width() > limit and size > 8:
        size = max(8.0, size * min(0.97, limit / layer.get_width()))
        layer.set_font_size(size, unit)
    layer.set_color(Gegl.Color.new(o.get("color", "#ffffff")))
    w, h = layer.get_width(), layer.get_height()
    x = {"left": o["x"], "center": o["x"] - w // 2, "right": o["x"] - w}[o.get("align", "left")]
    layer.set_offsets(x, o["y"])
    if o.get("shadow"):
        # a separate blurred copy below, so the text layer itself stays editable
        copy = layer.copy()
        img.insert_layer(copy, None, 1)
        copy.set_name("shadow")
        gegl(copy, "gegl:dropshadow", x=0.0, y=4.0, radius=10.0, opacity=0.9)
    inside = x >= 0 and o["y"] >= 0 and x + w <= img.get_width() and o["y"] + h <= img.get_height()
    return {"text": o["text"], "box": [x, o["y"], w, h], "size": round(size, 1), "inside": inside}


def export(img, out, strip):
    path = out["path"]
    ext = os.path.splitext(path)[1].lower()
    dup = img.duplicate()
    if ext in FLAT:
        dup.flatten()
    elif ext not in LAYERED and len(dup.get_layers()) > 1:
        dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    proc = {".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp", ".png": "png", ".tif": "tiff", ".tiff": "tiff"}.get(ext)
    if strip:
        dup.set_metadata(Gimp.Metadata.new())
    if proc:
        p = Gimp.get_pdb().lookup_procedure(f"file-{proc}-export")
        cfg = p.create_config()
        cfg.set_property("image", dup)
        cfg.set_property("file", gfile(path))
        # Without a window GIMP drops all of these by default. Losing the colour profile changes
        # the colours of a wide-gamut photo; an old thumbnail would still show what was cropped.
        cfg.set_property("include-color-profile", True)
        for kind in ("exif", "iptc", "xmp"):
            cfg.set_property(f"include-{kind}", not strip)
        cfg.set_property("include-thumbnail", False)
        if proc == "jpeg":
            cfg.set_property("quality", out.get("quality", 92) / 100.0)
        elif proc == "webp":
            cfg.set_property("quality", float(out.get("quality", 92)))
        elif proc == "tiff":
            cfg.set_property("compression", "lzw")
        ok = p.run(cfg).index(0) == Gimp.PDBStatusType.SUCCESS
    else:
        ok = Gimp.file_save(NI, dup, gfile(path), None)
    dup.delete()
    if not ok or not os.path.exists(path):
        raise RuntimeError(f"GIMP could not write {os.path.basename(path)}")


def run(job):
    if job.get("input"):
        img = Gimp.file_load(NI, gfile(job["input"]))
        if img is None:
            raise RuntimeError("GIMP could not open the file")
        if job.get("ops") and img.get_base_type() != Gimp.ImageBaseType.RGB:
            img.convert_rgb()
    else:
        w, h, color = job["canvas"]
        img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
        layer = Gimp.Layer.new(img, "background", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
        img.insert_layer(layer, None, 0)
        if color:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            layer.fill(Gimp.FillType.FOREGROUND)
        else:
            layer.fill(Gimp.FillType.TRANSPARENT)
    placed = [r for r in (globals()["op_" + o["op"]](img, o) for o in job.get("ops", [])) if r]
    result = {"ok": True, "size": [img.get_width(), img.get_height()], "placed": placed}
    for out in job["outputs"]:
        export(img, out, job.get("strip"))
    img.delete()
    return result


def main():
    path = os.environ["GIMP_JOB"]
    with open(path, encoding="utf-8") as fh:
        jobs = json.load(fh)
    results = []
    if jobs == "fonts":
        results = sorted({f.get_name() for f in Gimp.fonts_get_list("")})
    else:
        for job in jobs:
            try:
                results.append(run(job))
            except Exception as e:  # one bad photo must not stop a batch
                results.append({"ok": False, "error": f"{e}", "trace": traceback.format_exc()[-800:]})
    with open(path + ".result", "w", encoding="utf-8") as fh:
        json.dump(results, fh)


main()
