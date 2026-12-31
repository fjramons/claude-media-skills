#!/usr/bin/env bash
# Generates the input sounds into the current directory (no binaries in the repo).
set -eu
"$(dirname "$0")/../_inputs/sounds.sh" interview .
