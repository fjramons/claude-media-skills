#!/usr/bin/env bash
# Sandboxed Inkscape for Claude (Linux: Flatpak or bubblewrap; macOS: sandbox-exec).
#
#   ink.sh check                      # status: backend, version, profile, bridge, live instance, setup
#   ink.sh headless ARGS...           # inkscape without UI (export, --actions, --query-*)
#   ink.sh py SCRIPT.py ARGS...       # run a Python script INSIDE the sandbox (lxml + inkex)
#   ink.sh live [FILE.svg]            # open/use the dedicated "Inkscape for Claude" instance (Flatpak only)
#   ink.sh stop                       # close the dedicated instance
#   ink.sh install-bridge             # (re)install the bridge extensions into the dedicated profile
#   ink.sh actions                    # list Inkscape actions (id and description)
#   ink.sh fonts                      # font families Inkscape can use (inside its sandbox)
#   ink.sh probe                      # self-test: prove the sandbox blocks network and outside files
#
# Why this script exists: a stock Inkscape install can read the whole disk and the network.
# Here it only sees the WORKING FOLDER ($INKSCAPE_WORK, or the current directory) and the
# dedicated profile, with no network. All paths you pass must be inside the working folder.
# The user's normal Inkscape is untouched: other profile, other D-Bus name.
#
# Output: short English lines. Errors start with "[ink] ERROR:", warnings with "[ink] WARNING:".
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"
# shellcheck source=../../../scripts/lib/config.sh
. "$PLUGIN_DIR/scripts/lib/config.sh"

APP=org.inkscape.Inkscape
TAG=claude
BUS="$APP.$TAG"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
BASE="$(cfg INKSCAPE_CLAUDE_HOME "$DATA_HOME/inkscape-claude")"
PROFILE="$BASE/profile"
EXT_SRC="$SKILL_DIR/assets/extensions"
EXT_DST="$PROFILE/extensions/claude_bridge"
OS=$(os_name)

msg()  { echo "[ink] $*" >&2; }
fail() { msg "ERROR: $1"; exit "${2:-2}"; }

limitation_accepted() { [[ ",$(cfg ACCEPTED_LIMITATIONS_INKSCAPE),"  == *",$1,"* ]]; }

# ---------------------------------------------------------------- backend
# flatpak | bwrap | sandbox-exec | none     (override: INKSCAPE_BACKEND in config/env)
INK_BIN=""
pick_backend() {
  local forced; forced=$(cfg INKSCAPE_BACKEND)
  local info kind run
  info=$("$PLUGIN_DIR/scripts/env_detect" inkscape 2>/dev/null || echo '{"found": false}')
  # ^{[^[]* stops before "installs": only the chosen installation is read, not the last of the list
  kind=$(printf '%s' "$info" | sed -n 's/^{[^[]*"kind": "\([^"]*\)".*/\1/p' | head -n 1)
  run=$(printf '%s' "$info" | sed -n 's/^{[^[]*"run": "\([^"]*\)".*/\1/p' | head -n 1)
  INK_KIND=${kind:-missing}
  case $kind in
    flatpak) INK_BIN="" ;;
    macapp) INK_BIN=$run ;;
    *) INK_BIN=$run ;;
  esac
  if [[ -n $forced ]]; then BACKEND=$forced; return; fi
  case $kind in
    flatpak) BACKEND=flatpak ;;
    native|appimage) if have bwrap; then BACKEND=bwrap; else BACKEND=none; fi ;;
    snap) BACKEND=none ;;  # snap confinement cannot be narrowed to one folder from here
    macapp) BACKEND=sandbox-exec ;;
    *) BACKEND=missing ;;
  esac
}

# ---------------------------------------------------------------- working folder
deny_patterns() {
  # Built-in: folders so broad that granting them would defeat the sandbox.
  printf '%s\n' / "$HOME" /home /Users /root /tmp /var /etc /usr /opt /mnt /media /srv /Volumes
  # User additions (':'-separated, exact folders or shell globs; note that * also matches '/',
  # so /mnt/*/Sync denies any folder ending in /Sync, and /mnt/* would deny everything under /mnt)
  cfg_list INKSCAPE_DENY_WORKDIRS
}

