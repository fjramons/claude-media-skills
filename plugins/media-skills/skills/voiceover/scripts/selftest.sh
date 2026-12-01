#!/usr/bin/env bash
# voiceover self-tests. PASS/FAIL/SKIP lines.
set -uo pipefail
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
command -v uv >/dev/null || { echo "SKIP voiceover.*: uv not installed"; exit 0; }
T=$(mktemp -d "${TMPDIR:-/tmp}/voiceover-selftest.XXXXXX"); trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf -- "${T:?}"' EXIT
export XDG_CONFIG_HOME="$T/config"
r=$(uv run --script "$D/voiceover.py" --check 2>&1 | tail -1); [[ $r == "STATUS "* ]] && echo "PASS voiceover.check" || echo "FAIL voiceover.check: $r"
r=$(uv run --script "$D/voiceover.py" --text "Hola, esto es una prueba." --language es --output "$T/es prueba.wav" 2>&1 | tail -1)
[[ $r == RESULT_OK* && -s "$T/es prueba.wav" && -s "$T/es prueba.sentences.json" ]] && echo "PASS voiceover.spanish" || echo "FAIL voiceover.spanish: ${r:0:160}"
# --remember must write to the user config, never into a read-only plugin copy
cp -R "$D/../../.." "$T/plugin copy"; chmod -R a-w "$T/plugin copy"
r=$(uv run --script "$T/plugin copy/skills/voiceover/scripts/voiceover.py" --remember en_F kokoro:af_heart 2>&1 | tail -1)
[[ -f $XDG_CONFIG_HOME/claude-media-skills/voices.json ]] && grep -q af_heart "$XDG_CONFIG_HOME/claude-media-skills/voices.json" \
  && echo "PASS voiceover.remember-writes-user-config" || echo "FAIL voiceover.remember-writes-user-config: ${r:0:160}"
