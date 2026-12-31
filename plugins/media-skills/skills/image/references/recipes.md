# Recipes

`IMG` stands for the full path of `image_ops.py` shown in SKILL.md.

## Contents
- One photo for the web · A folder of photos · Thumbnail with a cut-out person · `compose` format ·
  Erase an object · Change a PSD

## One photo for the web

```bash
IMG edit in.jpg -o "in web.jpg" --resize 1600x1600 --exposure 0.3 --contrast 0.1 --sharpen 0.4 --quality 85 --strip-metadata
```

`--resize WxH` is a box: the photo is fitted inside and never enlarged. With `--fit cover` it fills
the box exactly and trims the rest; `--focus 0.5,0.2` says which part to keep (0,0 is the top left).
`--crop X,Y,W,H` is in pixels of the original, before resizing.

`-o` can be repeated to write several formats from the same edit: `-o a.jpg -o a.webp -o a.xcf`.

## A folder of photos

```bash
IMG batch photos/ -o photos/web --ext jpg --resize 2048x2048 --quality 85 --strip-metadata
```

Try the settings on one or two photos, look at them, run the folder, and look at them all with
`IMG sheet photos/web/*.jpg -o TEMP.jpg`. The same tone for
all only suits photos taken in the same light. A photo that fails does not stop the others: they
are listed at the end and the exit code is 1.

## Thumbnail with a cut-out person

1. `IMG cutout person.jpg --compare -o TEMPDIR`, look at `TEMPDIR/compare.jpg` and use the better
   of `person_rembg.png` and `person_photocraft.png`.
2. Write the spec (below), leaving the subject on one side and the text on the other.
3. `IMG compose thumb.json -o thumb.jpg -o thumb.xcf`, look at it also at about 300 px wide, which
   is how a thumbnail is seen, and adjust.

Three to five words, a heavy font, strong contrast with what is behind (`darken`, `shadow`), and
nothing important in the bottom right corner: YouTube puts the duration there.

## `compose` format

```json
{
  "size": [1280, 720],
  "background": "street.jpg",
  "focus": [0.5, 0.4],
  "darken": 0.8,
  "items": [
    {"image": "person.png", "x": 740, "y": 90, "h": 630, "shadow": true},
    {"text": "Three days by bike", "x": 60, "y": 90, "size": 130, "max_w": 640,
     "font": "DejaVu Sans Bold", "color": "#ffd84a", "align": "left", "shadow": true}
  ]
}
```

- Paths are relative to the spec. Without `background`, `"color": "#202830"` fills it, and with
  neither it is transparent.
- Items are drawn in order, the last on top. `x`, `y` are the top left corner in pixels; for text
  with `"align": "center"` or `"right"`, `x` is the centre or the right edge.
- An image is trimmed to its visible part first, so `h` is the height of the subject
  (`"trim": false` keeps the margins). `w` and `h` are limits: proportions are kept.
- `max_w` shrinks a long text until it fits. The result line gives the final box and size of each
  item: check that no text overlaps another or leaves the image.
- `IMG fonts bold` lists the fonts available; use the exact name.
- The `.xcf` keeps the text editable in GIMP. GIMP writes a `.psd` with layers but turns the text
  into pixels.

## Erase an object

`IMG erase photo.jpg -o "photo clean.jpg" --box 900,300,120,80` (repeat `--box` for more). It works
well for small things on an even background: sky, wall, grass, blur. On a complex background
(railings, bricks, faces) it repeats visible patches: if the area is also large the script stops
first (exit 3) so that the user can decide. Look at the result, and if it is poor say so instead of
delivering it. A tight box, a little larger than the object and its shadow, works best.

## Change a PSD

First list the layers with an empty list, then send commands in order:

```bash
echo '[]' | IMG psd design.psd -o new.psd --ops -
```

```json
[["type.edit", {"layer": 3, "text": "New title"}]]
```

`layer` is the `id` from the list. `IMG commands` lists the groups of commands and
`IMG commands type.edit` the parameters of one. Compare
`layers_before` and `layers_after` in the result: text and adjustment layers must still be there.
PhotoCraft is an early version, so look at the picture and keep the original PSD.
