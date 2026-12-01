# Inkscape 1.4 from the command line: tested recipes

Every recipe runs through `ink.sh headless`:

```bash
I="${CLAUDE_SKILL_DIR}/scripts/ink.sh"   # quoted: the path may contain spaces
```

`${CLAUDE_SKILL_DIR}` is only expanded inside SKILL.md: here, replace it with the real skill
folder that SKILL.md showed you (the shell does not define that variable). `W` below is the
working folder (`INKSCAPE_WORK`).

Paths must be absolute and inside the working folder. For the full list of actions: `"$I" actions`; to see an action's syntax, run it wrong and the error shows it.

## Export

```bash
"$I" headless "$W/svg/logo.svg" --export-type=png --export-filename="$W/exports/logo.png" --export-dpi=192
"$I" headless "$W/svg/logo.svg" --export-type=png --export-filename="$W/exports/logo-512.png" -w 512   # fixed width
"$I" headless "$W/svg/a.svg" --export-type=pdf --export-filename="$W/exports/a.pdf" --export-text-to-path
"$I" headless "$W/svg/a.svg" --export-type=eps --export-filename="$W/exports/a.eps"
"$I" headless "$W/svg/a.svg" --export-plain-svg --export-filename="$W/exports/a-plain.svg"  # without Inkscape metadata
```

| Option | Use |
|---|---|
| `--export-area-page` / `--export-area-drawing` | Whole page or just the drawing. Default: page for PNG/PDF. |
| `--export-id=ID --export-id-only` | Export a single object. |
| `--export-background=#000000 --export-background-opacity=0` | Background (PNG with transparency: opacity 0). |
| `--export-text-to-path` | Texts converted to paths (essential if the destination does not have the fonts). |
| `--export-pdf-version=1.5`, `--export-ps-level=3` | Compatibility. |
| `--export-overwrite` | Overwrite the input file (avoid it: work on copies). |

## Action chains (`--actions`)

Actions are separated by `;` and arguments go after `:`. They are applied in order to the open document and end with `export-filename:…;export-do`.

```bash
# Boolean union + text to path, saved as plain SVG
"$I" headless "$W/svg/b.svg" --actions="select-by-id:r,c;path-union;select-by-id:t;object-to-path;export-plain-svg;export-filename:$W/svg/b-union.svg;export-do"

# Align everything to the centre of the page
"$I" headless "$W/svg/b.svg" --actions="select-all;object-align:hcenter vcenter page;export-filename:$W/svg/b-centred.svg;export-do"
```

The most useful editing actions:
- **Select:** `select-all`, `select-by-id:a,b`, `select-by-selector:CSS`, `select-by-element:rect`, `select-clear`.
- **Booleans:** `path-union`, `path-difference`, `path-intersection`, `path-exclusion`, `path-division`, `path-cut`, `path-combine`, `path-break-apart`, `path-simplify`.
- **Convert:** `object-to-path`, `object-stroke-to-path`, `text-convert-to-regular`.
- **Arrange:** `object-align:<sides> <relative to>` (for example `left page`, `hcenter vcenter drawing`), `object-distribute:hgap`, `selection-group`, `selection-ungroup`, `selection-top`, `selection-bottom`.
- **Transform:** `transform-translate:dx,dy`, `transform-rotate:degrees`, `transform-scale:factor`.
- **Page:** `page-fit-to-selection`, `fit-canvas-to-selection`; on the document, `fit-canvas-to-drawing`.

## Queries

```bash
"$I" headless "$W/svg/b.svg" --query-all                       # id,x,y,width,height of every object
"$I" headless "$W/svg/b.svg" --query-id=t --query-width       # one measurement of one object
```

## Tracing a bitmap (PNG/JPG → SVG)

```bash
# object-trace:{scans},{smooth},{stack},{remove_background},{speckles},{smooth_corners},{optimize}
"$I" headless "$W/img/photo.png" --actions="select-all;object-trace:8,false,true,true,2,1.0,0.2;select-clear;select-by-selector:image;delete-selection;export-plain-svg;export-filename:$W/svg/photo-vector.svg;export-do"
```

- More scans give more colours and paths (logos: 2–6; illustrations: 8–16).
- `select-by-selector:image;delete-selection` removes the original bitmap.
- Afterwards, export a PNG and look at it to check the result.

**Trace or redraw?** Tracing a simple geometric logo (circles, bars, flat colours) gives slightly
polygonal curves and, with `stack=true`, a fringe of the lower colour along anti-aliased edges. For
those logos, measure the shapes and colours (Pillow works inside `ink.sh py`) and redraw them as
exact SVG; compare the render with the original before delivering. Keep tracing for organic
artwork and photos. `smooth_corners` controls how round curves come out.

## Print PDFs

- The PDF page takes its size from the SVG `width`/`height` (use mm for print); `--export-area-page`
  is the default.
- Inkscape exports **RGB** PDFs only: tell the user, and that the print shop may convert to CMYK or
  ask for exact colours (Pantone). Ask about bleed and crop marks if the job needs them.
- Convert text to paths (`--export-text-to-path`) and check with `pdffonts` that no fonts remain.

## Filters Inkscape 1.4 does not render

- **`feDropShadow`:** Inkscape 1.4 does not render it and the shadow does not appear. Use the classic form:

  ```xml
  <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
    <feGaussianBlur in="SourceAlpha" stdDeviation="6"/>
    <feOffset dx="0" dy="6" result="b"/>
    <feComponentTransfer><feFuncA type="linear" slope="0.6"/></feComponentTransfer>
    <feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge>
  </filter>
  ```

## Editing the SVG as text (lxml, inside the sandbox)

For reproducible structural changes (colours, texts, creating elements), write a script and run it with `"$I" py script.py ARGS`. Use `lxml` and `inkex`, which ship with Inkscape. Paste this header into the script:

```python
import sys
from lxml import etree
parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
tree = etree.parse(sys.argv[1], parser)
NS = {"svg": "http://www.w3.org/2000/svg", "inkscape": "http://www.inkscape.org/namespaces/inkscape"}
for t in tree.getroot().iterfind(".//svg:text", NS):
    ...
tree.write(sys.argv[2], xml_declaration=True, encoding="UTF-8")
```

Save scripts worth keeping in `<project>/inkscape/scripts/`.
