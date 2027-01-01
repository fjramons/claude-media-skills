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
# with a document, the format comes from the --output extension; --format still wins
printf 'Hola, esto es un documento.\n' > "$T/doc.md"
uv run --script "$D/voiceover.py" "$T/doc.md" --language es --output "$T/doc uno.wav" >/dev/null 2>&1
uv run --script "$D/voiceover.py" "$T/doc.md" --language es --output "$T/doc dos.wav" --format mp3 >/dev/null 2>&1
[[ -s "$T/doc uno.wav" && ! -e "$T/doc uno.mp3" && -s "$T/doc dos.mp3" && ! -e "$T/doc dos.wav" ]] \
  && echo "PASS voiceover.document-output-extension" || echo "FAIL voiceover.document-output-extension: $(ls "$T" | tr '\n' ' ')"
# --remember must write to the user config, never into a read-only plugin copy
cp -R "$D/../../.." "$T/plugin copy"; chmod -R a-w "$T/plugin copy"
r=$(uv run --script "$T/plugin copy/skills/voiceover/scripts/voiceover.py" --remember en_F kokoro:af_heart 2>&1 | tail -1)
[[ -f $XDG_CONFIG_HOME/claude-media-skills/voices.json ]] && grep -q af_heart "$XDG_CONFIG_HOME/claude-media-skills/voices.json" \
  && echo "PASS voiceover.remember-writes-user-config" || echo "FAIL voiceover.remember-writes-user-config: ${r:0:160}"
# pronunciations: respelled in the audio only, per engine, written to the user config
P="$XDG_CONFIG_HOME/claude-media-skills/pronunciations.json"
uv run --script "$T/plugin copy/skills/voiceover/scripts/voiceover.py" --remember-pronunciation es AKS A-K-S >/dev/null 2>&1
uv run --script "$D/voiceover.py" --remember-pronunciation es Kubernetes Kubernétes otherengine >/dev/null 2>&1
grep -q '"AKS": "A-K-S"' "$P" 2>/dev/null && grep -q '"otherengine": "Kubernétes"' "$P" \
  && echo "PASS voiceover.pronunciation-remember-user-config" || echo "FAIL voiceover.pronunciation-remember-user-config"
r=$(uv run --script "$D/voiceover.py" --text "El clúster AKS ejecuta Kubernetes, no AKSX." --language es --output "$T/pron.wav" 2>&1 | tail -1)
python3 - "$T/pron.sentences.json" "$r" <<'PY' && echo "PASS voiceover.pronunciation-audio-only" || echo "FAIL voiceover.pronunciation-audio-only: ${r:0:160}"
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
res = json.loads(sys.argv[2].split(" ", 1)[1])
text = " ".join(s["text"] for s in d["sentences"])
assert d["pronunciations"] == {"AKS": "A-K-S"} == res["pronunciations"], d["pronunciations"]   # other engine not applied
assert "AKS ejecuta Kubernetes" in text and "AKSX" in text and "A-K-S" not in text, text
PY
r=$(uv run --script "$D/voiceover.py" --text "El clúster AKS." --language es --no-pronunciations --output "$T/nopron.wav" 2>&1 | tail -1)
[[ $r == *'"pronunciations": {}'* ]] && echo "PASS voiceover.no-pronunciations" || echo "FAIL voiceover.no-pronunciations: ${r:0:160}"
# --install-drama: a damaged download is refused and deleted, a good one gets its name (nothing is downloaded)
XDG_CACHE_HOME="$T/nocache" python3 - "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" "$T" <<'PY' && echo "PASS voiceover.drama-download-checksum" || echo "FAIL voiceover.drama-download-checksum"
import hashlib, pathlib, subprocess, sys
sys.dont_write_bytecode = True
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/../../../scripts/lib"]
import cleanup, drama_install as d
dst = pathlib.Path(sys.argv[2]) / "model.gguf"
def curl(cmd, **k):
    pathlib.Path(cmd[cmd.index("-o") + 1]).write_bytes(b"data"); return subprocess.CompletedProcess(cmd, 0)
