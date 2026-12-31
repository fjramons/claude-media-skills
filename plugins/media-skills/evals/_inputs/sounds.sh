#!/usr/bin/env bash
# Generate the sounds of the audio eval cases (they are not committed to the repo).
#   sounds.sh interview|video|song DEST     needs ffmpeg, and voiceover's Piper voice for real speech
set -euo pipefail
[[ $# -eq 2 ]] || { echo "usage: sounds.sh interview|video|song DEST" >&2; exit 2; }
D="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; out=$2
T=$(mktemp -d "${TMPDIR:-/tmp}/sounds.XXXXXX"); trap 'rm -rf -- "${T:?}"' EXIT
F() { ffmpeg -nostdin -hide_banner -loglevel error -y "$@"; }
uv run -q --script "$D/../skills/voiceover/scripts/voiceover.py" --language es --output "$T/v.wav" \
  --text "Gracias por invitarme. Empecé a hacer pan en casa hace diez años, casi por casualidad. Lo más difícil no es la receta, sino la paciencia: la masa tiene su propio ritmo." >/dev/null 2>&1
case $1 in
  interview) F -i "$T/v.wav" -f lavfi -i "anoisesrc=a=0.03:c=white:r=48000" -filter_complex "[0]volume=-16dB[v];[1]volume=-14dB[n];[v][n]amix=2:duration=first:normalize=0" "$out/entrevista.wav" ;;
  video) F -f lavfi -i "testsrc2=size=640x360:rate=25" -i "$T/v.wav" -af "volume=-20dB" -shortest -c:v libx264 -crf 30 -pix_fmt yuv420p -c:a aac "$out/charla.mp4" ;;
  song) F -i "$T/v.wav" -f lavfi -i "aevalsrc='0.1*sin(2*PI*220*t)+0.1*sin(2*PI*277.2*t)+0.1*sin(2*PI*329.6*t)+0.2*sin(2*PI*55*t)*exp(-6*mod(t,0.5))':s=48000" -filter_complex "[0][1]amix=2:duration=first:normalize=0" "$out/cancion.wav" ;;
  *) echo "unknown case: $1" >&2; exit 2 ;;
esac
