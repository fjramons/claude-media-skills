#!/usr/bin/env bash
# Export a .kdenlive (or .mlt) project with melt, optionally burn in subtitles, and verify the result.
#
#   export.sh PROJECT PROFILE OUTPUT.mp4 [--srt SUBS.srt] [--subtitle-style "FontSize=..."] [-- melt props]
#   export.sh VIDEO.mp4 PROFILE OUTPUT.mp4 [--srt SUBS.srt]   # a single video, no project
#
# A single video (compress, convert, burn in subtitles) needs no project: Kdenlive's ffmpeg is
# used directly, at constant frame rate (fixes phone VFR) and with the rotation applied.
#
# PROFILE (encoder chosen from encoders.sh: NVENC, VideoToolbox, VAAPI or software;
#          override with MEDIA_FORCE_ENCODER=nvenc|videotoolbox|vaapi|software):
#   youtube      H.264 high quality, AAC 320k. Horizontal or vertical: resolution and
#                orientation come from the project.
#   archive      HEVC 10-bit (hvc1), AAC 256k. To keep with good quality.
#   archive-av1  AV1 10-bit, AAC 192k. Smaller, less compatible. Skipped if no AV1 encoder.
#   messaging    H.264, long side at most 1280 px, ~2-3 Mbps, AAC 128k, at most 30 fps.
#                Plays on WhatsApp/Telegram.
#   draft        Fast H.264 at half resolution, for reviews.
#
# At the end: ffprobe summary, 3 sample frames in OUTPUT_samples/ (at 10, 50 and 90 %)
# and a line RESULT_OK {"output", "profile", "encoder", "backend", "seconds", "samples", "log"}.
# Extra melt properties can be passed after "--" (e.g. in=0 out=250).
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

msg()  { echo "[export] $*" >&2; }
fail() { msg "ERROR: $1"; exit "${2:-2}"; }
usage="usage: export.sh PROJECT|VIDEO PROFILE OUTPUT [--srt f.srt] [--subtitle-style S] [-- melt props]"

# Verification tools: system ffprobe/ffmpeg if present, otherwise Kdenlive's.
probe() { if have ffprobe; then ffprobe "$@"; else "$KMEDIA" ffprobe "$@"; fi; }
ffm()   { if have ffmpeg; then ffmpeg "$@"; else "$KMEDIA" ffmpeg "$@"; fi; }