d.subprocess.run = curl
try: d._fetch("https://x.invalid/m", dst, "0" * 64); sys.exit("accepted")
except RuntimeError: pass
assert not dst.exists() and not dst.with_name("model.gguf.part").exists()
d._fetch("https://x.invalid/m", dst, hashlib.sha256(b"data").hexdigest()); assert dst.read_bytes() == b"data"
assert cleanup.DOWNLOADS["drama"][2] == [d.DIR]
PY
# drama: user-installed engine, tested with a fake audiocpp_cli that mimics --batch-text-file
VO=(uv run --script "$D/voiceover.py")
unset VOICEOVER_DRAMA_CLI VOICEOVER_DRAMA_MODEL
# (an empty cache: it must not find, use or download a Drama 3 installed with --install-drama)
UV_CACHE_DIR="$(uv cache dir)" XDG_CACHE_HOME="$T/nocache" "${VO[@]}" --text "Hola." --language es --voice drama:x --output "$T/d0.wav" >/dev/null 2>&1
[[ $? -eq 3 ]] && echo "PASS voiceover.drama-not-configured-exit3" || echo "FAIL voiceover.drama-not-configured-exit3"
ffmpeg -nostdin -loglevel error -f lavfi -i "sine=frequency=220:duration=1" "$T/short.wav"
ffmpeg -nostdin -loglevel error -f lavfi -i "sine=frequency=220:duration=4" "$T/ref clip.wav"
"${VO[@]}" --add-drama-voice tooshort "$T/short.wav" "Hola." >/dev/null 2>&1; rs=$?
"${VO[@]}" --add-drama-voice narr "$T/ref clip.wav" "Hola, soy la voz." >/dev/null 2>&1
DV="$XDG_CONFIG_HOME/claude-media-skills/drama-voices"
[[ $rs -eq 2 && -s $DV/narr.wav && -s $DV/narr.txt && ! -e $DV/tooshort.wav ]] \
  && echo "PASS voiceover.drama-add-voice-user-config" || echo "FAIL voiceover.drama-add-voice-user-config (rc=$rs)"
cat > "$T/fake_cli" <<'SH'
#!/usr/bin/env bash
# fake audiocpp_cli: one 1 s WAV per non-empty line of --batch-text-file, plus the manifest
printf '%s\n' "$@" > "$(dirname "$0")/fake_args.txt"
while [[ $# -gt 0 ]]; do
  case $1 in --batch-text-file) L=$2; shift 2;; --out-dir) O=$2; shift 2;; --batch-manifest-out) M=$2; shift 2;; *) shift;; esac
done
mkdir -p "$O"; n=0; reqs=""
while IFS= read -r line || [[ -n $line ]]; do
  [[ -z $line ]] && continue
  n=$((n+1)); printf '%s\n' "$line" >> "$(dirname "$0")/fake_lines.txt"
  ffmpeg -nostdin -loglevel error -y -f lavfi -i "sine=frequency=440:duration=1" -ar 44100 "$O/line_$n.wav"
  reqs="$reqs${reqs:+,}{\"id\":\"line_$n\",\"custom_schema_output\":{\"data\":{\"reached_limit\":false}},\"sample_rate\":44100}"
done < "$L"
printf '{"requests":[%s]}\n' "$reqs" > "$M"
SH
chmod +x "$T/fake_cli"; : > "$T/fake.gguf"
export VOICEOVER_DRAMA_CLI="$T/fake_cli" VOICEOVER_DRAMA_MODEL="$T/fake.gguf"
"${VO[@]}" --remember-pronunciation es Kubernetes Kubernétes drama >/dev/null 2>&1
r=$("${VO[@]}" --text "Hoy migramos el clúster de Kubernetes. Después revisamos todas las copias. Al final comprobamos que todo responde." --language es \
    --voice drama:narr --output "$T/drama.wav" 2>&1 | tail -1)
python3 - "$T" "$r" <<'PY' && echo "PASS voiceover.drama-batch-reference-pronunciation" || echo "FAIL voiceover.drama-batch-reference-pronunciation: ${r:0:160}"
import json, sys
T, r = sys.argv[1], sys.argv[2]
args = open(f"{T}/fake_args.txt", encoding="utf-8").read().split("\n")
lines = open(f"{T}/fake_lines.txt", encoding="utf-8").read().split("\n")
d = json.load(open(f"{T}/drama.sentences.json", encoding="utf-8"))
assert r.startswith("RESULT_OK") and json.loads(r[10:])["voice"] == "drama:narr", r
assert args[args.index("--voice-ref") + 1].endswith("drama-voices/narr.wav"), args
assert "reference_text=Hola, soy la voz." in args and "fish_drama3" in args, args
assert lines[0] == "Hoy migramos el clúster de Kubernétes." and len([x for x in lines if x]) == 3, lines   # respelled for drama
assert [s["text"] for s in d["sentences"]][0] == "Hoy migramos el clúster de Kubernetes.", d                # original kept
assert d["pronunciations"] == {"Kubernetes": "Kubernétes"} and d["duration"] > 3, d
PY
"${VO[@]}" --text "Hola." --language es --voice drama:nobody --output "$T/d1.wav" >/dev/null 2>&1
[[ $? -eq 2 ]] && echo "PASS voiceover.drama-unknown-voice-exit2" || echo "FAIL voiceover.drama-unknown-voice-exit2"
unset VOICEOVER_DRAMA_CLI VOICEOVER_DRAMA_MODEL
# piper-tts >= 1.9 renamed the module: no DeprecationWarning about 'import piper'
r=$(uv run --script "$D/voiceover.py" --check 2>&1)
[[ $r != *"DeprecationWarning"*piper* ]] && echo "PASS voiceover.no-piper-deprecation" || echo "FAIL voiceover.no-piper-deprecation"
