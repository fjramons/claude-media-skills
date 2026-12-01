"""Recolour an SVG: replace colours in fill/stroke (attributes, style and <style>) or set a
colour on given elements. Run it inside the sandbox:

    ink.sh py <skill>/scripts/recolor.py IN.svg OUT.svg --map "#ff0000=#1d4ed8" [--map A=B ...]
    ink.sh py <skill>/scripts/recolor.py IN.svg OUT.svg --ids house,roof --fill "#1d4ed8" [--stroke "#000"]
    ink.sh py <skill>/scripts/recolor.py IN.svg OUT.svg --all --fill "#1d4ed8"   # every filled shape

Colours are compared case-insensitively; #abc is treated as #aabbcc. Gradient stops are
recoloured by --map too. Prints a JSON report.
"""
import argparse
import json
import re

from lxml import etree

SHAPES = {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line", "text", "tspan", "g", "use"}


def norm(c):
    c = c.strip().lower()
    if re.fullmatch(r"#[0-9a-f]{3}", c):
        c = "#" + "".join(ch * 2 for ch in c[1:])
    return c


def local(tag):
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--map", action="append", default=[], help="OLD=NEW colour replacement")
    ap.add_argument("--ids", help="comma-separated ids to recolour")
    ap.add_argument("--all", action="store_true", help="recolour every shape that has a fill")
    ap.add_argument("--fill")
    ap.add_argument("--stroke")
    a = ap.parse_args()
    mapping = {norm(k): v.strip() for k, v in (m.split("=", 1) for m in a.map)}
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    tree = etree.parse(a.src, parser)
    root = tree.getroot()
    changed = 0
    colour_re = re.compile(r"#[0-9a-fA-F]{3,6}\b")

    def remap(text):
        nonlocal changed
        def sub(m):
            nonlocal changed
            n = norm(m.group(0))
            if n in mapping:
                changed += 1
                return mapping[n]
            return m.group(0)
        return colour_re.sub(sub, text)

    ids = set(filter(None, (a.ids or "").split(",")))
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if mapping:
            for attr in ("fill", "stroke", "stop-color", "style"):
                if el.get(attr):
                    el.set(attr, remap(el.get(attr)))
            if local(el.tag) == "style" and el.text:
                el.text = remap(el.text)
        target = (el.get("id") in ids) or (a.all and local(el.tag) in SHAPES and (el.get("fill") or "fill:" in (el.get("style") or "")))
        if target and (a.fill or a.stroke):
            style = el.get("style") or ""
            for prop, val in (("fill", a.fill), ("stroke", a.stroke)):
                if val:
                    style = re.sub(rf"(^|;)\s*{prop}\s*:[^;]*", "", style)
                    el.set(prop, val)
                    changed += 1
            if style.strip(";"):
                el.set("style", style.strip(";"))
            elif "style" in el.attrib:
                del el.attrib["style"]
    tree.write(a.dst, xml_declaration=True, encoding="UTF-8")
    missing = sorted(i for i in ids if root.find(f".//*[@id='{i}']") is None)
    print(json.dumps({"output": a.dst, "changes": changed, "missing_ids": missing}))


if __name__ == "__main__":
    main()
