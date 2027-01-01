---
name: kdenlive
description: Use whenever the user wants to edit, cut, join, trim, compress or export videos, make a short or reel, add music, titles or subtitles to a video, remove or replace the background of a video (with or without a green screen), or work with a .kdenlive project, even without naming Kdenlive - e.g. "join these phone clips", "make a 1-minute video with the best bits", "make it vertical with subtitles", "compress this video for WhatsApp", "put me on a beach in this video", "júntame estos clips del móvil", "hazme un vídeo de 1 minuto con lo mejor", "pásalo a vertical con subtítulos", "comprime este vídeo para WhatsApp", "quítale el fondo a este vídeo". Edits with the local Kdenlive from Claude Code - analyzes and normalizes recordings (phone, camera, screen captures, Blender renders), proposes or applies cuts, generates editable .kdenlive projects with crossfades, titles, music, voice-over and subtitles, and exports with melt and the best available encoder (NVENC, VideoToolbox, VAAPI or software) for YouTube, vertical 9:16 social media, archive or messaging, also unattended.
---

# Video editing with Kdenlive

The way of working:

1. Claude generates or changes a `.kdenlive` project from a reproducible **montage JSON**.
2. The user opens it in Kdenlive, reviews it and retouches it.
3. Claude exports it with `melt` and the best encoder the machine has.

If the task is obvious, or the user asks for a proposal, everything can run in one go in
**unattended mode**.

Shared rules for all media skills (language, configuration and folders, first-run setup,
improving the skills): `${CLAUDE_PLUGIN_ROOT}/references/common.md`. Read its section when it
applies. Scripts print English; relay what matters in the user's language.

**Before finishing, leave nothing behind** (`common.md` §4): delete your own temporary files, ask
about anything doubtful, and if a result has a `cleanup` field, offer to delete that download.

## Scripts

Scripts live in `${CLAUDE_SKILL_DIR}/scripts/`. The path may contain spaces: **always quote it**
(below, `S="${CLAUDE_SKILL_DIR}/scripts"` and every use is `"$S/…"`).

| Script | What for |
|---|---|
| `kmedia.sh check` | Kdenlive version, melt, encoder test (1 s encode), Flatpak NVIDIA GL extension, setup. Run it first. |
| `kmedia.sh melt\|ffmpeg\|ffprobe …` | The tools of the detected Kdenlive install (its ffmpeg has the hardware encoders and libass). |
| `analyze.py PATHS… [--json f]` | Inventory: duration, real resolution (rotation applied), fps, VFR, HDR, audio. Suggests the project profile. |
| `normalize.sh DIR FPS [--sdr] FILES…` | Constant fps, rotation applied, H.264 with a short GOP. Never touches the originals. |
| `scenes.sh FILE [threshold]` | Shot changes and silences (TSV), to propose cuts. |
| `kdenlive_project.py generate montage.json out.kdenlive` | Generates the project. Format in `references/montage-format.md`. |
| `kdenlive_project.py read project.kdenlive` | JSON summary of the timeline (tracks, clips, effects, transitions, subtitles). |
| `export.sh PROJECT PROFILE OUTPUT [--srt f]` | Exports and verifies: ffprobe and 3 sample frames. Profiles in `references/export-profiles.md`. |
| `export.sh VIDEO.mp4 PROFILE OUTPUT [--srt f]` | The same for a **single video with no project**: compress, convert or burn in subtitles. Applies constant fps and rotation. |
| `remove_background.py analyze\|preview\|run FILE …` | Cuts out a person, with a green screen or without one: transparent video, or another background. See `references/remove-background.md`. |
| `unattended.sh DIR NAME [--optimize F] -- CMD…` | Long jobs detached from the session. See `references/unattended.md`. |

Every script ends with a `RESULT_OK {json}` line; `export.sh` reports the `encoder` it used.
The encoder is chosen automatically (NVIDIA → NVENC, Apple Silicon → VideoToolbox, Intel/AMD on
Linux → VAAPI, otherwise software x264/x265/SVT-AV1) after a real 1-frame test. The user can force
one with `MEDIA_FORCE_ENCODER=nvenc|videotoolbox|vaapi|software` (env or `media-config set`).

Transcription (subtitles and cut proposals) belongs to the **`transcribe`** skill:

