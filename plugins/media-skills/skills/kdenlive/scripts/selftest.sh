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
# A project, with its size written in both orders (the long side decides the size of the draft)
for o in 'width="1280" height="720"' 'height="720" width="1280"'; do
  printf '<mlt><profile %s frame_rate_num="30" frame_rate_den="1" progressive="1" sample_aspect_num="1" sample_aspect_den="1" display_aspect_num="16" display_aspect_den="9" colorspace="709"/><producer id="a" in="0" out="29"><property name="resource">%s</property></producer></mlt>\n' "$o" "$T/in clip.mp4" > "$T/project.mlt"
  r=$("$D/export.sh" "$T/project.mlt" draft "$T/p-${o%%=*}.mp4" 2>&1 | tail -1)
  s=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$T/p-${o%%=*}.mp4" 2>/dev/null)
  [[ $r == RESULT_OK* && $s == 640,360* ]] && echo "PASS kdenlive.export-project-${o%%=*}-first" || echo "FAIL kdenlive.export-project-${o%%=*}-first: $s ${r:0:200}"
done
r=$("$D/../../../scripts/optimize_video" "$T/in clip.mp4" "$T/arch.mp4" 2>&1 | tail -1)
[[ $r == *'"encoder": "libx265"'* ]] && echo "PASS kdenlive.optimize-video-software-default" || echo "FAIL kdenlive.optimize-video-software-default: ${r:0:160}"

