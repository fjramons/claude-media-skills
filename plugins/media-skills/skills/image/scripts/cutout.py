#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#   "rembg[cpu]>=2.0.70,<2.1",
#   "numba>=0.61",
#   "pillow>=11,<13",
# ]
# ///
"""Remove the background with rembg (helper of `image_ops.py cutout`, which adds the checks).

  cutout.py MODEL IN OUT [IN OUT ...]
Runs on the CPU (about 1 s per photo). Models are kept in $REMBG_HOME / $U2NET_HOME.
"""
import sys

from PIL import Image, ImageOps
from rembg import new_session, remove


def main(argv):
    if len(argv) < 3 or len(argv) % 2 == 0:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    session = new_session(argv[0], providers=["CPUExecutionProvider"])
    for src, dst in zip(argv[1::2], argv[2::2]):
        with Image.open(src) as im:
            icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None
            remove(ImageOps.exif_transpose(im).convert("RGB"), session=session).save(dst, icc_profile=icc)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
