#!/usr/bin/env bash
# Generates the input media into the current directory (no binaries in the repo).
set -eu
"$(dirname "$0")/../_inputs/generate.sh" kdenlive-join-clips-crossfades-music .
