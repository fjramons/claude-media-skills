#!/usr/bin/env bash
# Privacy scan before publishing: personal paths, names, host names and file metadata.
#   tests/privacy_scan.sh [EXTRA_PATTERN...]
# Extra patterns (your user name, real name, e-mail, host name) are passed on the command line so
# they never have to be written into the repository. Exit 1 if anything is found.
# Can also scan an installed copy: PRIVACY_SCAN_ROOT=/path/to/copy tests/privacy_scan.sh
set -uo pipefail
ROOT="${PRIVACY_SCAN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$ROOT" || exit 2
found=0
pats=(-e '/home/[a-z]' -e '/Users/[a-z]' -e '/data/' -e 'Dropbox' -e 'bash_aliases' -e '~/\.claude/skills'
      -e "$(whoami)" -e "$(hostname)")
for p in "$@"; do pats+=(-e "$p"); done
excl=(--exclude-dir=.git --exclude-dir=validation --exclude-dir=results --exclude=privacy_scan.sh)
# 1) text files
if grep -rIn "${excl[@]}" "${pats[@]}" . ; then found=1; fi
# 2) binary files: printable strings
while IFS= read -r -d '' f; do
  if strings -n 6 "$f" | grep -n "${pats[@]}" >/dev/null; then echo "BINARY $f"; strings -n 6 "$f" | grep "${pats[@]}" | head -3; found=1; fi
done < <(find . -path ./.git -prune -o -type f -print0 | xargs -0 grep -IL . 2>/dev/null | tr '\n' '\0')
# 3) metadata: exiftool if present; SVG absolute-path attributes always
if command -v exiftool >/dev/null; then
  if exiftool -r -q -a -G1 -ext png -ext jpg -ext svg -ext pdf . 2>/dev/null | grep -iE "$(printf '%s|' "$(whoami)" "$(hostname)" '/home/' '/Users/')"'x^' ; then found=1; fi
else
  echo "NOTE exiftool not installed: binary metadata checked with strings only"
fi
while IFS= read -r -d '' f; do
  if grep -nE '(sodipodi:docname|export-filename|absref)=' "$f"; then echo "SVG-METADATA $f"; found=1; fi
done < <(find . -path ./.git -prune -o -name '*.svg' -type f -print0)
# 4) secrets
if command -v gitleaks >/dev/null; then gitleaks detect --no-git --source . --no-banner --redact || found=1
else echo "NOTE gitleaks not installed: secret scan skipped"; fi
[[ $found == 0 ]] && echo "PRIVACY_SCAN_OK" || { echo "PRIVACY_SCAN_FOUND_ISSUES"; exit 1; }