[[ $# -ge 3 ]] || fail "$usage"
src=$(abspath "$1"); profile=$2; out=$3
shift 3
[[ -f $src ]] || fail "not found: $src"
case $profile in youtube|archive|archive-av1|messaging|draft) ;; *) fail "unknown profile: $profile ($usage)" ;; esac
mkdir -p "$(dirname "$out")"
out=$(abspath "$out")
srt=""; style=""; extra=()
while [[ $# -gt 0 ]]; do
  case $1 in
    --srt) [[ $# -ge 2 ]] || fail "$usage"; srt=$(abspath "$2"); [[ -f $srt ]] || fail "not found: $srt"; shift 2 ;;
    --subtitle-style) [[ $# -ge 2 ]] || fail "$usage"; style=$2; shift 2 ;;
    --) shift; extra=("$@"); break ;;
    *) fail "unknown option: $1" ;;
  esac
done

# shellcheck disable=SC2034  # read by encoders.sh
ENC_FFMPEG=("$KMEDIA" ffmpeg)
pre=(); venc=()
enc_pick "$profile" || exit 1
msg "encoder: $ENC_CODEC ($ENC_BACKEND)"

is_video=1
case $(lower "$src") in *.kdenlive|*.mlt|*.xml) is_video=0 ;; esac

# Real font family for burned-in subtitles (a generic "Sans" makes libass/Kdenlive substitute).
font=$(python3 "$SKILL_DIR/scripts/kdenlive_project.py" font 2>/dev/null || echo "DejaVu Sans")

t0=$(date +%s)
if [[ $is_video == 1 ]]; then
  # --- Single video: Kdenlive's ffmpeg, no melt ---
  read -r VW VH _ AFPS < <(probe -v error -select_streams v:0 -show_entries stream=width,height,avg_frame_rate:stream_side_data=rotation \
      -of json "$src" | python3 -c '
import json,sys
from fractions import Fraction
s=json.load(sys.stdin)["streams"][0]
rot=next((int(d.get("rotation",0)) for d in s.get("side_data_list",[]) if "rotation" in d),0)
w,h=s["width"],s["height"]
if abs(rot)%180==90: w,h=h,w
print(w,h,rot,float(Fraction(s.get("avg_frame_rate","25/1") or "25/1") or 25))')
  F=30; best=999
  for f in 24 25 30 50 60; do
    d=$(LC_ALL=C awk -v a="$AFPS" -v b="$f" 'BEGIN{x=a-b; if(x<0)x=-x; printf "%d", x*100}')
    (( d < best )) && { best=$d; F=$f; }
  done
  case $profile in messaging|draft) (( F > 30 )) && F=30 ;; esac
  long=$(( VW > VH ? VW : VH ))
  case $profile in messaging) max=1280 ;; draft) max=$(( long / 2 )) ;; *) max=$long ;; esac
  vf="fps=$F"
  (( long > max )) && vf="$vf,scale=w='if(gt(iw,ih),$max,-2)':h='if(gt(iw,ih),-2,$max)'"
  vf="$vf,setsar=1"
  if [[ -n $srt ]]; then
    if (( VH > VW )); then fs=13; mv=60; else fs=20; mv=25; fi
    style=${style:-"FontName=$font,FontSize=$fs,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,MarginV=$mv,Alignment=2"}
    vf="$vf,subtitles=filename='${srt//:/\\:}':force_style='$style'"
  fi
  case $profile in youtube) ab=320k ;; archive) ab=256k ;; archive-av1) ab=192k ;; *) ab=128k ;; esac
  # software/hardware encoders need a known 8/10-bit input; vaapi uploads to the GPU here
  vf="$vf$(enc_vf_suffix)"
  read_lines pre enc_ffmpeg_pre
  read_lines venc enc_ffmpeg_video "$profile" $(( F * 2 ))
  log="${out%.*}.ffmpeg.log"
  if ! "$KMEDIA" ffmpeg -nostdin -hide_banner -loglevel error -y "${pre[@]+"${pre[@]}"}" -i "$src" -map 0:v:0 -map '0:a:0?' -vf "$vf" -fps_mode cfr \
       "${venc[@]}" -c:a aac -b:a "$ab" -ar 48000 -movflags +faststart "$out" >"$log" 2>&1; then
    msg "ERROR: ffmpeg failed; see $log"; tail -8 "$log" >&2
    msg "       To try another encoder: MEDIA_FORCE_ENCODER=software"; exit 1
  fi
  if [[ -s $log ]]; then :; else rm -f "$log"; log="(no errors)"; fi
