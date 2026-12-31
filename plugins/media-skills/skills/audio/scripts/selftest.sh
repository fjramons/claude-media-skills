#!/usr/bin/env bash
# audio self-tests: PASS/FAIL/SKIP lines. Sounds are generated; nothing is downloaded. The checks
# of DeepFilterNet and Demucs with a real voice run only if they are already installed.
set -uo pipefail
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
command -v ffmpeg >/dev/null || { echo "SKIP audio.*: ffmpeg not installed"; exit 0; }
T=$(mktemp -d "${TMPDIR:-/tmp}/audio-selftest.XXXXXX"); trap 'rm -rf -- "${T:?}"' EXIT
export XDG_CONFIG_HOME="$T/config"
W="$T/grabación ñ, uno"; mkdir -p "$W"
A() { python3 "$D/audio_ops.py" "$@"; }
G() { ffmpeg -nostdin -loglevel error -y "$@"; }
ok() { echo "PASS audio.$1"; }
ko() { echo "FAIL audio.$1: ${2:0:300}"; }
rc() { local name=$1 want=$2 out got; shift 2; out=$("$@" 2>&1); got=$?; [[ $got -eq $want ]] && ok "$name" || ko "$name" "exit $got, expected $want: ${out: -200}"; }
j() { python3 -c 'import json,sys
d=json.loads([l for l in sys.stdin.read().splitlines() if l.startswith("RESULT_OK ")][-1][10:]); sys.exit(0 if eval(sys.argv[1]) else 1)' "$1" 2>/dev/null; }
sum() { cksum < "$1"; }

# bursts of a tone (as speech with pauses) over steady hiss; a loud one-sided one; music; a video
G -f lavfi -i "aevalsrc='0.2*sin(2*PI*300*t)*lt(mod(t,1),0.6)':s=48000:d=8" -f lavfi -i "anoisesrc=a=0.02:c=white:r=48000:d=8" -filter_complex "[0][1]amix=2:normalize=0" "$W/voz.wav"
G -f lavfi -i "aevalsrc='0.05*sin(2*PI*300*t)|0':s=48000:d=5" "$W/lado.wav"
G -f lavfi -i "sine=f=220:d=3" "$W/musica.wav"
G -f lavfi -i "testsrc2=size=160x120:rate=25:d=8" -i "$W/voz.wav" -c:v mpeg4 -c:a aac "$W/video.mp4"
V="$W/voz.wav"; before=$(sum "$V")

r=$(A check | tail -1); [[ $r == "STATUS "* ]] && ok "check" || ko "check" "$r"
out=$(A analyze "$V" "$W/lado.wav" 2>&1); j 'len(d["files"])==2 and any("--mono left" in x for x in d["files"][1]["advice"]) and abs(d["files"][0]["duration"]-8)<.1' <<< "$out" && ok "analyze" || ko "analyze" "$out"
rc "refuse-original-as-output" 2 A master "$V" -o "$V"
rc "refuse-existing-output" 3 A master "$V" -o "$W/lado.wav"
echo "no soy un audio" > "$W/falso.wav"; rc "refuse-not-audio" 2 A master "$W/falso.wav" -o "$W/x.wav"
rc "refuse-video-output-from-audio" 2 A master "$V" -o "$W/x.mp4"
rc "clean-asks-before-download" 3 env XDG_DATA_HOME="$T/none" python3 "$D/audio_ops.py" clean "$V" -o "$W/x.wav"
if command -v uv >/dev/null; then rc "separate-asks-before-download" 3 env XDG_CACHE_HOME="$T/none" python3 "$D/audio_ops.py" separate "$V" -o "$W/sep"; fi
[[ ! -e $W/x.wav && ! -e $W/x.mp4 && ! -e $W/sep ]] && ok "no-output-after-refusal" || ko "no-output-after-refusal" "$(ls "$W")"

out=$(A master "$V" -o "$W/m.mp3" --target streaming 2>&1); j 'abs(d["after"]["lufs"]+14)<=1 and d["after"]["true_peak"]<=-0.8' <<< "$out" && ok "master-target" || ko "master-target" "$out"
out=$(A clean "$V" -o "$W/c.wav" --engine ffmpeg 2>&1); j 'd["noise_after"] < d["noise_before"]-5 and abs(d["voice_after"]-d["voice_before"])<3' <<< "$out" && ok "clean-ffmpeg-hiss" || ko "clean-ffmpeg-hiss" "$out"
printf '#!/bin/sh\nexit 1\n' > "$T/broken"; chmod +x "$T/broken"
out=$(AUDIO_DEEP_FILTER="$T/broken" A clean "$V" -o "$W/f.wav" 2>&1); j 'd["engine"]=="ffmpeg"' <<< "$out" && [[ $out == *"WARNING: DeepFilterNet failed"* ]] && ok "clean-falls-back-and-says-so" || ko "clean-falls-back-and-says-so" "$out"
out=$(A master "$W/video.mp4" -o "$W/v.mp4" 2>&1)
pic() { ffmpeg -nostdin -loglevel error -i "$1" -map 0:v -c copy -f md5 -; }
[[ $(pic "$W/video.mp4") == "$(pic "$W/v.mp4")" ]] && ok "video-picture-untouched" || ko "video-picture-untouched" "$out"
out=$(A mix --voice "$V" --music "$W/musica.wav" -o "$W/mix.m4a" --intro 1 --outro 2 2>&1); j 'd["duration"]==11 and abs(d["after"]["lufs"]+16)<=1' <<< "$out" && ok "mix-loops-music" || ko "mix-loops-music" "$out"
# timing: the first burst must start at the same moment after cleaning (editing depends on it)
on() { ffmpeg -nostdin -hide_banner -i "$1" -af "lowpass=600,silencedetect=n=-25dB:d=0.2" -f null - 2>&1 | grep -m1 -Eo 'silence_start: [0-9.]+' | cut -d' ' -f2; }
awk -v a="$(on "$V")" -v b="$(on "$W/c.wav")" 'BEGIN{d=a-b; exit !(a!="" && b!="" && d<0.01 && d>-0.01)}' && ok "clean-keeps-timing" || ko "clean-keeps-timing" "$(on "$V") $(on "$W/c.wav")"
if A check | grep -q '^DeepFilterNet.*: /'; then
  out=$(A clean "$V" -o "$W/d.wav" 2>&1); j 'd["engine"]=="deepfilter" and d["noise_after"] < d["noise_before"]-10' <<< "$out" && ok "clean-deepfilter" || ko "clean-deepfilter" "$out"
else echo "SKIP audio.clean-deepfilter: not downloaded"; fi
if A check | grep -q '^Demucs.*: downloaded'; then
  out=$(A separate "$W/musica.wav" -o "$W/sep" 2>&1); j '[x["stem"] for x in d["outputs"]]==["voice","music"] and d["outputs"][0]["lufs"] < d["outputs"][1]["lufs"]-10' <<< "$out" && ok "separate" || ko "separate" "$out"
else echo "SKIP audio.separate: Demucs not downloaded"; fi
# a stand-in for Demucs in an empty cache: nothing is downloaded
mkdir -p "$T/uvbin"; cat > "$T/uvbin/uv" <<'F'
#!/bin/bash
while [[ $# -gt 1 ]]; do [[ $1 == -o ]] && o=$2; shift; done
[[ $UV_CACHE_DIR == */claude-media-skills/demucs/uv ]] || exit 9
mkdir -p "$UV_CACHE_DIR" "$o/htdemucs/in"; head -c 3000000 /dev/zero > "$UV_CACHE_DIR/torch"
cp "$1" "$o/htdemucs/in/vocals.wav"; cp "$1" "$o/htdemucs/in/no_vocals.wav"
F
chmod +x "$T/uvbin/uv"
S() { env PATH="$T/uvbin:$PATH" XDG_CACHE_HOME="$T/cache" python3 "$D/audio_ops.py" separate "$W/musica.wav" "$@"; }
C() { env XDG_CACHE_HOME="$T/cache" "$D/../../../scripts/media-cleanup" "$@"; }
mkdir -p "$T/cache/claude-media-skills/demucs"; touch "$T/cache/claude-media-skills/demucs/ready"
rc "separate-asks-with-packages-elsewhere" 3 S -o "$W/s0"
out=$(S -o "$W/s1" --install 2>&1); j 'd["cleanup"]["id"]=="demucs" and d["cleanup"]["mb"]==3' <<< "$out" && ok "separate-offers-cleanup" || ko "separate-offers-cleanup" "$out"
[[ -z $(ls -A "$T/cache/claude-media-skills/audio") ]] && ok "no-working-files-left" || ko "no-working-files-left" "$(ls -A "$T/cache/claude-media-skills/audio")"
C keep demucs >/dev/null; out=$(S -o "$W/s2" 2>&1); j '"cleanup" not in d' <<< "$out" && ok "separate-respects-keep" || ko "separate-respects-keep" "$out"
C remove demucs >/dev/null; [[ ! -e "$T/cache/claude-media-skills/demucs" && -s "$W/s1/musica_voice.wav" ]] && ok "demucs-removed-results-kept" || ko "demucs-removed-results-kept" ""
mkdir -p "$T/fakebin"; printf '#!/bin/sh\necho "cannot open a socket" >&2\nexit 1\n' > "$T/fakebin/ffprobe"; chmod +x "$T/fakebin/ffprobe"
out=$(PATH="$T/fakebin:$PATH" A analyze "$V" 2>&1); c=$?
[[ $c -eq 1 && $out == *"could not run"*"cannot open a socket"* && $out != *"no sound"* ]] && ok "ffprobe-that-cannot-start" || ko "ffprobe-that-cannot-start" "exit $c: $out"
[[ $(sum "$V") == "$before" ]] && ok "original-untouched" || ko "original-untouched" "the original changed"
