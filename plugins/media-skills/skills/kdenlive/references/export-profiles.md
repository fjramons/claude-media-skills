# Export profiles (`export.sh`)

Projects are exported with the melt of the detected Kdenlive install; single videos with its
ffmpeg. Resolution, fps and orientation are **the project's**: a vertical short comes out vertical
because the project is 1080×1920, not because of the profile. With NVENC, IDR keyframes are forced
so players can seek anywhere.

| Profile | Video | Audio | What for |
|---|---|---|---|
| `youtube` | H.264, high quality, GOP 2 s | AAC 320k | YouTube, Vimeo and social media (horizontal or vertical). The most compatible. |
| `archive` | HEVC 10-bit (`hvc1`), high quality | AAC 256k | Keep with good quality at half the size of H.264. |
| `archive-av1` | AV1 10-bit | AAC 192k | Maximum compression. Some players and old TVs cannot play it. Not available without an AV1 encoder. |
| `messaging` | H.264 at 2 Mbps (max 3), long side ≤ 1280 px, ≤ 30 fps | AAC 128k | WhatsApp and Telegram: small files that play on any phone. |
| `draft` | Fast H.264 at half resolution | AAC 128k | Quick reviews, and transcribing the edit for subtitles. |

## Encoder table (`${CLAUDE_PLUGIN_ROOT}/scripts/lib/encoders.sh`, shared with `optimize_video`)

One table of abstract profiles × backends, used by `export.sh` (ffmpeg and melt), `normalize.sh`
(`edit` profile) and the plugin's `optimize_video` (`optimize` profile). The backend is picked
from `env_detect` (`gpu.best`) and confirmed with a 1-frame encode; if it fails, VAAPI (when a
render device exists) and then software are tried. `MEDIA_FORCE_ENCODER` forces one.
`RESULT_OK` reports `encoder` and `backend`.

| Profile | nvenc (tested reference) | videotoolbox (tested on an M4) | vaapi | software |
|---|---|---|---|---|
| youtube | h264_nvenc p6 vbr cq 19 | h264_videotoolbox q 65 | h264_vaapi qp 20 | libx264 medium crf 19 |
| archive | hevc_nvenc p6 vbr cq 22 p010 | hevc_videotoolbox q 60 main10 | hevc_vaapi qp 24 (8-bit) | libx265 medium crf 22 10-bit* |
| archive-av1 | av1_nvenc p6 vbr cq 28 p010 | — (falls back to software) | av1_vaapi qp 30 | libsvtav1 preset 6 crf 30, else libaom-av1 |
| messaging | h264_nvenc 2M/3M | h264_videotoolbox 2M/3M | h264_vaapi VBR 2M/3M | libx264 2M/3M |
| draft | h264_nvenc p2 cq 28 | h264_videotoolbox q 45 | h264_vaapi qp 28 | libx264 veryfast crf 28 |
| edit (normalize) | h264_nvenc p5 cq 18, no B-frames | q 75 | qp 18 | libx264 fast crf 17 |
| optimize | hevc_nvenc p6 cq 28 | hevc_videotoolbox q ≈ 58 | hevc_vaapi qp 28 | libx265 medium crf 28 |

\* Some libx265 builds (e.g. the Kdenlive Flatpak's) are 8-bit only; ffmpeg then encodes 8-bit.

NVENC-only options (`-forced-idr`, `rc=vbr`, `cq`) are never used with other backends. VAAPI
uses `/dev/dri/renderD128` (change with `MEDIA_VAAPI_DEVICE`).

## Subtitles
- **Editable track in Kdenlive:** set by the montage JSON (`subtitles`); melt burns it in when
  exporting the `.kdenlive`.
- **Burn into an already edited video** (or without a project): `export.sh … --srt file.srt`. It is
  a second ffmpeg + libass pass. The style adapts to horizontal or vertical; change it with
  `--subtitle-style "FontSize=…,MarginV=…"`.
- **Separate `.srt` for YouTube:** deliver the `.srt` next to the video. It must **not** also be
  burned in, or it will show twice.

If the project already has a subtitle track, do **not** also pass `--srt`, or they will appear twice.

## After exporting
- `export.sh` prints codec, resolution, whether it is progressive and the duration, and saves 3
  frames in `OUTPUT_samples/` (at 10, 50 and 90 %). Open them with Read to check the result.
- For long-term storage there is also `${CLAUDE_PLUGIN_ROOT}/scripts/optimize_video INPUT [OUTPUT]`
  (HEVC, quality-based, CRF 28 in software or the hardware equivalent; writes `INPUT_hevc.mp4`).
  It can be chained with `unattended.sh --optimize`.

## Useful checks
```bash
# Can it seek anywhere? (there should be a keyframe every 1-2 s)
ffprobe -v error -select_streams v -skip_frame nokey -show_entries frame=pts_time -of csv=p=0 output.mp4
# See a specific instant: put -ss AFTER -i so it is exact
ffmpeg -i output.mp4 -ss 12.5 -frames:v 1 -update 1 f.jpg
```
