#!/usr/bin/env bash
# Generates paisaje.mp4, camara.mp4 and musica.wav with ffmpeg through the shared input
# generator, in a temporary folder, and keeps only those three in the case folder.
set -eu
GEN="$(cd "$(dirname "$0")/../_inputs" && pwd)/generate.sh"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/voiceover-inputs.XXXXXX")"
trap 'rm -rf -- "${TMP:?}"' EXIT
(cd "$TMP" && "$GEN" kdenlive-vertical-short-with-title . && "$GEN" kdenlive-join-clips-crossfades-music .)
for f in paisaje.mp4 camara.mp4 musica.wav; do
  [ -f "$TMP/$f" ] || { echo "[place-files] ERROR: $f was not generated" >&2; exit 1; }
  mv -- "$TMP/$f" .
done