```bash
uv run --script "${CLAUDE_PLUGIN_ROOT}/skills/transcribe/scripts/transcribe.py" FILE
```

Use it; do not reimplement it. It already handles the model download and the GPU. Its JSON has
`segments[].words[]` with `start`, `end` and `word` (older files used `segmentos`).

## First use

If `kmedia.sh check` prints `setup: pending` or `STATUS` is not `ok`, follow the first-run setup in
`common.md` §3. Kdenlive-specific points:

- **Install hints.** Linux: `flatpak install --user flathub org.kde.kdenlive` (preferred: its
  ffmpeg has NVENC, VAAPI and libass). macOS: `brew install --cask kdenlive`.
- **Old Kdenlive** (`version: OLD`): projects are written in the 26.08 / MLT 7.4x format; with
  Kdenlive older than 24.x they may not open. Suggest updating.
- **No GPU encoder:** exports still work with software encoders, only slower. Tell the user once
  and record it as an accepted limitation (`no-gpu`).
- **NVIDIA + Flatpak:** after a driver update the Flatpak needs `GL.nvidia-<version>`; `check`
  says so. Offer `flatpak update`.

| | Linux | macOS |
|---|---|---|
| Kdenlive tools | Flatpak (`flatpak run --command=melt…`) or native `melt`/`ffmpeg` | `Kdenlive.app/Contents/MacOS/melt`, ffmpeg from the app or Homebrew |
| Hardware encoder | NVENC (NVIDIA) or VAAPI (Intel/AMD) | VideoToolbox (Apple Silicon; unverified) |
| `/tmp` | The Flatpak **does not see `/tmp`**: never put media or outputs there | No restriction |
| Stopping an unattended job | `kill -- -$(cat pid)` (whole process group) | `kill $(cat pid)` |
| Fonts for titles | `fc-list` of the same install | `fc-list` if present, otherwise Helvetica |

## First: is there anything to edit?

If the request is about **one video and there is nothing to edit** (compress for WhatsApp,
convert to another format, lower the resolution, burn in existing subtitles), **do not generate a
project**. One call is enough, with the same verification:

```bash
"$S/export.sh" /path/video.mp4 messaging /path/video_whatsapp.mp4
```

`export.sh` already makes the frame rate constant and applies the rotation, so `normalize.sh`
is not needed here and `analyze.py` is optional (useful to report what the source was). Use
absolute paths. `messaging` is 2 Mbps capped VBR: about 15 MB per minute. Some WhatsApp clients
only play videos up to ~16 MB inline; longer files can be sent as a document (up to 2 GB), or
exported shorter or at lower resolution: say so when the result is over ~16 MB.

A `.kdenlive` for that is slower and adds nothing. The full flow below is for cuts, several
clips, titles, music, or when the user wants to retouch in Kdenlive.

## Where things go

Video projects get their own folder: the session's working directory if it is already a project
folder. Otherwise follow `common.md` §2 (tests in `MEDIA_SCRATCH_DIR/YYYYMMDD <name>`, work to keep
in `MEDIA_KEEP_DIR/YYYYMMDD <name>`; ask if you cannot tell which). Video is heavy: if the session
is in the home folder and space looks short, propose another location.

```
<project>/
├── media/normalized/     # CFR intermediates (the originals stay where they are)
├── transcript/           # .srt/.json from the transcribe skill
├── montage.json          # the montage JSON (reproducible source of truth)
├── montage.kdenlive      # + montage.kdenlive.ass if there are subtitles
├── exports/              # final videos and their <name>_samples/
└── jobs/                 # unattended.sh logs
```

Save the `.kdenlive` **in the project folder**: clip paths are written relative to it. With the
Linux Flatpak never put material or outputs in `/tmp`.

Next to the `.kdenlive` a **folder with a long number** appears (e.g. `2590431993745/`). It is the
project's cache folder (thumbnails, proxies, previews); the generator creates it on purpose and
Kdenlive expects it. **Do not delete it**: without it Kdenlive asks for the "storage folder" on open.

**Do not open windows on the user's screen** (Kdenlive with its UI, players, screenshots) to
check results. Verify with ffprobe, frames extracted with ffmpeg and `kdenlive_project.py read`.
If something must be confirmed in the Kdenlive UI, ask the user.

