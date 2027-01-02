#!/usr/bin/env bash
# Run melt / ffmpeg / ffprobe / fc-list from the detected Kdenlive install, so that exports use
# the same MLT and FFmpeg build (with its hardware encoders and libass) as Kdenlive itself.
#
#   kmedia.sh melt    project.kdenlive -consumer avformat:out.mp4 ...
#   kmedia.sh ffmpeg  -i in.mp4 -c:v ... out.mp4
#   kmedia.sh ffprobe ...
#   kmedia.sh fc-list : family          # fonts that Kdenlive sees
#   kmedia.sh check                     # version, melt, encoder test, setup; prints STATUS
#
# Backends (env_detect kdenlive; override with KDENLIVE_TOOLS=flatpak|native|macapp|system):
#   flatpak -> flatpak run --command=TOOL org.kde.kdenlive
#             (the sandbox does NOT see /tmp: keep media and outputs in the project folder)
#   native  -> melt / ffmpeg / ffprobe from PATH
#   macapp  -> Kdenlive.app/Contents/MacOS/melt (and its ffmpeg if bundled), else PATH
#   snap / appimage / not found -> PATH tools (system)
#
# Output: short English lines. Errors start with "[kmedia] ERROR:", warnings with "[kmedia] WARNING:".
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"
# shellcheck source=../../../scripts/lib/config.sh
. "$PLUGIN_DIR/scripts/lib/config.sh"

APP=org.kde.kdenlive
OS=$(os_name)

msg()  { echo "[kmedia] $*" >&2; }
fail() { msg "ERROR: $1"; exit "${2:-2}"; }

# ^{[^[]* stops before "installs": only the chosen installation is read, not the last of the list
json_field() { sed -n "s/^{[^[]*\"$1\": \"\\([^\"]*\\)\".*/\\1/p" | head -n 1; }

KD_KIND=missing; KD_PATH=""; KD_VERSION=""
detect() {
  local info
  info=$("$PLUGIN_DIR/scripts/env_detect" kdenlive 2>/dev/null || echo '{"found": false}')
  if [[ $info == *'"found": true'* ]]; then
    KD_KIND=$(printf '%s' "$info" | json_field kind)
    KD_PATH=$(printf '%s' "$info" | json_field path)
    KD_VERSION=$(printf '%s' "$info" | json_field version)
  fi
  TOOLS=$(cfg KDENLIVE_TOOLS)
  if [[ -z $TOOLS ]]; then
    case $KD_KIND in flatpak|native|macapp) TOOLS=$KD_KIND ;; *) TOOLS=system ;; esac
  fi
}

# tool_cmd TOOL -> prints the command, one word per line
tool_cmd() {
  local t=$1
  case $TOOLS in
    # The Flatpak has host access but a private /tmp: share it so temp files work too.
    flatpak) printf '%s\n' flatpak run --filesystem=/tmp "--command=$t" "$APP" ;;
    macapp)
      if [[ -x $KD_PATH/Contents/MacOS/$t ]]; then printf '%s\n' "$KD_PATH/Contents/MacOS/$t"
      else printf '%s\n' "$t"; fi ;;
    *) printf '%s\n' "$t" ;;
  esac
}

tool_available() {
  local -a c=()
  read_lines c tool_cmd "$1"
  case $TOOLS in
    flatpak) flatpak run "--command=sh" "$APP" -c "command -v $1" >/dev/null 2>&1 ;;
    *) have "${c[0]}" || [[ -x ${c[0]} ]] ;;
  esac
}

# Linux + NVIDIA + Flatpak: the Flatpak needs the GL extension that matches the host driver,
# otherwise NVENC fails inside Kdenlive.
nvidia_flatpak_ok() {
  [[ $OS == linux && $TOOLS == flatpak ]] || return 0
  local drv ext
  drv=$(cat /sys/module/nvidia/version 2>/dev/null || true)
  [[ -z $drv ]] && return 0
  ext="org.freedesktop.Platform.GL.nvidia-${drv//./-}"
  if ! flatpak info "$ext" >/dev/null 2>&1; then
    msg "WARNING: NVIDIA driver $drv but the Flatpak extension $ext is missing."
    msg "         NVENC will fail inside Kdenlive. Fix: flatpak update"
    return 1
  fi
  return 0
}

