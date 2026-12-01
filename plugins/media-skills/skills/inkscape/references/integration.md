# Integration with other skills

## Kdenlive: titles, captions and lower thirds

- **Sizes:** 1920×1080 for landscape (YouTube) and 1080×1920 for vertical (shorts and reels). Set `width`, `height` and `viewBox` in pixels and leave a safe area of ~5 % on each edge. In vertical, keep the bottom ~250 px and the top ~150 px clear, because that is where the apps put their controls.
- **Default position:** a title or intro caption goes in the **upper third** (in vertical, the block between y≈250 and y≈900). A lower third (name and role) goes at the bottom, above the reserved strip. Only centre it on screen if the user asks. "X on top and Y below" usually means at the top of the frame, not just X above Y.
- **Format:** PNG with transparency (`--export-background-opacity=0`, exporting the page). Kdenlive also imports SVG, but PNG avoids font differences.
- **Fonts:** convert texts to paths (`--export-text-to-path`) or export to PNG, so the result does not depend on the installed fonts.
- **Saving:** the SVG source goes in `<project>/svg/` and the PNG in `<project>/exports/`, or in `assets/` if the Kdenlive project already has that folder. Pass the absolute path of the PNG to the `kdenlive` skill for its edit JSON.
- **Animation:** for a title that fades in, export a single PNG and leave the animation to Kdenlive (transitions or opacity and position keyframes).

## Blender: logos, textures and decals

- **3D curves:** importing the SVG in Blender (`bpy.ops.import_curve.svg`) creates curves that can be extruded. For a clean import, first:
  - convert texts and strokes to paths (`object-to-path`, `object-stroke-to-path`);
  - remove filters and gradients (Blender does not import them);
  - use a plain SVG (`--export-plain-svg`).
- **Textures:** PNG with transparency at a power of 2 (1024, 2048, 4096) with `-w 2048`.
- Pass the absolute path of the exported file to the `blender` skill.

## Text size on vertical formats

At 1080 px wide, a "big" title (130–160 px bold) holds about 10–12 characters per line: split
longer titles over two lines and tell the user. Verify the layout with `--query-all` (bboxes inside
the safe area; check the text elements' ids, since a layer's or a filtered object's bbox includes
the shadow) and a small PNG. `file x.png` reporting RGBA plus `--export-background-opacity=0`
confirms the transparency.

## Thumbnails (YouTube)

- 1280×720, PNG (or JPG under 2 MB), with big text that reads at small size and a ~5 % margin on every side.
  At 1280 px wide, 130–150 px bold holds about 14–16 characters per line: split longer titles
  ("Mountain Trail / Episode 3") and say so. Text usually goes on the left or upper part, leaving
  room for a subject. A full background can be exported opaque (`--export-background-opacity=1`).
- If a video frame is the base, grab it with the `kdenlive` skill (`kflat.sh ffmpeg -ss T -i v.mp4 -frames:v 1 f.png`), place it as an `<image>` with a path relative to the SVG, and export.
