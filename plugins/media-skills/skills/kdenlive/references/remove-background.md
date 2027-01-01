# Removing the background of a video

`scripts/remove_background.py` cuts out a person and leaves a transparent video, or puts another
background behind. Everything runs on the processor; the original is never written.

## Choosing the method

`analyze` and `--method auto` decide by looking at the top and the sides of eight frames:

| Method | When | Needs |
|---|---|---|
| `screen` | An even green or blue cloth fills the top and the sides | Nothing: ffmpeg's colour key, with its reflection on the person removed |
| `ai` | Anything else: a wall, a room, a moving camera | Robust Video Matting (RVM), **people only** |

Do not try a colour key on a plain wall. A white, cream or grey wall has almost the same colour as
skin in shadow, grey hair, glasses and neutral clothes, and light is never even: in tests it took
away hair, an eyebrow and a collar with every setting. A wall that looks uniform is still `ai`.

Objects and animals are not people: RVM leaves nothing of them, and the script warns. For a still
picture of an object use the `image` skill.

## The sample comes first

```bash
python3 "$S/remove_background.py" preview clip.mp4 -o <project>/samples            # picks the moments
python3 "$S/remove_background.py" preview clip.mp4 -o <project>/samples --at 4 15  # or choose them
```

It writes one video and one contact sheet, with the columns of the `columns` field from left to right:
the original and each version, over magenta, where every fault shows. Without `--at` it takes the
three sharpest changes. If you can see from the video when hands come in, pass those seconds: they
are what fails most.

With `ai` there are two versions, which differ in how large the model sees the picture:

| `--analysis` | Better at | Fails at |
|---|---|---|
| `close` (default of `run`) | Hands and arms near the camera, selfies, head and shoulders | May leave a bit of wall in small gaps, such as between the fingers and the face |
| `standard` | Small gaps, the whole body, people farther away | Large hands near the camera may fade or vanish |

Open the sheet yourself and look for missing hands, leftover wall and eaten hair. Then give the user
the **video**: flicker only shows in movement. Say which version you recommend and why, and wait for
their answer before the full run, which takes minutes and a lot of disk. If neither is good, try
`--model large` (another download, same permission), which helps in some clips and not in others. If
that fails too, say so: a green cloth, or the same clip with the person farther from the wall and
more light, is a better answer than a bad cut-out.

## The full video

```bash
python3 "$S/remove_background.py" run clip.mp4 -o clip_transparent.mkv --analysis close
python3 "$S/remove_background.py" run clip.mp4 -o clip_beach.mp4 --background beach.jpg
```

| Output | What it is | Size at 1080p30 |
|---|---|---|
| `.mkv` | Transparent FFV1, no loss. For Kdenlive | about 0.5-1.5 GB per minute |
| `.mov` | Transparent ProRes 4444. For DaVinci, Premiere or Final Cut | about 3 GB per minute |
| `.mp4` with `--background` | Finished video over an image, a video (repeated if short) or `#RRGGBB` | like any video |

If the user does not say what goes behind, give the `.mkv` and say its size. Images and videos are
enlarged and cropped to fill the picture. The result has a constant frame rate and, in `.mkv`, the
very same sound. The script checks frames, length, sound and transparency before delivering.

For a long video use `unattended.sh`; `preview` gives `estimated_minutes`. HDR clips need
`normalize.sh --sdr` first (exit 3).

## In Kdenlive

Put the background on the lower video track (V1) and the transparent clip on the one above (V2), at
the same time: no effect is needed. The montage JSON has a single sequence of clips, so it cannot put
one over the other: to edit with cuts, titles or music from the JSON, make the `.mp4` with its
background first and use that as the clip.

## Downloads and licence

RVM's `light` model is 15 MB, `large` 108 MB, and ONNX Runtime with NumPy takes about 140 MB on disk.
The script stops with exit 3 until it gets `--install`: tell the user the size and the licence and ask.
RVM is **GPL-3.0**, downloaded from its own GitHub release and not part of this plugin; its last code
change was in 2023. `media-cleanup remove rvm` deletes everything.

## Known limits

- Checked with one real recording (a selfie in front of a textured wall, lamp light) and, for the
  green screen, only with generated video. Daylight, several people and the whole body are untested:
  rely on the sample.
- Fast hands lose part of the sleeve for some frames; the thin arms of glasses vanish when the head turns;
  loose hair gets a little soft.
- About 3 minutes per minute of 1080p30 on a 20-thread laptop.
