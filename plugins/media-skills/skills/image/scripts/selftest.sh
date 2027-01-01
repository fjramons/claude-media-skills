#!/usr/bin/env bash
# image self-tests: PASS/FAIL/SKIP lines. Pictures are generated; nothing is downloaded except
# Pillow (uv). Checks with a real program are skipped when it is not installed.
set -uo pipefail
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN="$(cd "$D/../../.." && pwd)"
command -v uv >/dev/null || { echo "SKIP image.*: uv not installed"; exit 0; }
T=$(mktemp -d "${TMPDIR:-/tmp}/image-selftest.XXXXXX"); trap 'rm -rf -- "${T:?}"' EXIT
export XDG_CONFIG_HOME="$T/config"
W="$T/fotos ñ, prueba"; mkdir -p "$W"
I() { "$D/image_ops.py" "$@"; }
ok() { echo "PASS image.$1"; }
ko() { echo "FAIL image.$1: ${2:0:300}"; }
rc() { local name=$1 want=$2 out got; shift 2; out=$("$@" 2>&1); got=$?; [[ $got -eq $want ]] && ok "$name" || ko "$name" "exit $got, expected $want: ${out: -200}"; }
pil() { uv run -q --no-project --with 'pillow>=11,<13' python -I - "$@"; }
sum() { cksum < "$1"; }

