#!/usr/bin/env bash
# Launch a long job (export, normalizing many clips, transcription...) detached from the
# session, with a log and an end marker.
#
#   unattended.sh PROJECT_DIR NAME [--optimize FILE] -- COMMAND [ARGS...]
#
# Creates PROJECT_DIR/jobs/NAME/ with:
#   command  the command line
#   log      full output of the command
#   pid      PID of the job (Linux: also its process group; stop it with kill -- -$(cat pid))
#   DONE     at the end: "code=N duration_s=S end=DATE". While it does not exist, it is running.
# With --optimize, if the command succeeds, the plugin's optimize_video (long-term HEVC
# archive encode) runs afterwards on FILE.
# A previous job with the same name is kept, renamed NAME.<date>.
#
# Check it with:  cat DIR/jobs/NAME/DONE 2>/dev/null || tail -3 DIR/jobs/NAME/log
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"

msg()  { echo "[unattended] $*" >&2; }
fail() { msg "ERROR: $1"; exit "${2:-2}"; }
usage="usage: unattended.sh DIR NAME [--optimize FILE] -- CMD..."

[[ $# -ge 2 ]] || fail "$usage"
dir=$(abspath "$1")
name=$2
shift 2
[[ $name =~ ^[A-Za-z0-9._-]+$ ]] || fail "NAME may only contain letters, digits, '.', '_' and '-'"
optimize=""
while [[ $# -gt 0 && $1 != -- ]]; do
  case $1 in
    --optimize) [[ $# -ge 2 ]] || fail "$usage"; optimize=$(abspath "$2"); shift 2 ;;
    *) fail "unknown option: $1" ;;
  esac
done
[[ ${1:-} == -- ]] && shift
[[ $# -gt 0 ]] || fail "missing command after -- ($usage)"

t="$dir/jobs/$name"
if [[ -e $t/pid && ! -e $t/DONE ]] && kill -0 "$(cat "$t/pid")" 2>/dev/null; then
  fail "a job '$name' is already running (pid $(cat "$t/pid"))" 1
fi
[[ -e $t ]] && mv "$t" "$t.$(date +%Y%m%dT%H%M%S)"
mkdir -p "$t"
printf '%q ' "$@" > "$t/command"

# shellcheck disable=SC2016  # the inner script expands its own positional arguments
pid=$(detach "$t/log" bash -c '
  t=$1; opt=$2; optimizer=$3; shift 3
  start=$(date +%s)
  echo "[unattended] start $(date +%Y-%m-%dT%H:%M:%S%z): $*"
  rc=0; "$@" || rc=$?
  if [[ $rc == 0 && -n $opt ]]; then
    echo "[unattended] optimize_video $opt"
    "$optimizer" "$opt" || rc=$?
  fi
  echo "code=$rc duration_s=$(( $(date +%s) - start )) end=$(date +%Y-%m-%dT%H:%M:%S%z)" > "$t/DONE"
  echo "[unattended] finished with code $rc"
' _ "$t" "$optimize" "$PLUGIN_DIR/scripts/optimize_video" "$@")
echo "$pid" > "$t/pid"
python3 -c 'import json,sys; print("RESULT_OK " + json.dumps({"job": sys.argv[1], "pid": int(sys.argv[2])}, ensure_ascii=False))' "$t" "$pid"