## Flow

### 1. Analyze
```bash
"$S/kmedia.sh" check
python3 "$S/analyze.py" /path/to/recordings --json <project>/inventory.json
```
- **Normalize** when there is VFR (almost always on phones and OBS), rotation, HDR or mixed fps.
  Use the suggested profile's fps or the one the user asks for: 25 is the European standard, 30
  is typical for phones and social media.
  ```bash
  "$S/normalize.sh" <project>/media/normalized 30 /path/clips/*.mp4     # --sdr if HDR
  ```
- **4K or HEVC clips:** remind the user to enable proxies in Kdenlive (the generator sets
  `enableproxy=1`).

### 2. Decide the edit
- **The user gives the times:** put them in the JSON as they are.
- **The user asks for a proposal:** transcribe and detect scenes, then present the proposal
  table as in `references/unattended.md`. Wait for approval unless they asked to do it without review.
- **Vertical (short or reel) from horizontal material:** 1080×1920 profile and
  `"framing": "fill"` on the horizontal clips. Look at a few source frames first and adjust
  `framing_x` if the subject is off-centre.
- **A vertical phone clip in a horizontal edit** goes in whole with bars (`fit`, the default).
  Mention it and offer `fill` (crops top and bottom) or a blurred background.

### 3. Generate the project
Write `montage.json` and generate:
```bash
python3 "$S/kdenlive_project.py" generate <project>/montage.json <project>/montage.kdenlive
```
Track and bin names inside Kdenlive are content: when the user does not speak English, set
`"labels"` in the JSON (see `references/montage-format.md`).
The generator refuses to overwrite. If the `.kdenlive` exists and the user has touched it,
**read it first** (`read`) so as not to lose their changes. Keep a dated copy before using
`--force`, or create `montage_v2.kdenlive`.

### 4. User review
Tell the user what to open and what to look at. If they asked for the final version straight away, export
that; otherwise export a `draft` so they can watch it without opening Kdenlive. Check the frames in
`exports/<name>_samples/` yourself. If the user retouches it in
Kdenlive, **their `.kdenlive` becomes the source of truth**: from then on export that file and do
not regenerate from the JSON.

### 5. Export
```bash
"$S/export.sh" <project>/montage.kdenlive youtube <project>/exports/montage_youtube.mp4
```
- Read the `RESULT_OK` line and **open the sample frames** with Read before calling it done.
- For a specific instant, extract the frame with `-ss` **after** `-i`. With `-ss` before `-i`
  ffmpeg may return a frame from another moment and make you think something is wrong.
- With several profiles or an edit longer than a few minutes, use `unattended.sh`.
- `archive-av1` needs an AV1 encoder; if there is none, the script says so: offer `archive`.

### Recordings with noise or low sound
If a clip with speech sounds noisy, quiet or uneven, offer to fix it with the **`audio`** skill
before assembling: `clean` and `master` write a new file with the same length, so it replaces the
clip in the montage without moving anything. Do not do it unasked on clips that sound fine.

### Removing or replacing the background
When the user wants another background behind a person, read `references/remove-background.md` and:
1. Make a sample: `python3 "$S/remove_background.py" preview FILE -o DIR`. It picks the method: colour
   key for a green or blue cloth, Robust Video Matting for anything else. Do not use a colour key on
   a plain wall, however even it looks: it also takes hair, glasses and clothes.
2. If it stops with exit 3 because of the download, tell the user the size and the licence (GPL-3.0)
   and ask. Repeat with `--install` only after a yes.
3. Look at the sheet, show the user the sample **video** with your recommendation and wait: flicker
   and vanishing hands only show in movement, and the full run is slow and large.
4. `run FILE -o OUT.mkv --analysis close|standard` gives a transparent video for Kdenlive;
   `-o OUT.mp4 --background IMAGE|VIDEO|#RRGGBB`, the finished one. The sound stays in sync.

If no version is good, say so and suggest a green cloth. It only works with people; for photos use
the `image` skill.

### Voice-over and narration
If the edit has narration, or the user gives a script, use the **`voiceover`** skill without
waiting for them to name it:
1. If you wrote the script, show it first.
2. Generate `audio/voiceover_NN.wav` with the default voices unless the user asks for others.
3. Add them to `"voiceovers"` in the montage JSON (see `references/montage-format.md`). The music
   ducks automatically while the voice speaks.
