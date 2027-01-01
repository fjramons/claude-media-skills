#!/usr/bin/env bash
# Generate the synthetic media inputs of the eval cases (they are not committed to the repo).
#
#   generate.sh CASE DEST
#
# CASE: kdenlive-join-clips-crossfades-music | kdenlive-vertical-short-with-title |
#       kdenlive-compress-for-whatsapp | kdenlive-green-screen-new-background |
#       kdenlive-remove-wall-asks-before-download | all  (with "all", DEST/<case>/ is used for each case)
# Needs ffmpeg >= 7 with libx264 and libx265 (the system one, or the Kdenlive one through
# kmedia.sh when there is no system ffmpeg). Temporary files go to ${TMPDIR:-/tmp}.
set -euo pipefail

EVALS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KMEDIA="$EVALS/../skills/kdenlive/scripts/kmedia.sh"

msg()  { echo "[generate] $*" >&2; }
fail() { msg "ERROR: $1"; exit "${2:-2}"; }
[[ $# -eq 2 ]] || fail "usage: generate.sh CASE|all DEST"
case_name=$1; dest=$2

if command -v ffmpeg >/dev/null 2>&1; then FF=(ffmpeg); else FF=("$KMEDIA" ffmpeg); fi
F() { "${FF[@]}" -nostdin -hide_banner -loglevel error -y "$@"; }

gen_join() {  # phone HEVC with variable frame rate and 90 degree rotation, camera 1080p25, phone 720p30, music
  local d=$1 tmp
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/kdenlive-eval.XXXXXX")
  F -f lavfi -i "testsrc=size=1280x720:rate=60" -f lavfi -i "sine=f=550:sample_rate=48000" -t 6 \
    -vf "select='not(mod(n\,3))+eq(mod(n\,5)\,1)',setpts='N/45/TB+0.004*sin(N)/TB'" -fps_mode vfr \
    -c:v libx265 -tag:v hvc1 -x265-params log-level=error -crf 32 -c:a aac "$tmp/tmp.mp4"
  F -display_rotation 90 -i "$tmp/tmp.mp4" -c copy "$d/movil1.mp4"
  rm -f "$tmp/tmp.mp4"; rmdir "$tmp"
  F -f lavfi -i "smptehdbars=size=1920x1080:rate=25" -f lavfi -i "sine=f=330:sample_rate=48000" -t 6 \
    -c:v libx264 -crf 30 -pix_fmt yuv420p -c:a aac "$d/camara.mp4"
  F -f lavfi -i "mandelbrot=size=1280x720:rate=30" -f lavfi -i "sine=f=440:sample_rate=48000" -t 6 \
    -c:v libx264 -crf 30 -pix_fmt yuv420p -c:a aac "$d/movil2.mp4"
  # 20 s synthetic melody
  F -f lavfi -i "aevalsrc='0.2*sin(2*PI*(220+110*floor(mod(t\,4)))*t)+0.1*sin(2*PI*330*t)':s=48000:d=20" \
    -ac 2 -c:a pcm_s16le "$d/musica.wav"
}

gen_short() {  # horizontal landscape 1080p30, 15 s
  F -f lavfi -i "testsrc2=size=1920x1080:rate=30" -f lavfi -i "sine=f=300:sample_rate=48000" -t 15 \
    -c:v libx264 -crf 30 -pix_fmt yuv420p -c:a aac "$1/paisaje.mp4"
}

gen_compress() {  # vertical phone recording, VFR, 1080x1920, 20 s, high bitrate (~38 MB)
  F -f lavfi -i "testsrc2=size=1080x1920:rate=60" -f lavfi -i "sine=f=500:sample_rate=48000" -t 20 \
    -vf "select='not(mod(n\,4))+eq(mod(n\,7)\,1)',setpts='N/35/TB'" -fps_mode vfr \
    -c:v libx264 -b:v 15M -pix_fmt yuv420p -c:a aac -b:a 256k "$1/grabacion.mp4"
}

# A drawn person who moves and lifts a hand, in front of BACKGROUND (an ffmpeg source), 6 s with sound
gen_person() {  # BACKGROUND OUT
  F -f lavfi -i "$1" -f lavfi -i "color=0xc68a6e:s=220x280:r=30" -f lavfi -i "color=0xa01c2e:s=560x260:r=30" \
    -f lavfi -i "color=0xc68a6e:s=90x180:r=30" -f lavfi -i "sine=f=420:sample_rate=48000" -filter_complex \
    "[1]format=yuva444p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='255*lte(pow((X-110)/110,2)+pow((Y-140)/140,2),1)'[h];
     [0]noise=alls=5:allf=t,format=yuv444p[b];[b][2]overlay=x='360+30*sin(t)':y=460[x];[x][h]overlay=x='530+30*sin(t)':y=200[y];
     [y][3]overlay=x=960:y='if(lt(t,3),720,360)',format=yuv420p" -t 6 -c:v libx264 -crf 20 -c:a aac "$2"
}

gen_green() {  # person on an unevenly lit green cloth, and a landscape to put behind
  gen_person "gradients=s=1280x720:r=30:c0=0x1f9a35:c1=0x35c552:x0=0:y0=0:x1=1280:y1=720:speed=0.00001" "$1/saludo.mp4"
  F -f lavfi -i "gradients=s=1600x1200:c0=0x3a78c2:c1=0xe8c48a:x0=0:y0=0:x1=0:y1=1200:speed=0.00001" -frames:v 1 "$1/playa.png"
}

gen_wall() {  # the same person in front of a cream wall lit from one side
  gen_person "gradients=s=1280x720:r=30:c0=0x59513a:c1=0xb8b096:x0=0:y0=0:x1=1280:y1=0:speed=0.00001" "$1/saludo.mp4"
}

one() {
  local c=$1 d=$2
  mkdir -p "$d"
  case $c in
    kdenlive-join-clips-crossfades-music) gen_join "$d" ;;
    kdenlive-vertical-short-with-title) gen_short "$d" ;;
    kdenlive-compress-for-whatsapp) gen_compress "$d" ;;
    kdenlive-green-screen-new-background) gen_green "$d" ;;
    kdenlive-remove-wall-asks-before-download) gen_wall "$d" ;;
    *) fail "unknown case: $c" ;;
  esac
}

if [[ $case_name == all ]]; then
  for c in kdenlive-join-clips-crossfades-music kdenlive-vertical-short-with-title kdenlive-compress-for-whatsapp kdenlive-green-screen-new-background kdenlive-remove-wall-asks-before-download; do
    one "$c" "$dest/$c"
  done
else
  one "$case_name" "$dest"
fi
echo "RESULT_OK {\"case\": \"$case_name\", \"dest\": \"$dest\"}"
