#!/usr/bin/env bash
# Generates the input pictures into the current directory (no binaries in the repo).
set -eu
"$(dirname "$0")/../_inputs/pictures.sh" thumbnail .