warn_tmp_paths() {
  [[ $TOOLS == flatpak ]] || return 0
  local a
  for a in "$@"; do
    if [[ $a == /tmp/* || $a == *=/tmp/* || $a == *:/tmp/* ]]; then
      msg "WARNING: '$a' is under /tmp, which the Kdenlive Flatpak cannot see. Use a project path."
    fi
  done
}

cmd=${1:-}
[[ -n $cmd ]] || fail "usage: kmedia.sh melt|ffmpeg|ffprobe|fc-list|check [args...]"
shift
detect

case $cmd in
  check)
    ok=0
    echo "os: $OS"
    if [[ $KD_KIND == missing ]]; then
      echo "kdenlive: NOT INSTALLED"; ok=5
    else
      echo "kdenlive: ${KD_VERSION:-unknown} ($KD_KIND)"
      major=${KD_VERSION%%.*}
      if [[ $major =~ ^[0-9]+$ ]] && (( major < 24 )); then
        echo "version: OLD (projects are generated in the Kdenlive 26.08 / MLT 7.4x format; 24.x or newer recommended)"
        ok=1
      fi
    fi
    echo "tools: $TOOLS"
    mc=(); pre=(); venc=()
    if tool_available melt; then
      read_lines mc tool_cmd melt
      echo "melt: $("${mc[@]}" -version 2>/dev/null | head -n 1 || echo unknown)"
    else
      echo "melt: MISSING (project export needs melt)"; [[ $ok == 0 ]] && ok=1
    fi
    if tool_available ffmpeg; then echo "ffmpeg: OK"; else echo "ffmpeg: MISSING"; [[ $ok == 0 ]] && ok=1; fi
    if [[ $OS == linux && $TOOLS == flatpak && -e /sys/module/nvidia/version ]]; then
      echo "nvidia driver: $(cat /sys/module/nvidia/version)"
      if nvidia_flatpak_ok 2>/dev/null; then echo "flatpak nvidia gl extension: OK"
      else echo "flatpak nvidia gl extension: MISSING (flatpak update)"; [[ $ok == 0 ]] && ok=1; fi
    fi
    if tool_available ffmpeg; then
      # shellcheck source=../../../scripts/lib/encoders.sh
      . "$PLUGIN_DIR/scripts/lib/encoders.sh"
      read_lines ENC_FFMPEG tool_cmd ffmpeg
      if enc_pick youtube 2>/dev/null; then
        read_lines pre enc_ffmpeg_pre
        read_lines venc enc_ffmpeg_video youtube 50
        if "${ENC_FFMPEG[@]}" -nostdin -hide_banner -loglevel error "${pre[@]+"${pre[@]}"}" -f lavfi -i testsrc2=size=1280x720:rate=25 \
             -t 1 -vf "format=yuv420p$(enc_vf_suffix)" "${venc[@]}" -f null - >/dev/null 2>&1; then
          echo "encoder: $ENC_CODEC ($ENC_BACKEND) OK, 1 s test encode"
        else
          echo "encoder: $ENC_CODEC ($ENC_BACKEND) FAILED the 1 s test encode"; [[ $ok == 0 ]] && ok=1
        fi
        [[ $ENC_BACKEND == software && -z $(cfg MEDIA_FORCE_ENCODER) ]] && echo "gpu encoding: unavailable (software encoder in use)"
        for p in archive archive-av1; do
          ENC_BACKEND=""; ENC_CODEC=""
          if enc_pick "$p" 2>/dev/null; then echo "encoder $p: $ENC_CODEC ($ENC_BACKEND)"
          else echo "encoder $p: UNAVAILABLE"; fi
        done
      else
        echo "encoder: NONE WORKS"; [[ $ok == 0 ]] && ok=1
      fi
      [[ -n $(cfg MEDIA_FORCE_ENCODER) ]] && echo "encoder forced: $(cfg MEDIA_FORCE_ENCODER)"
    fi
    echo "setup: $("$PLUGIN_DIR/scripts/media-config" setup-status kdenlive)"
    st=ok; [[ $ok == 1 ]] && st=degraded; [[ $ok == 5 ]] && st=missing
    echo "STATUS $st"
    exit "$ok" ;;

  melt|ffmpeg|ffprobe|fc-list)
    if [[ $cmd == fc-list && $OS == macos ]] && ! tool_available fc-list; then exit 1; fi
    warn_tmp_paths "$@"
    [[ $cmd == fc-list ]] || nvidia_flatpak_ok || true
    read_lines c tool_cmd "$cmd"
    if [[ $TOOLS != flatpak ]] && ! have "${c[0]}" && [[ ! -x ${c[0]} ]]; then
      fail "$cmd not found (run: kmedia.sh check)" 5
    fi
    exec "${c[@]}" "$@" ;;

  *) fail "unsupported command: $cmd" ;;
esac