4. Subtitles for the narration need no transcription: the `.sentences.json` files from
   `voiceover` already have each sentence's timing. Shift them by each voice-over's `start`.

### Subtitles (the three outputs users usually want)
1. **Editable track in Kdenlive:** `"subtitles": "…srt"` in the JSON.
2. **Burned in:** automatic when exporting a project with a subtitle track, or
   `export.sh … --srt f.srt` on a video without a project.
3. **Separate `.srt`:** the one from `transcribe`, next to the exported video.

The `.srt` times must be those of the **edit**, not of the original clips. Most reliable: export a
`draft`, transcribe it and use that `.srt`. For vertical, transcribe with `--max-chars 32`.

## Known traps (they have already failed)
- **Explicit progressive profile in melt.** Without `-profile`, melt uses interlaced PAL and NVENC
  fails with "Interlaced encoding is not supported" (x264 silently encodes interlaced). Exporting a
  `.kdenlive` takes the profile from the project; when using melt directly pass
  `-profile atsc_1080p_25`, `uhd_2160p_30`, `vertical_hd_30`…
- **In melt, `b=` also applies to audio.** Use `vb=` and `ab=`.
- **When scaling in melt** (`width=`/`height=`), add `sample_aspect_num=1 sample_aspect_den=1
  progressive=1` and the project fps, or pixels come out non-square, interlaced or at 25 fps.
  `export.sh` already does it.
- **NVENC without `forced-idr=1`** produces keyframes where decoding cannot start, so players
  cannot seek. The scripts set it (only for NVENC; other encoders do not need it).
- **Kdenlive's and Homebrew's ffmpeg usually lack `drawtext`.** Text goes as Kdenlive titles
  (`titles` in the JSON) or as subtitles (libass).
- **Crossfades in Kdenlive:** same-track mixes (U key) need spare frames in the clips. The
  generator uses the two-track method (V1/V2 + "Dissolve"), which does not. If the user does it by
  hand, the "Dissolve" composition goes **on the clip of the upper track** and spans the overlap.
- **Audio fades in Kdenlive:** the circle at the **left** corner of the clip is the fade-in and
  the one at the **right** the fade-out.
- **Locales with a decimal comma:** in bash scripts, `printf`/`awk` with decimals need `LC_ALL=C`.
- **When writing or retouching a `.kdenlive` by hand**, Kdenlive marks it modified on open if what
  it fills in itself is missing: `kdenlive:file_hash` and `file_size` (MD5 of the first and last
  MB), `kdenlive:control_uuid`, the stream indexes (`format`, `video_index`, `audio_index`,
  `vstream`, `astream`), the volume as a keyframe (`00:00:03.000=-6.00`), or one chain per file and
  track. The generator does all of it. If a project "changes on open", compare with a copy saved by
  Kdenlive.
- **The Kdenlive sequence has one frame too many.** `export.sh` stops at the last frame with
  content; with melt directly pass `out=<frames-1>` (`kdenlive_project.py frames project.kdenlive`).
- **Fonts:** use a real family name (the generator picks Noto Sans, Ubuntu, DejaVu Sans… among
  those Kdenlive sees). With a generic name such as "Sans", Kdenlive warns about a substitution.
- **After an NVIDIA driver update**, the Flatpak needs the `GL.nvidia-<version>` extension;
  `kmedia.sh` warns if it is missing. Offer `flatpak update`.

## Closing the task
Summarize, in the user's language:
- what was generated and where (paths of the `.kdenlive`, `montage.json` and exports);
- the final duration;
- what was verified: ffprobe, the frames checked, the encoder used, and whether the user opened
  the project in Kdenlive;
- what is left for their review.

## References
- `references/montage-format.md`: the montage JSON (clips, crossfades, framing, titles, music,
  voice-overs, subtitles, labels) and the structure the generator writes.
- `references/export-profiles.md`: profiles, encoder table per backend, subtitles, checks.
- `references/remove-background.md`: methods, sample, outputs, sizes, licence and limits.
- `references/unattended.md`: when and how to work unattended, the cut proposal table.
- `assets/reference_26.08.kdenlive`: a project saved by Kdenlive 26.08 itself, to compare with.