pil "$W" <<'P' || { ko "generate" "cannot create the test pictures"; exit 0; }
import sys
from PIL import Image, ImageCms, ImageDraw
d = sys.argv[1]
im = Image.new("RGB", (600, 400), (90, 110, 130))
dr = ImageDraw.Draw(im); dr.rectangle((0, 0, 299, 399), fill=(60, 60, 60)); dr.ellipse((350, 100, 500, 250), fill=(200, 60, 40))
ex = Image.Exif(); ex[272] = "TestCam"; ex.get_ifd(0x8825).update({1: "N", 2: (40.0, 25.0, 0.0), 3: "W", 4: (3.0, 42.0, 0.0)})
im.save(f"{d}/foto uno.jpg", quality=95, exif=ex, icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
ex = Image.Exif(); ex[274] = 6; ex[272] = "TestCam"; im.save(f"{d}/girada.jpg", quality=95, exif=ex)
im.resize((300, 200)).save(f"{d}/dos.png")
s = Image.new("RGBA", (400, 400), (0, 0, 0, 0)); ImageDraw.Draw(s).rectangle((150, 100, 249, 299), fill=(255, 0, 0, 255)); s.save(f"{d}/sujeto.png")
P
A="$W/foto uno.jpg"; before=$(sum "$A")

# --- without any program: requests are checked first
out=$(I info "$A" 2>&1); [[ $out == *'"gps": true'* && $out == *TestCam* && $out == *RESULT_OK* ]] && ok "info" || ko "info" "$out"
rc "refuse-original-as-output" 2 I edit "$A" -o "$A"
ln -s "$A" "$W/enlace.jpg"; rc "refuse-original-through-link" 2 I edit "$A" -o "$W/enlace.jpg"; rm "$W/enlace.jpg"
rc "refuse-existing-output" 3 I edit "$A" -o "$W/dos.png"
rc "refuse-missing-file" 2 I edit "$W/nada.jpg" -o "$W/x.jpg"
rc "refuse-raw-in-edit" 2 I edit "$W/a.nef" -o "$W/x.jpg"
rc "refuse-box-outside" 2 I erase "$A" -o "$W/x.jpg" --box 590,0,50,50
rc "cutout-asks-before-download" 3 env REMBG_HOME="$T/nomodel" "$D/image_ops.py" cutout "$A" -o "$W/x.png"
pil "$W/liosa.png" <<'P'
import random, sys
from PIL import Image
random.seed(1); im = Image.new("L", (60, 40)); im.putdata([random.randrange(256) for _ in range(2400)]); im.resize((600, 400), 0).convert("RGB").save(sys.argv[1])
P
out=$(I erase "$W/liosa.png" -o "$W/x.png" --box 200,100,200,200 2>&1); c=$?
[[ $c -eq 3 && $out == *"17 % of the image and has a lot of detail"* && ! -e $W/x.png ]] && ok "erase-asks-when-risky" || ko "erase-asks-when-risky" "$c $out"
echo '[["file.save", {"path": "/x"}]]' > "$T/bad.json"; cp "$A" "$T/fake.psd"
rc "psd-refuses-file-commands" 2 I psd "$T/fake.psd" -o "$T/x.psd" --ops "$T/bad.json"

out=$(I sheet "$A" "$W/sujeto.png" "$W/girada.jpg" -o "$T/hoja.jpg" 2>&1)
px=$(pil "$T/hoja.jpg" <<'P'
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGB"); r, g, b = im.getpixel((770, 40)); print("magenta" if r > 230 and g < 40 and b > 230 else f"{im.size} {r},{g},{b}")
P
)
[[ $px == magenta && $out == *'"count": 3'* ]] && ok "sheet-shows-transparency" || ko "sheet-shows-transparency" "$px $out"

# --- a program that is missing, and one that fails
FB="$T/bin"; mkdir -p "$FB"
for t in bash sh env cat sed awk grep head tail tr cut uname dirname basename seq sort mktemp python3 uv stat bwrap; do p=$(command -v "$t") && ln -sf "$p" "$FB/$t"; done
rc "missing-program" 5 env PATH="$FB" ENV_DETECT_HOME_APPS="$T/none" ENV_DETECT_APPS_DIRS="$T/none" "$D/image_ops.py" edit "$A" -o "$W/x.jpg"
if [[ -e $FB/bwrap ]]; then
  printf '#!/bin/sh\necho "GIMP 3.2.8"\nexit 1\n' > "$FB/gimp"; cp "$FB/gimp" "$FB/gimp-console"; chmod +x "$FB/gimp" "$FB/gimp-console"
  rc "failing-program" 1 env PATH="$FB" ENV_DETECT_HOME_APPS="$T/none" "$D/image_ops.py" edit "$A" -o "$W/x.jpg"
  rm "$FB/bwrap"
  rc "no-sandbox-needs-consent" 4 env PATH="$FB" ENV_DETECT_HOME_APPS="$T/none" "$D/image_ops.py" edit "$A" -o "$W/x.jpg"
elif [[ $(uname -s) == Darwin ]]; then
  # a stand-in for GIMP that tries to leave its folder
  G="$T/My Apps/GIMP.app/Contents"; mkdir -p "$G/MacOS"; echo secret > "$T/secret"
  printf '<plist><dict><key>CFBundleShortVersionString</key>\n<string>3.2.8</string></dict></plist>\n' > "$G/Info.plist"
  { echo '#!/bin/sh'; echo "s='$T/secret'"; echo "h='$HOME'"; cat <<'F'
cat "$s" >/dev/null 2>&1 && echo LEAK-read >&2
echo x 2>/dev/null > "$s.new" && echo LEAK-write >&2
ls "$h/Documents" >/dev/null 2>&1 && echo LEAK-home >&2
/usr/bin/nc -z -w 2 1.1.1.1 443 >/dev/null 2>&1 && echo LEAK-network >&2
echo SEALED-END >&2
exit 1
F
  } > "$G/MacOS/gimp"; cp "$G/MacOS/gimp" "$G/MacOS/gimp-console"; chmod +x "$G"/MacOS/*
  out=$(ENV_DETECT_APPS_DIRS="$T/My Apps" "$D/image_ops.py" edit "$A" -o "$W/x.jpg" 2>&1); c=$?
  [[ $c -eq 1 && $out == *SEALED-END* && $out != *LEAK* ]] && ok "macos-sandbox" || ko "macos-sandbox" "$c $out"
else echo "SKIP image.sandbox: bwrap not installed"; fi
# a stand-in for rembg (nothing is downloaded): keeps an ellipse; the rest of uv is the real one
mkdir -p "$T/rembg/models/isnet-general-use" "$T/fakeuv"
rc "cutout-asks-for-packages-too" 3 env REMBG_HOME="$T/rembg" "$D/image_ops.py" cutout "$A" -o "$W/x.png"
mkdir "$T/rembg/uv"; UV=$(command -v uv)
cat > "$T/fakeuv/uv" <<F
#!/bin/bash
[[ "\$*" == *cutout.py* ]] || exec "$UV" "\$@"
shift 5
exec "$UV" run -q --no-project --with 'pillow>=11,<13' python -I "$T/fake_rembg.py" "\$@"
F
cat > "$T/fake_rembg.py" <<'P'
import sys
from PIL import Image, ImageDraw
for a, b in zip(sys.argv[1::2], sys.argv[2::2]):
    im = Image.open(a).convert("RGB"); m = Image.new("L", im.size); ImageDraw.Draw(m).ellipse((350, 100, 500, 250), fill=255); im.putalpha(m); im.save(b)
P
chmod +x "$T/fakeuv/uv"; rm -f "$FB/uv"; ln -s "$T/fakeuv/uv" "$FB/uv"
out=$(env PATH="$FB" ENV_DETECT_HOME_APPS="$T/none" REMBG_HOME="$T/rembg" "$D/image_ops.py" cutout "$A" --compare -o "$W/una" 2>&1); c=$?
[[ $c -eq 0 && -s "$W/una/compare.jpg" && -s "$W/una/foto uno_rembg.png" && $out == *"nothing to compare with"* && $out != *agreement* ]] && ok "cutout-compare-one-program" || ko "cutout-compare-one-program" "$c $out"
rc "cutout-compare-needs-a-folder" 2 I cutout "$A" --compare -o "$W/x.png"
[[ ! -e $W/x.jpg && ! -e $W/x.png ]] && ok "no-output-after-failure" || ko "no-output-after-failure" "a file was left behind"

# --- real programs
found() { [[ $("$PLUGIN/scripts/env_detect" "$1") == '{"found": true'* ]]; }
r=$(I check 2>&1 | tail -1); [[ $r == "STATUS "* ]] && ok "check" || ko "check" "$r"
if found gimp; then
  out=$(I edit "$A" -o "$W/e.jpg" -o "$W/e.xcf" --crop 300,0,300,400 --resize 150x150 --exposure 0.5 --saturation 1.2 --sharpen 0.4 --strip-metadata 2>&1)
  [[ $out == *RESULT_OK* && $out == *'"size": [112, 150]'* ]] && ok "edit" || { [[ $out == *'"size": [113, 150]'* ]] && ok "edit" || ko "edit" "$out"; }
  out=$(I info "$W/e.jpg" 2>&1); [[ $out == *'"gps": false'* && $out == *'"camera": null'* && $out == *'"color_profile": true'* ]] && ok "strip-metadata" || ko "strip-metadata" "$out"
  I edit "$A" -o "$W/meta.jpg" -o "$W/meta.png" -o "$W/meta.webp" -o "$W/meta.tif" >/dev/null 2>&1
  out=$(I info "$W"/meta.* 2>&1); [[ $(grep -c '^{.*"gps": true, "camera": "TestCam", "color_profile": true' <<< "$out") -eq 4 ]] && ok "keeps-metadata-and-profile" || ko "keeps-metadata-and-profile" "$out"
  out=$(I edit "$W/girada.jpg" -o "$W/g.jpg" 2>&1; I info "$W/g.jpg"); [[ $out == *'"shown_size": [400, 600]'* && $out == *TestCam* ]] && ok "exif-rotation" || ko "exif-rotation" "$out"
  mkdir "$W/lote"; cp "$A" "$W/dos.png" "$W/lote/"; echo broken > "$W/lote/rota.jpg"
  out=$(I batch "$W/lote" -o "$W/salida" --ext webp --resize 100x100 --fit cover 2>&1); c=$?
  [[ $c -eq 1 && $out == *rota.jpg* && $out != *RESULT_OK* && -s "$W/salida/dos.webp" && -s "$W/salida/foto uno.webp" ]] && ok "batch-survives-broken-file" || ko "batch-survives-broken-file" "$c $out"
  echo '{"size":[640,360],"background":"foto uno.jpg","items":[{"image":"sujeto.png","x":400,"y":60,"h":300},{"text":"¡Ñandú & «sol»!","x":20,"y":20,"size":300,"max_w":300}]}' > "$W/spec.json"
  out=$(I compose "$W/spec.json" -o "$W/mini.png" 2>&1)
  [[ $out == *'"box": [400, 60, 150, 300]'* && $out == *'"inside": true'* ]] && ok "compose-trims-and-fits" || ko "compose-trims-and-fits" "$out"
else echo "SKIP image.edit: GIMP not installed"; fi
if found photocraft; then
  out=$(I erase "$A" -o "$W/b.png" --box 340,90,170,170 2>&1)
  out2=$(I cutout "$A" -o "$W/pc.png" --model photocraft 2>&1); [[ $? -le 1 && ( $out2 == *'"transparent": true'* || $out2 == *"no subject"* ) ]] && ok "cutout-photocraft" || ko "cutout-photocraft" "$out2"
  cp "$A" "$W/otra.jpg"
  out2=$(PATH="$T/fakeuv:$PATH" REMBG_HOME="$T/rembg" I cutout "$A" "$W/otra.jpg" --compare -o "$W/dos" 2>&1); c=$?
  [[ $c -eq 0 && -s "$W/dos/compare.jpg" && -s "$W/dos/otra_rembg.png" && $out2 == *'"columns": ["original", "rembg", "photocraft"]'* && ( $out2 == *agreement_pct* || $out2 != *_photocraft.png* ) ]] && ok "cutout-compare" || ko "cutout-compare" "$c $out2"
  out2=$(I erase "$W/liosa.png" -o "$W/l1.png" --box 200,100,60,60 2>&1 && I erase "$W/liosa.png" -o "$W/l2.png" --box 200,100,200,200 --try-anyway 2>&1)
  [[ $(grep -c RESULT_OK <<< "$out2") -eq 2 ]] && ok "erase-small-is-not-stopped" || ko "erase-small-is-not-stopped" "$out2"
  px=$(pil "$W/b.png" <<'P'
import sys
from PIL import Image
r, g, b = Image.open(sys.argv[1]).convert("RGB").getpixel((425, 175)); print("clean" if r < 130 else f"{r},{g},{b}")
P
)
  [[ $px == clean ]] && ok "erase" || ko "erase" "$px $out"
else echo "SKIP image.erase: PhotoCraft not installed"; fi
if found upscayl && [[ -e /dev/dri/renderD128 || $(uname -s) == Darwin ]]; then
  out=$(I upscale "$W/sujeto.png" -o "$W/u.png" --scale 2 --model upscayl-lite-4x 2>&1)
  [[ $out == *'"size": [800, 800], "mode": "RGBA"'* && $out == *'"transparent": true'* ]] && ok "upscale-keeps-transparency" || ko "upscale-keeps-transparency" "$out"
else echo "SKIP image.upscale: Upscayl or a GPU not available"; fi
if found darktable; then
  echo "not a raw" > "$W/falso.nef"; out=$(I develop "$W/falso.nef" -o "$W/r.jpg" 2>&1); c=$?
  if [[ $c -eq 5 && $out == *darktable-mcp* ]]; then echo "SKIP image.develop: this darktable has no darktable-mcp"
  elif [[ $c -eq 1 ]]; then ok "develop-refuses-fake-raw"; else ko "develop-refuses-fake-raw" "exit $c, expected 1: ${out: -200}"; fi
else echo "SKIP image.develop: darktable not installed"; fi
[[ $(sum "$A") == "$before" ]] && ok "original-untouched" || ko "original-untouched" "the original changed"
left=$(ls -d "${XDG_CACHE_HOME:-$HOME/.cache}"/claude-media-skills/image/job-* 2>/dev/null | wc -l); [[ $left -eq 0 ]] && ok "staging-removed" || ko "staging-removed" "$left folders left"
