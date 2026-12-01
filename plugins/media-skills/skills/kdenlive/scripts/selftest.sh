#!/usr/bin/env bash
# kdenlive self-tests (called by the plugin's scripts/selftest). PASS/FAIL/SKIP lines.
set -uo pipefail
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
T=$(mktemp -d "${TMPDIR:-/tmp}/kdenlive-selftest.XXXXXX"); trap 'rm -rf -- "${T:?}"' EXIT
dur() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1" 2>/dev/null; }
if ! "$D/kmedia.sh" check >/dev/null 2>&1; then echo "SKIP kdenlive.*: kmedia.sh check not ok (Kdenlive missing?)"; exit 0; fi
echo "PASS kdenlive.check"
ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=size=1280x720:rate=30 -f lavfi -i sine=f=440 -t 2 \
  -c:v libx264 -pix_fmt yuv420p -c:a aac "$T/in clip.mp4" || { echo "FAIL kdenlive.input: ffmpeg"; exit 0; }
for loc in C es_ES.UTF-8 de_DE.UTF-8; do
  for enc in auto software; do
    out="$T/out-$loc-$enc.mp4"
    if [[ $enc == auto ]]; then r=$(LC_ALL=$loc "$D/export.sh" "$T/in clip.mp4" youtube "$out" 2>&1 | tail -1)
    else r=$(LC_ALL=$loc MEDIA_FORCE_ENCODER=software "$D/export.sh" "$T/in clip.mp4" youtube "$out" 2>&1 | tail -1); fi
    d=$(dur "$out")
    if [[ $r == RESULT_OK* && ${d%%.*} == 2 ]]; then echo "PASS kdenlive.export-$enc-$loc"; else echo "FAIL kdenlive.export-$enc-$loc: ${r:0:160} dur=$d"; fi
  done
done
r=$(MEDIA_FORCE_ENCODER=software "$D/export.sh" "$T/in clip.mp4" messaging "$T/m.mp4" 2>&1 | tail -1)
fo=$(ffprobe -v error -select_streams v:0 -show_entries stream=field_order -of csv=p=0 "$T/m.mp4" 2>/dev/null)
[[ $r == RESULT_OK* && ( -z $fo || $fo == progressive ) ]] && echo "PASS kdenlive.messaging-progressive" || echo "FAIL kdenlive.messaging-progressive: $fo"
r=$("$D/../../../scripts/optimize_video" "$T/in clip.mp4" "$T/arch.mp4" 2>&1 | tail -1)
[[ $r == *'"encoder": "libx265"'* ]] && echo "PASS kdenlive.optimize-video-software-default" || echo "FAIL kdenlive.optimize-video-software-default: ${r:0:160}"
