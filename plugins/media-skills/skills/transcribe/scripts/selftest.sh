#!/usr/bin/env bash
# transcribe self-tests: round trip voiceover -> transcribe -> wer. PASS/FAIL/SKIP lines.
set -uo pipefail
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
V="$D/../../voiceover/scripts/voiceover.py"
command -v uv >/dev/null || { echo "SKIP transcribe.*: uv not installed"; exit 0; }
T=$(mktemp -d "${TMPDIR:-/tmp}/transcribe-selftest.XXXXXX"); trap 'rm -rf -- "${T:?}"' EXIT
export XDG_CONFIG_HOME="$T/config"
r=$(uv run --script "$D/transcribe.py" --check 2>&1 | tail -1); [[ $r == "STATUS "* ]] && echo "PASS transcribe.check" || echo "FAIL transcribe.check: $r"
if ! uv run --script "$D/transcribe.py" --check 2>/dev/null | grep -qE '^model [^:]+: downloaded'; then
  echo "SKIP transcribe.roundtrip: default model not downloaded (would download ~1.6 GB)"; exit 0; fi
uv run --script "$V" --text "Esta es una prueba de transcripción con diez palabras en total." --language es --output "$T/ref.wav" >/dev/null 2>&1
r=$(uv run --script "$D/transcribe.py" "$T/ref.wav" --language es 2>&1 | tail -1)
[[ $r == RESULT_OK* ]] && echo "PASS transcribe.run" || { echo "FAIL transcribe.run: ${r:0:160}"; exit 0; }
w=$(python3 "$D/wer.py" "$T/ref.sentences.json" "$T/ref.json" 2>&1 | grep -Eo '[0-9]+([.,][0-9]+)?' | head -1)
awk -v w="${w:-100}" 'BEGIN{exit !(w+0 <= 15)}' && echo "PASS transcribe.wer<=15% ($w)" || echo "FAIL transcribe.wer: $w"