else
  # --- Project: melt ---
  # Project resolution (to scale messaging/draft and to size subtitles)
  read -r W H < <(grep -o '<profile[^>]*>' "$src" | head -n 1 | sed -E -e 's/.*width="([0-9]+)".*height="([0-9]+)".*/\1 \2/' -e t -e 's/.*height="([0-9]+)".*width="([0-9]+)".*/\2 \1/')
  W=${W:-1920}; H=${H:-1080}
  FPSN=$(grep -o '<profile[^>]*>' "$src" | head -n 1 | grep -o 'frame_rate_num="[0-9]*"' | grep -o '[0-9]*' || echo 25)
  FPSD=$(grep -o '<profile[^>]*>' "$src" | head -n 1 | grep -o 'frame_rate_den="[0-9]*"' | grep -o '[0-9]*' || echo 1)
  scale_props() { # max long side -> "width=.. height=.." (even numbers)
    local max=$1 w=$W h=$H
    if (( w >= h && w > max )); then h=$(( h * max / w / 2 * 2 )); w=$max
    elif (( h > w && h > max )); then w=$(( w * max / h / 2 * 2 )); h=$max; fi
    # When the size changes, melt builds a new profile (25 fps, interlaced) by default: keep the
    # project fps and force progressive (x264 would otherwise encode interlaced).
    printf '%s\n' "width=$w" "height=$h" sample_aspect_num=1 sample_aspect_den=1 progressive=1 "frame_rate_num=$FPSN" "frame_rate_den=$FPSD"
  }

  sc=()
  common=(acodec=aac ar=48000 channels=2 real_time=-4 threads=0 movflags=+faststart)
  read_lines v enc_melt_video "$profile"
  case $profile in
    youtube) a=(ab=320k) ;;
    archive) a=(ab=256k) ;;
    archive-av1) a=(ab=192k) ;;
    messaging) a=(ab=128k); read_lines sc scale_props 1280; v+=("${sc[@]}") ;;
    draft) a=(ab=128k); read_lines sc scale_props $(( (W > H ? W : H) / 2 )); v+=("${sc[@]}") ;;
  esac

  # Stop at the real content: the Kdenlive sequence has one frame too many.
  if [[ $src == *.kdenlive ]] && ! printf '%s\n' "${extra[@]+"${extra[@]}"}" | grep -q '^out='; then
    nf=$(python3 "$SKILL_DIR/scripts/kdenlive_project.py" frames "$src" 2>/dev/null || echo 0)
    (( nf > 0 )) && extra+=("out=$((nf - 1))")
  fi

  target=$out
  [[ -n $srt ]] && target="${out%.*}.no-subs.${out##*.}"
  log="${out%.*}.melt.log"
  if ! "$KMEDIA" melt -quiet "$src" -consumer "avformat:$target" "${v[@]}" "${a[@]}" "${common[@]}" "${extra[@]+"${extra[@]}"}" >"$log" 2>&1; then
    msg "ERROR: melt failed; last lines of $log:"; tail -15 "$log" >&2; exit 1
  fi
  if grep -qiE "No capable devices|Interlaced encoding is not supported|Error while opening encoder|Failed to (open|initialise) VAAPI" "$log"; then
    msg "ERROR: the $ENC_CODEC encoder failed; see $log"; tail -8 "$log" >&2
    msg "       To try another encoder: MEDIA_FORCE_ENCODER=software"; exit 1
  fi

  if [[ -n $srt ]]; then
    # Font size relative to the height: vertical needs a larger font and a higher margin
    if (( H > W )); then fs=13; mv=60; else fs=20; mv=25; fi
    style=${style:-"FontName=$font,FontSize=$fs,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,MarginV=$mv,Alignment=2"}
    read_lines pre enc_ffmpeg_pre
    read_lines venc enc_ffmpeg_video "$profile" $(( FPSN * 2 / FPSD ))
    if ! "$KMEDIA" ffmpeg -nostdin -hide_banner -loglevel error -y "${pre[@]+"${pre[@]}"}" -i "$target" \
         -vf "subtitles=filename='${srt//:/\\:}':force_style='$style'$(enc_vf_suffix)" "${venc[@]}" \
         -c:a copy -movflags +faststart "$out"; then
      fail "subtitle burn-in failed (the version without subtitles is $target)" 1
    fi
    rm -f "$target"
  fi
fi
secs=$(( $(date +%s) - t0 ))

# Verification
info=$(probe -v error -show_entries stream=codec_type,codec_name,width,height,field_order,pix_fmt:format=duration,size \
  -of json "$out")
dur=$(probe -v error -show_entries format=duration -of csv=p=0 "$out")
sdir="${out%.*}_samples"; mkdir -p "$sdir"
for p in 10 50 90; do
  t=$(LC_ALL=C awk -v d="$dur" -v p="$p" 'BEGIN{printf "%.2f", d*p/100}')
  # coarse seek before -i, exact seek after it (a -ss before -i alone can return another frame)
  ts=$(LC_ALL=C awk -v t="$t" 'BEGIN{x=t-3; if(x<0)x=0; printf "%.2f", x}')
  ffm -nostdin -hide_banner -loglevel error -y -ss "$ts" -i "$out" -ss "$(LC_ALL=C awk -v t="$t" -v a="$ts" 'BEGIN{printf "%.2f", t-a}')" \
    -frames:v 1 -vf "scale='min(960,iw)':-2:out_range=full,format=yuvj420p" -update 1 -q:v 3 "$sdir/p$p.jpg" 2>/dev/null || true
done
printf '%s' "$info" | python3 -c '
import json, sys
d = json.load(sys.stdin)
f = d["format"]
for s in d["streams"]:
    line = ["", s["codec_type"], s["codec_name"]]
    if s["codec_type"] == "video":
        line += ["%sx%s" % (s["width"], s["height"]), s.get("pix_fmt", ""), s.get("field_order", "")]
    print(" ".join(line))
print("  duration %.2fs, %.1f MB" % (float(f["duration"]), int(f["size"]) / 1e6))'
# Also keep the result next to the samples, so the encoder used can be checked later.
python3 -c 'import json,sys; a=sys.argv[1:]; r=json.dumps({"output": a[0], "profile": a[1], "encoder": a[2],
  "backend": a[3], "seconds": int(a[4]), "samples": a[5], "log": a[6]}, ensure_ascii=False)
open(a[5].rstrip("/") + "/export-result.json", "w").write(r + "\n") if a[5] else None
print("RESULT_OK " + r)' \
  "$out" "$profile" "$ENC_CODEC" "$ENC_BACKEND" "$secs" "$sdir" "$log"
