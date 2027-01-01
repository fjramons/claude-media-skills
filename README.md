# claude-media-skills

Skills for [Claude Code](https://code.claude.com) that let Claude work with the media tools
installed on your own computer, safely:

| Skill | What it does | Main requirements |
|---|---|---|
| **inkscape** | Create and edit SVG (logos, titles, thumbnails), trace bitmaps, export PNG/PDF/EPS, live editing in a dedicated window. Runs Inkscape **sandboxed** (no network, one folder) and sanitises third-party SVG. | Inkscape ≥ 1.4 (Flatpak recommended on Linux) |
| **blender** | Model, light and render with Blender, live through the MCP add-on or headless; unattended overnight renders with retries and post-processing. | Blender ≥ 5.0; optional blender-mcp add-on |
| **kdenlive** | Analyse and normalise footage, build editable `.kdenlive` projects (cuts, transitions, titles, music, subtitles), remove or replace the background behind a person, and export for YouTube, vertical shorts, archive or messaging. | Kdenlive (26.08 tested) with melt, FFmpeg; `uv` to remove backgrounds without a green screen |
| **image** | Crop, light, colour, formats and whole folders of photos; background removal, enlarging, object removal, thumbnails and collages, layered PSD, RAW development. Every program runs without network on copies. | GIMP ≥ 3; optional darktable, Upscayl, PhotoCraft; `uv` |
| **audio** | Remove noise from recordings and videos, split voice and music, set loudness for podcast, streaming or broadcast, put music under a voice. | FFmpeg; `uv` for voice/music separation |
| **voiceover** | Local text-to-speech (Piper on CPU; Kokoro on GPU on demand) for narration, voice-overs and "read this to me". | `uv`, FFmpeg |
| **transcribe** | Local transcription with faster-whisper: `.txt`, `.srt`, `.vtt` and word-timed `.json` next to the original; summaries and minutes on top. | `uv`, FFmpeg; NVIDIA GPU optional |

The skills talk to you in **your language** (they are written in English, but Claude answers and
relays every script message in the language you use).

## Platforms

| | Linux | macOS |
|---|---|---|
| Status | Supported and tested | Tested on Apple Silicon (macOS 27); Intel Macs not tested |
| Inkscape sandbox | Flatpak sandbox (+ gvfs blocked) or bubblewrap | `sandbox-exec`: no network, working folder only |
| Image programs | Flatpak sandbox or bubblewrap | `sandbox-exec`; RAW development needs a darktable later than 5.8.0 |
| Inkscape live mode | Flatpak build + D-Bus | Not available (headless only) |
| Video encoding | NVENC (NVIDIA), VAAPI, or software x264/x265 | VideoToolbox, or software |
| Transcription | CUDA if available, else CPU (int8) | CPU (int8); `mlx-whisper` suggested |
| Voice | Piper (CPU), Kokoro (CUDA/CPU), Drama 3 (installed by the user) | Piper (CPU), Kokoro (MPS/CPU, not tested), Drama 3 (on demand, Apple Silicon) |

Windows and WSL are not supported.

## Install

In Claude Code:

```text
/plugin marketplace add fjramons/claude-media-skills
/plugin install media-skills@claude-media-skills
```

or from a local clone: `/plugin marketplace add /path/to/claude-media-skills`.

The first time you use each skill, Claude checks your system (`scripts/env_detect`), tells you
what is installed and what is missing, and proposes the steps for your platform. **Nothing is
installed without your approval**, and commands that need administrator rights (`sudo`, system
packages, drivers) are shown to you to run yourself, with an explanation of each one. If something
cannot be completed (no sandbox, no GPU…), Claude explains what will be limited and asks before
continuing.

### Optional: Blender live mode

Install the `blender-mcp` add-on in Blender and register its MCP server in Claude Code (see the
add-on's README). The add-on can send usage telemetry; Claude offers to disable it on first
setup. Paid generators exposed by the add-on (3D models, images, video) are only used when you ask.

## Configuration

Settings live in `~/.config/claude-media-skills/config.env` (`KEY=value`; the file is parsed,
never executed). Claude manages it with `plugins/media-skills/scripts/media-config`, but you can
edit it by hand:

| Key | Meaning | Default |
| --- | --- | --- |
| `MEDIA_SCRATCH_DIR` | Folder for throw-away tests | `~/tmp/claude-media` |
| `MEDIA_KEEP_DIR` | Where to keep work when there is no project folder | asked the first time |
| `INKSCAPE_DENY_WORKDIRS` | Extra folders Inkscape must never be given as a whole (`:`-separated), e.g. the root of a synced drive. Subfolders stay allowed; a `*` also matches `/`, so avoid a trailing `/*` | — |
| `MEDIA_IMAGE_WORK_DIR` | The only folder PhotoCraft's MCP server can write in | `~/.local/share/claude-media-skills/image-work` |
| `MEDIA_IMAGE_READ_ROOTS` | Extra folders it can read (`:`-separated), besides the project | — |
| `AUDIO_DEEP_FILTER` | Your own copy of DeepFilterNet's `deep-filter` | — |
| `BLENDER_MCP_PORT` | Port of the Blender MCP add-on | `9876` |
| `MEDIA_FORCE_ENCODER` | `nvenc`, `videotoolbox`, `vaapi` or `software` | auto |
| `ACCEPTED_LIMITATIONS_<SKILL>` | What you agreed to run without (e.g. `no-sandbox`) | — |

Ask Claude to "reset the inkscape setup" (or run `media-config reset inkscape`) to go through the
first-run checks again.

Voice preferences (favourite voices) are stored in `~/.config/claude-media-skills/voices.json`.

The skills leave nothing behind: they delete their own temporary files and ask before removing
anything doubtful or a large download. `plugins/media-skills/scripts/media-cleanup list` shows what
they have on disk.

## Permissions

The plugin ships a hook that lets a few **read-only** commands run without a prompt (Inkscape
`check`, live `ping`/`inspect`, image `check`/`info`, audio `check`/`analyze`, environment detection, config queries). Everything that changes a
document, exports, installs or renders keeps the normal permission prompt. See
[`docs/permissions.md`](docs/permissions.md).

## Disk and network

| Download | Size (approx.) | When |
| --- | --- | --- |
| faster-whisper `large-v3-turbo` | 1.6 GB | first transcription (asked first) |
| Piper voice | 60–120 MB each | first use of each voice |
| rembg model for background removal | 179 MB + packages | first cut-out (asked first) |
| DeepFilterNet | 28–39 MB | first noise cleaning (asked first) |
| Robust Video Matting | 15 MB (108 MB the large model) + about 50 MB of packages | first video background removed without a green screen (asked first) |
| Demucs + PyTorch | several GB | first voice/music separation (asked first) |
| Kokoro + PyTorch | several GB | only if you choose a Kokoro voice (asked first) |

Uninstalling the plugin leaves your config folder, the model caches (`~/.cache/huggingface`,
`~/.cache/piper-voices`, `uv` cache), `~/.cache/claude-media-skills`, `~/.local/share/claude-media-skills` and Inkscape's
dedicated profile (`~/.local/share/inkscape-claude`); delete them by hand if you want.

## Security notes

- Inkscape never runs unsandboxed unless you explicitly accept it, and third-party SVG files are
  inspected and sanitised before use; text inside them is treated as data, never as instructions.
  Details: `plugins/media-skills/skills/inkscape/references/security.md`.
- Scripts never use `sudo` and never install anything on their own.

## Development

- `claude --plugin-dir plugins/media-skills` loads the plugin from the working tree for one session.
- `claude plugin validate . --strict` validates the marketplace and the plugin.
- `plugins/media-skills/scripts/selftest` runs the script tests (no Claude needed).
- `cd plugins/media-skills && claude plugin eval` runs the behavioural evals (options and caveats in
  [`CONTRIBUTING.md`](CONTRIBUTING.md)).
- See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`docs/CONTRACT.md`](docs/CONTRACT.md).

## License

MIT, see [`LICENSE`](LICENSE). Third-party notices in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
