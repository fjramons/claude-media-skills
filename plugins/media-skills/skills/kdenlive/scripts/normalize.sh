#!/usr/bin/env bash
# Normalize clips so Kdenlive edits them without surprises:
#   - constant frame rate (CFR) at the project fps (phone and OBS VFR desyncs audio in Kdenlive),
#   - rotation metadata applied to the pixels,
#   - HDR (HLG/PQ) converted to SDR Rec.709 on request,
#   - H.264 with a short GOP (1 s) so the timeline stays smooth; encoder from encoders.sh
#     ("edit" profile: NVENC, VideoToolbox, VAAPI or software; MEDIA_FORCE_ENCODER overrides),
#   - AAC 48 kHz audio.
# Never touches the originals: writes OUTPUT_DIR/<same name>.mp4 and skips existing outputs.
#
#   normalize.sh OUTPUT_DIR FPS [--sdr] [--scale WIDTHxHEIGHT] FILE...
#
# Example: normalize.sh /proj/media/normalized 30 ~/Videos/phone/*.mp4
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"
# shellcheck source=../../../scripts/lib/config.sh
. "$PLUGIN_DIR/scripts/lib/config.sh"
# shellcheck source=../../../scripts/lib/encoders.sh
. "$PLUGIN_DIR/scripts/lib/encoders.sh"
KMEDIA="$SKILL_DIR/scripts/kmedia.sh"

msg()  { echo "[normalize] $*" >&2; }
fail() { msg "ERROR: $1"; exit "${2:-2}"; }
usage="usage: normalize.sh OUTPUT_DIR FPS [--sdr] [--scale WxH] FILE..."

[[ $# -ge 2 ]] || fail "$usage"
outdir=$1; fps=$2
shift 2
[[ $fps =~ ^[0-9]+$ ]] || fail "FPS must be an integer ($usage)"
sdr=0; scale=""
while [[ ${1:-} == --* ]]; do
  case $1 in
    --sdr) sdr=1; shift ;;
    --scale) [[ $# -ge 2 ]] || fail "$usage"; scale=$2; shift 2 ;;
    *) fail "unknown option: $1" ;;
  esac
done
[[ $# -gt 0 ]] || fail "no input files ($usage)"
mkdir -p "$outdir"
outdir=$(abspath "$outdir")

# shellcheck disable=SC2034  # read by encoders.sh
ENC_FFMPEG=("$KMEDIA" ffmpeg)
pre=(); venc=()
enc_pick edit || exit 1
msg "encoder: $ENC_CODEC ($ENC_BACKEND)"
read_lines pre enc_ffmpeg_pre
read_lines venc enc_ffmpeg_video edit "$fps"

for f in "$@"; do
  f=$(abspath "$f")
  [[ -f $f ]] || { msg "WARNING: not found, skipped: $f"; continue; }
  base=$(basename "${f%.*}")
  out="$outdir/$base.mp4"
  if [[ -e $out ]]; then msg "already exists, skipped: $out"; continue; fi
  vf="fps=$fps"
  if [[ $sdr == 1 ]]; then
    vf="zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,$vf"
  else
    vf="$vf,format=yuv420p"
  fi
  [[ -n $scale ]] && vf="$vf,scale=${scale/x/:}:force_original_aspect_ratio=decrease"
  vf="$vf$(enc_vf_suffix)"
  SECONDS=0
  # ffmpeg applies the rotation (autorotate) by default when filtering.
  "$KMEDIA" ffmpeg -nostdin -hide_banner -loglevel error -y "${pre[@]+"${pre[@]}"}" -i "$f" \
    -vf "$vf" -fps_mode cfr "${venc[@]}" \
    -c:a aac -b:a 256k -ar 48000 -movflags +faststart "$out"
  echo "[normalize] $(basename "$f") -> $out (${SECONDS}s)"
done
python3 -c 'import json,sys; print("RESULT_OK " + json.dumps({"output_dir": sys.argv[1], "encoder": sys.argv[2], "backend": sys.argv[3]}, ensure_ascii=False))' \
  "$outdir" "$ENC_CODEC" "$ENC_BACKEND"
