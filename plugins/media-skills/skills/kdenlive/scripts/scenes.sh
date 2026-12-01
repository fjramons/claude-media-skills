#!/usr/bin/env bash
# Detect shot changes and silences in a clip, to propose cuts.
#
#   scenes.sh FILE [SCENE_THRESHOLD=0.35] [SILENCE_DB=-35] [SILENCE_MIN_S=0.6]
#
# Output (TSV on stdout):
#   shot     <second>
#   silence  <start> <end> <duration>
# With a lot of camera movement (hand-held phone) lower the threshold to 0.25-0.3;
# with screen recordings raise it to 0.5 so that every scroll is not detected.
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"
KMEDIA="$SKILL_DIR/scripts/kmedia.sh"
probe() { if have ffprobe; then ffprobe "$@"; else "$KMEDIA" ffprobe "$@"; fi; }
ffm()   { if have ffmpeg; then ffmpeg "$@"; else "$KMEDIA" ffmpeg "$@"; fi; }

if [[ $# -lt 1 ]]; then echo "[scenes] ERROR: usage: scenes.sh FILE [THRESHOLD] [SILENCE_DB] [SILENCE_MIN_S]" >&2; exit 2; fi
f=$1
[[ -f $f ]] || { echo "[scenes] ERROR: not found: $f" >&2; exit 2; }
threshold=${2:-0.35}; db=${3:--35}; mins=${4:-0.6}
export LC_ALL=C

# Shot changes (downscaled to go fast)
if probe -v error -select_streams v:0 -show_entries stream=codec_type -of csv=p=0 "$f" | grep -q video; then
  ffm -nostdin -hide_banner -i "$f" -an \
    -vf "scale=320:-2,select='gt(scene,$threshold)',metadata=print:file=-" -f null - 2>/dev/null \
    | awk -F'pts_time:' '/pts_time/{split($2,a," "); printf "shot\t%.2f\n", a[1]}'
fi

# Silences
if probe -v error -select_streams a:0 -show_entries stream=codec_type -of csv=p=0 "$f" | grep -q audio; then
  ffm -nostdin -hide_banner -i "$f" -vn -af "silencedetect=n=${db}dB:d=${mins}" -f null - 2>&1 \
    | awk '/silence_start/{s=$NF} /silence_end/{split($0,a,"silence_end: "); split(a[2],b," "); printf "silence\t%.2f\t%.2f\t%.2f\n", s, b[1], b[1]-s}'
fi
