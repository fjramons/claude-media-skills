# Developing RAW files

`IMG` stands for the full path of `image_ops.py` shown in SKILL.md.

```bash
IMG develop photo.CR2 -o photo.jpg --match-camera
IMG develop trip/*.NEF -o trip/developed --match-camera --size 2560
IMG develop photo.ARW -o photo.tif --exposure 0.5 --shadows 30 --denoise
```

- **`--match-camera`** compares the brightness with the JPEG that the camera stored in the RAW and
  matches it. Use it as the starting point: without it, darktable's neutral development is often
  darker or lighter than what the user saw on the camera. It needs `exiftool`, and it matches
  brightness, not the camera's colour style; say so if the user compares both.
- `--exposure` is in stops and adds to the match. `--shadows` and `--highlights` go from -100 to
  100: positive shadows open the dark areas, negative highlights recover bright skies.
- `--denoise` uses the noise profile of the camera; for high ISO.
- `.tif` keeps more margin for further editing; `.jpg` is for delivering.

Look at the result of one photo before developing a whole series, and develop the photos of one
light together. The RAW and its `.xmp` are not touched: the script works on a copy, so edits the
user made in darktable are **not** applied, and nothing appears in their library. If they want
their own edits exported, they must do it from darktable.

For crop, resizing with trimming or text, develop first to `.tif` or `.png` and continue with
`edit` or `compose`.