work_dir() {
  local w pat
  w=$(abspath "${INKSCAPE_WORK:-$PWD}")
  while IFS= read -r pat; do
    [[ -z $pat ]] && continue
    pat=$(abspath "$pat")
    # shellcheck disable=SC2053  # glob match on purpose
    if [[ $w == $pat ]]; then
      msg "ERROR: working folder too broad: $w"
      msg "       Use the project folder (export INKSCAPE_WORK=/path/to/project) or copy the files into it."
      exit 2
    fi
  done < <(deny_patterns)
  mkdir -p "$w"
  printf '%s' "$w"
}

check_paths() {
  # Warn about absolute paths outside the working folder: the sandbox will not see them.
  local w="$1"; shift
  local a p
  for a in "$@"; do
    p="${a#*=}"
    if [[ $p == /* && $p != "$w"* && $p != "$PROFILE"* ]]; then
      msg "WARNING: '$p' is outside the working folder ($w); Inkscape will not see it."
    fi
  done
}

# ---------------------------------------------------------------- sandbox wrappers
# Each prints one argument per line; read them back with read_lines (bash 3.2 safe).
flatpak_args() {
  local w="$1"
  # gvfs: the Flatpak can talk to the host gvfsd (org.gtk.vfs.*), which would fetch
  # http:// on its own and bypass --unshare=network. Cut it via D-Bus, sockets and GIO.
  printf '%s\n' --nofilesystem=host "--filesystem=$w" "--filesystem=$PROFILE" \
    --unshare=network "--env=INKSCAPE_PROFILE_DIR=$PROFILE" \
    "--no-talk-name=org.gtk.vfs.*" --nofilesystem=xdg-run/gvfsd --nofilesystem=xdg-run/gvfs \
    --env=GIO_USE_VFS=local --env=GVFS_DISABLE_FUSE=1
}

bwrap_args() {
  local w="$1" d
  # Read-only view of the system, private /tmp, no network, no user data except $w and the profile.
  printf '%s\n' --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --tmpfs /run \
    --unshare-all --die-with-parent --new-session \
    --setenv GIO_USE_VFS local --setenv GVFS_DISABLE_FUSE 1 --setenv INKSCAPE_PROFILE_DIR "$PROFILE" \
    --unsetenv DBUS_SESSION_BUS_ADDRESS
  for d in /home /root /mnt /media /srv /data "$HOME"; do
    [[ -d $d ]] && printf '%s\n' --tmpfs "$d"
  done
  for d in "$HOME/.local/share/fonts" "$HOME/.fonts" "$HOME/.config/fontconfig"; do
    [[ -d $d ]] && printf '%s\n' --ro-bind "$d" "$d"
  done
  printf '%s\n' --bind "$w" "$w" --bind "$PROFILE" "$PROFILE" --setenv HOME "$PROFILE/home" --chdir "$w"
}

# Inkscape for macOS signs its Python so that only Inkscape can start it (launch constraint), and the
# system kills it when run from here. Scripts use a Python of our own with the same libraries; inkex
# itself is still read from Inkscape. It lives outside $PROFILE so that the sandbox cannot modify it.
PY_ENV="$BASE/python-1"
make_python_macos() {
  local tmp
  [[ -n $(cfg INKSCAPE_PYTHON) || -x $PY_ENV/bin/python ]] && return 0
  have uv || fail "running Python scripts with Inkscape on macOS needs uv (https://docs.astral.sh/uv/)" 5
  mkdir -p "$BASE"; tmp=$(mktemp -d "$BASE/python-tmp.XXXXXX")
  msg "preparing Python for Inkscape scripts (first use only)"
  if ! { uv venv --no-config -q --clear --python 3.12 "$tmp" &&
         uv pip install --no-config -q --python "$tmp/bin/python" lxml==6.0.2 numpy==2.2.6 cssselect==1.3.0 tinycss2==1.5.1; } >&2; then
    rm -rf "$tmp"; fail "could not prepare Python for Inkscape scripts" 1
  fi
  mv "$tmp" "$PY_ENV"
}
python_args_macos() {
  [[ -z $(cfg INKSCAPE_PYTHON) ]] || return 0
  printf '%s\n' -D "PYENV=$(cd -P "$PY_ENV" && pwd -P)" -D "PYBASE=$(cd -P "$(dirname "$(py_bin)")/.." && pwd -P)"
}

sandbox_args_macos() {
  local w="$1" app="$INK_BIN"
  [[ $app == *.app/Contents/* ]] && app="${app%%.app/Contents/*}.app"
  mkdir -p "$PROFILE/tmp" "$PROFILE/home/Library"
  [[ -e $PROFILE/home/Library/Fonts || ! -d $HOME/Library/Fonts ]] || ln -sfn "$HOME/Library/Fonts" "$PROFILE/home/Library/Fonts"
  # The kernel compares real paths (/tmp and /var are links to /private/...), so links are resolved.
  printf '%s\n' -f "$PLUGIN_DIR/scripts/lib/macos.sb" \
    -D "HOME=$(cd -P "$HOME" && pwd -P)" -D "WORK=$(cd -P "$w" && pwd -P)" \
    -D "STATE=$(cd -P "$PROFILE" && pwd -P)" -D "APP=$(resolve "$app")"
}

ensure_runnable() {
  case $BACKEND in
    flatpak|bwrap) ;;
    sandbox-exec) have sandbox-exec || fail "sandbox-exec is missing from this macOS" 5 ;;
    none)
      limitation_accepted no-sandbox || fail "no sandbox available for this Inkscape ($INK_KIND); ask the user before running it unsandboxed (limitation 'no-sandbox')." 4
      msg "WARNING: UNSANDBOXED: Inkscape can read the whole disk and the network in this run." ;;
    missing) fail "Inkscape not found (run: ink.sh check)" 5 ;;
    *) fail "unknown backend: $BACKEND" 2 ;;
  esac
}

# run_inkscape WORKDIR ARGS...  (exec)
run_inkscape() {
  local w=$1; shift
  local -a sb=()
  case $BACKEND in
    flatpak)
      read_lines sb flatpak_args "$w"
      # Unique tag per call: otherwise the call would be forwarded to the live instance.
      exec flatpak run "${sb[@]}" $APP "--app-id-tag=${TAG}cli$$" "$@" 2> >(grep -v 'xapp-gtk3-module' >&2) ;;
    bwrap)
      mkdir -p "$PROFILE/home"; read_lines sb bwrap_args "$w"
      exec bwrap "${sb[@]}" "$INK_BIN" "$@" ;;
    sandbox-exec)
      read_lines sb sandbox_args_macos "$w"
      cd "$w"
      exec sandbox-exec "${sb[@]}" env INKSCAPE_PROFILE_DIR="$PROFILE" HOME="$PROFILE/home" \
        CFFIXED_USER_HOME="$PROFILE/home" TMPDIR="$PROFILE/tmp" "$INK_BIN" "$@" ;;
    none)
      exec env INKSCAPE_PROFILE_DIR="$PROFILE" "$INK_BIN" "$@" ;;
  esac
}

# run_python WORKDIR SCRIPT ARGS...  (script read on stdin; exec)
run_python() {
  local w=$1 script=$2; shift 2
  local -a sb=() py=()
  case $BACKEND in
    flatpak)
      read_lines sb flatpak_args "$w"
      exec flatpak run "${sb[@]}" --command=python3 \
        --env=PYTHONPATH=/app/share/inkscape/extensions --env=PYTHONDONTWRITEBYTECODE=1 \
        $APP -s - "$@" < "$script" ;;
    bwrap)
      mkdir -p "$PROFILE/home"; read_lines sb bwrap_args "$w"
      exec bwrap "${sb[@]}" --setenv PYTHONPATH "$(ext_dir)" --setenv PYTHONDONTWRITEBYTECODE 1 \
        "$(py_bin)" -s - "$@" < "$script" ;;
    sandbox-exec)
      make_python_macos
      read_lines sb sandbox_args_macos "$w"; read_lines py python_args_macos
      exec < "$script"; cd "$w"  # the script is opened before moving: its path can be relative
      exec sandbox-exec "${sb[@]}" ${py[@]+"${py[@]}"} env HOME="$PROFILE/home" TMPDIR="$PROFILE/tmp" \
        PYTHONPATH="$(ext_dir):$PY_ENV/lib/python3.12/site-packages" PYTHONDONTWRITEBYTECODE=1 \
        "$(py_bin)" -s - "$@" ;;
    none)
      exec env PYTHONPATH="$(ext_dir)" PYTHONDONTWRITEBYTECODE=1 "$(py_bin)" -s - "$@" < "$script" ;;
  esac
}

ext_dir() {  # Inkscape's bundled extensions folder (inkex) for non-Flatpak installs
  local d
  for d in "$(cfg INKSCAPE_EXTENSIONS_DIR)" "${INK_BIN%/MacOS/inkscape}/Resources/share/inkscape/extensions" \
           /usr/share/inkscape/extensions /usr/local/share/inkscape/extensions; do
    [[ -n $d && -d $d ]] && { printf '%s' "$d"; return; }
  done
}
py_bin() {
  local p; p=$(cfg INKSCAPE_PYTHON)
  [[ -z $p && $INK_KIND == macapp ]] && p=$("$PY_ENV/bin/python" -I -c 'import os, sys; print(os.path.realpath(sys.executable))')  # the real file: the sandbox does not see uv's links
  printf '%s' "${p:-python3}"
}

# ---------------------------------------------------------------- live instance (Flatpak + D-Bus)
bus_active() {
  have gdbus || return 1
  gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.NameHasOwner "$BUS" 2>/dev/null | grep -q true
}

bridge_hash() { (cd "$1" 2>/dev/null && cat mcp_*.inx mcp_*.py 2>/dev/null | cksum | cut -d' ' -f1); }
bridge_current() { [[ -f $EXT_DST/mcp_inspect.py && $(bridge_hash "$EXT_SRC") == "$(bridge_hash "$EXT_DST")" ]]; }

install_bridge() {
  mkdir -p "$EXT_DST" "$PROFILE/claude-exchange"
  chmod 700 "$PROFILE/claude-exchange"
  rm -f "$EXT_DST"/mcp_*
  cp "$EXT_SRC"/mcp_*.inx "$EXT_SRC"/mcp_*.py "$EXT_SRC"/LICENSE-* "$EXT_DST"/
  chmod 644 "$EXT_DST"/*
  echo "bridge installed in $EXT_DST"
}

# ---------------------------------------------------------------- commands
cmd=${1:-check}; shift || true
case $cmd in
  check)
    pick_backend
    ok=0
    echo "os: $OS"
    if [[ $BACKEND == missing ]]; then echo "inkscape: NOT INSTALLED"; ok=5
    else
      v=$("$PLUGIN_DIR/scripts/env_detect" inkscape | sed -n 's/^{[^[]*"version": "\([^"]*\)".*/\1/p' | head -n 1)
      echo "inkscape: ${v:-unknown} ($INK_KIND)"
      case $v in 0.*|1.0*|1.1*|1.2*|1.3*) echo "version: TOO OLD (1.4 or newer required)"; ok=1 ;; esac
    fi
    case $BACKEND in
      flatpak) echo "sandbox: flatpak (no network, gvfs blocked, working folder only)" ;;
      bwrap) echo "sandbox: bubblewrap (no network, working folder only)" ;;
      sandbox-exec) echo "sandbox: sandbox-exec (no network, working folder only)" ;;
      none) echo "sandbox: NONE AVAILABLE ($INK_KIND)"; [[ $ok == 0 ]] && ok=1 ;;
    esac
    if [[ $BACKEND == flatpak ]] && have gdbus; then
      echo "live mode: available"
      if bridge_current; then echo "bridge: installed"; else echo "bridge: MISSING OR OUTDATED (ink.sh install-bridge)"; [[ $ok == 0 ]] && ok=1; fi
      if bus_active; then echo "live instance: running ($BUS)"; else echo "live instance: not running (ink.sh live)"; fi
    else
      echo "live mode: UNAVAILABLE (needs the Flatpak build and a D-Bus session; headless mode still works)"
    fi
    echo "profile: $PROFILE $( [[ -d $PROFILE ]] && echo OK || echo '(created on first use)')"
    echo "working folder: ${INKSCAPE_WORK:-$PWD}"
    echo "setup: $("$PLUGIN_DIR/scripts/media-config" setup-status inkscape)"
    st=ok; [[ $ok == 1 ]] && st=degraded; [[ $ok == 5 ]] && st=missing
    echo "STATUS $st"
    [[ $st == ok ]] ;;

  install-bridge) install_bridge ;;

  headless)
    pick_backend; ensure_runnable
    w=$(work_dir); check_paths "$w" "$@"
    run_inkscape "$w" "$@" ;;

  py)
    script=${1:?"usage: ink.sh py SCRIPT.py [args...]"}; shift
    [[ -f $script ]] || fail "not found: $script"
    pick_backend; ensure_runnable
    w=$(work_dir); check_paths "$w" "$@"
    run_python "$w" "$script" "$@" ;;

  actions)
    pick_backend; ensure_runnable
    w=$(work_dir)
    run_inkscape "$w" --action-list 2>/dev/null ;;

  live)
    pick_backend
    [[ $BACKEND == flatpak ]] || fail "live mode needs the Flatpak build of Inkscape on Linux; use headless mode instead." 4
    have gdbus || fail "live mode needs gdbus (glib2)." 4
    bridge_current || install_bridge >/dev/null
    w=$(work_dir)
    if bus_active; then
      if [[ -n ${1:-} ]]; then
        check_paths "$w" "$1"
        python3 -I "$SKILL_DIR/scripts/inklive.py" open "$1"
      fi
      echo "dedicated instance already running ($BUS) with its own working folder; to change it: ink.sh stop"
      exit 0
    fi
    [[ -n ${1:-} ]] && check_paths "$w" "$1"
    sb=(); read_lines sb flatpak_args "$w"
    mkdir -p "$BASE"
    printf '%s\n' "$w" > "$BASE/live-workdir"
    detach "$BASE/live.log" flatpak run "${sb[@]}" $APP "--app-id-tag=$TAG" ${1:+"$1"} >/dev/null
    for _ in $(seq 1 60); do bus_active && break; sleep 0.5; done
    if bus_active; then echo "LIVE_READY dedicated instance ready ($BUS), working folder: $w"
    else fail "the instance did not appear on D-Bus; see $BASE/live.log" 1; fi ;;

  stop)
    if ! bus_active; then echo "no dedicated instance running"; exit 0; fi
    gdbus call --session --timeout 5 --dest "$BUS" --object-path "/${BUS//./\/}" \
      --method org.gtk.Actions.Activate quit '[]' '{}' >/dev/null 2>&1 || true
    for _ in $(seq 1 10); do bus_active || break; sleep 0.5; done
    if bus_active; then
      echo "WAITING_FOR_USER the 'Inkscape for Claude' window is asking whether to save changes; ask the user to choose there (Close without saving / Save)."
      exit 3
    fi
    echo "dedicated instance closed" ;;

  fonts)
    pick_backend
    case $BACKEND in
      flatpak) flatpak run --command=fc-list $APP : family 2>/dev/null | tr ',' '\n' | sed 's/^ *//' | sort -u ;;
      *) if have fc-list; then fc-list : family | tr ',' '\n' | sed 's/^ *//' | sort -u
         else fail "fc-list not available: check the fonts in Inkscape's Text tool instead" 1; fi ;;
    esac ;;

  probe)
    # Self-test of the sandbox: from INSIDE it, try to read a file outside the working
    # folder and to open a TCP connection. Both must fail. Prints PROBE_OK or PROBE_FAIL.
    pick_backend; ensure_runnable
    w=$(work_dir)
    secret="$HOME/.media-skills-probe-secret"; echo probe > "$secret"
    # A real listener on the host loopback: without a sandbox the connection would succeed.
    portfile=$(mktemp "${TMPDIR:-/tmp}/inkprobe-port.XXXXXX")
    python3 -I -c 'import socket,sys,time
s=socket.socket(); s.bind(("127.0.0.1",0)); s.listen(5); open(sys.argv[1],"w").write(str(s.getsockname()[1]))
s.settimeout(15)
try:
    while True: s.accept()[0].close()
except Exception: pass' "$portfile" &
    lpid=$!
    for _ in $(seq 1 50); do [[ -s $portfile ]] && break; sleep 0.1; done
    port=$(cat "$portfile"); rm -f "$portfile"
    trap 'kill $lpid 2>/dev/null || true' EXIT
    tmp=$(mktemp "${TMPDIR:-/tmp}/inkprobe.XXXXXX")
    cat > "$tmp" <<EOF
import socket, sys
bad = []
try:
    open("$secret").read(); bad.append("read-outside")
except Exception:
    pass
try:
    socket.create_connection(("127.0.0.1", $port), timeout=2).close(); bad.append("network")
except Exception:
    pass
print("PROBE_FAIL " + ",".join(bad) if bad else "PROBE_OK")
EOF
    ( run_python "$w" "$tmp" ); rc=$?
    rm -f "$tmp" "$secret"; exit $rc ;;

  *) fail "unsupported command: $cmd" ;;
esac