# ---- remove_background: generated video, nothing is downloaded. The model is replaced by a fake `uv`
B="$T/fondo ñ, uno"; mkdir -p "$B" "$T/bin" "$T/cache/claude-media-skills/rvm/uv"
G() { ffmpeg -nostdin -loglevel error -y "$@"; }
bg() { env XDG_CACHE_HOME="$T/cache" python3 "$D/remove_background.py" "$@" 2>&1; }
t() { if [[ $2 == 0 ]]; then echo "PASS kdenlive.bg-$1"; else echo "FAIL kdenlive.bg-$1: ${3: -260}"; fi; }
res() { python3 -c 'import json,sys
d=json.loads([l for l in sys.stdin.read().splitlines() if l.startswith("RESULT_OK ")][-1][10:]); sys.exit(0 if eval(sys.argv[1]) else 1)' "$1" 2>/dev/null; }
rgba() { ffmpeg -v error -i "$1" -vf "select='eq(n,20)',scale=in_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,format=gbrap,crop=2:2:$2:$3,format=rgba" -frames:v 1 -f rawvideo - | od -An -tu1 -N4 | tr -s ' '; }
near() { python3 -c 'import sys; a=list(map(int,sys.argv[1].split())); w=list(map(int,sys.argv[2].split())); sys.exit(0 if a and all(abs(x-y)<=int(sys.argv[3]) for x,y in zip(a,w)) else 1)' "$1" "$2" "${3:-8}"; }
person() { G -f lavfi -i "$1" -f lavfi -i "color=0xc68a6e:s=200x240:r=30" -f lavfi -i "sine=f=440:r=48000" -filter_complex "[0]format=yuv444p[b];[b][1]overlay=x=220:y=120,scale=out_color_matrix=bt709,format=yuv420p" -t 2 -colorspace bt709 -c:v libx264 -crf 14 -c:a aac "$2"; }
person "gradients=s=640x360:r=30:c0=0x1f9a35:c1=0x35c552:speed=0.00001" "$B/verde.mp4"
person "color=0x1c3fc4:s=640x360:r=30" "$B/azul.mp4"
person "gradients=s=640x360:r=30:c0=0x59513a:c1=0xb8b096:speed=0.00001" "$B/pared.mp4"
before=$(cksum < "$B/verde.mp4")
r=$(bg analyze "$B/verde.mp4"); res 'd["method"]=="screen" and d["screen"]["screen"]=="green"' <<< "$r"; t green-found $? "$r"
r=$(bg analyze "$B/azul.mp4"); res 'd["method"]=="screen" and d["screen"]["screen"]=="blue"' <<< "$r"; t blue-found $? "$r"
r=$(bg analyze "$B/pared.mp4"); res 'd["method"]=="ai"' <<< "$r"; t wall-is-not-a-screen $? "$r"
r=$(bg run "$B/pared.mp4" -o "$B/p.mkv"); c=$?; [[ $c == 3 && $r == *"15 MB"* && $r == *"GPL-3.0"* && ! -e $B/p.mkv ]]; t asks-before-download $? "exit $c $r"
r=$(bg run "$B/verde.mp4" -o "$B/v.mkv"); res 'd["transparent"] and d["frames"]==60 and d["sound"]=="aac"' <<< "$r" && near "$(rgba "$B/v.mkv" 20 20 | cut -d' ' -f5)" 0 2 && near "$(rgba "$B/v.mkv" 300 200)" "198 138 110 255"; t transparent $? "$(rgba "$B/v.mkv" 20 20) / $(rgba "$B/v.mkv" 300 200) $r"
snd() { ffmpeg -v error -i "$1" -map 0:a -c copy -f md5 -; }
[[ $(snd "$B/v.mkv") == "$(snd "$B/verde.mp4")" ]]; t same-sound $? ""
r=$(bg run "$B/verde.mp4" -o "$B/v.mov"); res 'd["encoder"]=="prores_ks" and d["frames"]==60' <<< "$r"; t prores $? "$r"
r=$(bg run "$B/verde.mp4" -o "$B/v.mp4" --background "#1E3A5F"); near "$(rgba "$B/v.mp4" 20 20)" "30 58 95 255" && near "$(rgba "$B/v.mp4" 300 200)" "198 138 110 255"; t colour-behind $? "$(rgba "$B/v.mp4" 20 20) $r"
G -f lavfi -i "color=0xe0b040:s=300x500" -frames:v 1 "$B/playa.png"; G -f lavfi -i "color=0x406080:s=320x180:r=25:d=0.5" -c:v libx264 -pix_fmt yuv420p "$B/corto.mp4"
r=$(bg run "$B/verde.mp4" -o "$B/i.mp4" --background "$B/playa.png"); near "$(rgba "$B/i.mp4" 20 20)" "224 176 64 255" && res 'd["frames"]==60' <<< "$r"; t image-behind $? "$r"
r=$(bg run "$B/verde.mp4" -o "$B/c.mp4" --background "$B/corto.mp4"); res 'd["frames"]==60' <<< "$r"; t short-video-behind-repeats $? "$r"
bg run "$B/verde.mp4" -o "$B/verde.mp4" --background "#000000" >/dev/null; c1=$?; bg run "$B/verde.mp4" -o "$B/v.mkv" >/dev/null; c2=$?
[[ $c1 == 2 && $c2 == 3 && $(cksum < "$B/verde.mp4") == "$before" ]]; t original-and-results-safe $? "exits $c1 $c2"
bg run "$B/verde.mp4" -o "$B/x.mp4" >/dev/null; c1=$?; bg run "$B/verde.mp4" -o "$B/x.mp4" --background "red:s=9x9" >/dev/null; c2=$?; [[ $c1 == 2 && $c2 == 2 ]]; t wrong-options $? "exits $c1 $c2"
G -i "$B/pared.mp4" -vf setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc -c:v libx265 -x265-params log-level=error -an "$B/hdr.mp4"; r=$(bg run "$B/hdr.mp4" -o "$B/h.mkv"); [[ $? == 3 && $r == *--sdr* ]]; t hdr-needs-a-copy $? "$r"
mkdir -p "$T/blocked"; printf '#!/bin/sh\necho "cannot create socket" >&2; exit 1\n' > "$T/blocked/flatpak"; chmod +x "$T/blocked/flatpak"
r=$(PATH="$T/blocked:$PATH" KDENLIVE_TOOLS=flatpak bg analyze "$B/verde.mp4"); [[ $? == 5 && $r == *"ffprobe does not start"* ]]; t blocked-tools-are-not-a-bad-video $? "$r"
echo text > "$B/roto.mp4"; r=$(bg analyze "$B/roto.mp4"); [[ $? == 2 && $r == *"no video found"* ]]; t bad-video $? "$r"
# the chain of the model, with a stand-in that keeps the centre; upright phone video without sound
cat > "$T/bin/uv" <<'PY'
#!/usr/bin/env python3
import json, os, sys
w, h, ratio, skip = int(sys.argv[6]), int(sys.argv[7]), float(sys.argv[8]), int(sys.argv[9])
print(f"{w}x{h} {max(w, h) * ratio:.0f}", file=open(os.environ["FAKE_LOG"], "a"))
if os.environ.get("FAKE_FAIL"): sys.exit("boom")
n = 0
while len(f := sys.stdin.buffer.read(w * h * 3)) == w * h * 3:
    n += 1
    if n <= skip: continue
    o = bytearray(w * h * 4)
    for c in range(3): o[c::4] = f[c::3]
    o[3::4] = (b"\0" * (w // 4) + b"\xff" * (w - w // 4)) * h
    sys.stdout.buffer.write(o)
print("MATTE " + json.dumps({"frames": n - skip, "coverage": .5}), file=sys.stderr)
PY
chmod +x "$T/bin/uv"; echo x > "$T/cache/claude-media-skills/rvm/rvm_mobilenetv3_fp32.onnx"
fake() { env PATH="$T/bin:$PATH" FAKE_LOG="$T/log" XDG_CACHE_HOME="$T/cache" python3 "$D/remove_background.py" "$@" 2>&1; }
G -display_rotation 90 -i "$B/pared.mp4" -c copy -an "$B/movil.mp4"
r=$(fake run "$B/movil.mp4" -o "$B/m.mkv"); res 'd["method"]=="ai" and d["frames"]==60 and d["sound"] is None' <<< "$r" && [[ $(cat "$T/log") == "360x640 240" ]]; t model-upright-and-silent $? "$(cat "$T/log") $r"
r=$(env FAKE_FAIL=1 PATH="$T/bin:$PATH" FAKE_LOG="$T/log" XDG_CACHE_HOME="$T/cache" python3 "$D/remove_background.py" run "$B/pared.mp4" -o "$B/f.mkv" 2>&1); c=$?
[[ $c == 1 && $r == *boom* && -z $(find "$B" -name '.*part*') && ! -e $B/f.mkv && -z $(ls -A "$T/cache/claude-media-skills/kdenlive") ]]; t failure-leaves-nothing $? "exit $c $r"
# samples go where something happens: a short burst at 9 s beats a slow drift before it
G -f lavfi -i "gradients=s=640x360:r=30:c0=0x59513a:c1=0xb8b096:speed=0.02" -f lavfi -i "color=0xc68a6e:s=300x300:r=30" -filter_complex "[0][1]overlay=x=300:y=60:enable='gte(t,9)'" -t 12 -c:v libx264 -pix_fmt yuv420p "$B/mano.mp4"
r=$(bg analyze "$B/mano.mp4"); res 'any(x<=9<=x+3 for x in d["most_movement_at"])' <<< "$r"; t samples-catch-a-burst $? "$r"
r=$(fake preview "$B/pared.mp4" -o "$B/muestra" --seconds 1 --at 0.5); res 'd["columns"]==["original","standard","close"] and d["samples_at"]==[0.5]' <<< "$r" && [[ $(ffprobe -v error -show_entries stream=width,height -of csv=p=0 "$B/muestra/pared_background_preview.mp4") == 2880,540 && -s $B/muestra/pared_background_preview.jpg ]]; t sample-side-by-side $? "$r"
# a download that is not the expected file is thrown away
rm -rf "$T/cache/claude-media-skills/rvm"; echo bad > "$T/rvm_mobilenetv3_fp32.onnx"
r=$(XDG_CACHE_HOME="$T/cache" python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import remove_background as b; b.URL="file://"+sys.argv[2]+"/"; b.model("light", True)' "$D" "$T" 2>&1); c=$?
[[ $c == 1 && $r == *checksum* && -z $(find "$T/cache/claude-media-skills/rvm" -type f) ]]; t checksum $? "exit $c $r"
mkdir -p "$T/cache/claude-media-skills/rvm/uv"; head -c 20000 /dev/zero > "$T/cache/claude-media-skills/rvm/m.onnx"
r=$(XDG_CACHE_HOME="$T/cache" "$D/../../../scripts/media-cleanup" list; XDG_CACHE_HOME="$T/cache" "$D/../../../scripts/media-cleanup" remove rvm); [[ $r == *"Robust Video Matting"* && ! -e $T/cache/claude-media-skills/rvm ]]; t cleanup $? "$r"
