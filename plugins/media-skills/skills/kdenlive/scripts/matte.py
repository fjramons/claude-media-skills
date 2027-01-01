#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11,<3.15"
# dependencies = ["onnxruntime>=1.20,<2", "numpy>=1.26,<3"]
# ///
"""Robust Video Matting in its own environment (helper of `remove_background.py`, which adds the checks).

  matte.py MODEL.onnx WIDTH HEIGHT RATIO SKIP   raw rgb24 frames on stdin -> raw rgba on stdout
RVM remembers the previous frames, so frames go in order through one process. The first SKIP frames
only warm that memory up. Runs on the CPU. Last line on stderr: MATTE {json}.
"""
import json
import sys

import numpy as np
import onnxruntime as ort

BLOCK = 16


def far_from_person(alpha):
    """Blocks with nothing of the person in them or next to them: painted black so that the lossless
    file is smaller. Close to the edge the colour is kept, or the edge would turn dark."""
    h, w = alpha.shape
    pad = np.pad(alpha, ((0, -h % BLOCK), (0, -w % BLOCK)))
    near = np.pad(pad.reshape(pad.shape[0] // BLOCK, BLOCK, -1, BLOCK).max((1, 3)) > 0, 1)
    near = near[:-2] | near[1:-1] | near[2:]
    near = near[:, :-2] | near[:, 1:-1] | near[:, 2:]
    return ~near.repeat(BLOCK, 0).repeat(BLOCK, 1)[:h, :w]


def main(argv):
    model, w, h, ratio, skip = argv[0], int(argv[1]), int(argv[2]), float(argv[3]), int(argv[4])
    net = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    memory = [np.zeros((1, 1, 1, 1), np.float32)] * 4
    ratio = np.array([ratio], np.float32)
    cover, n = [], 0
    while True:
        raw = sys.stdin.buffer.read(w * h * 3)
        if len(raw) < w * h * 3:
            if raw:
                sys.exit("incomplete frame")
            break
        src = np.frombuffer(raw, np.uint8).reshape(h, w, 3).transpose(2, 0, 1)[None].astype(np.float32) / 255
        fgr, pha, *memory = net.run(["fgr", "pha", "r1o", "r2o", "r3o", "r4o"], {
            "src": src, "downsample_ratio": ratio, **{f"r{i + 1}i": m for i, m in enumerate(memory)}})
        n += 1
        if n <= skip:
            continue
        out = np.empty((h, w, 4), np.uint8)
        out[..., :3] = (fgr[0].transpose(1, 2, 0) * 255 + .5).clip(0, 255)
        out[..., 3] = (pha[0, 0] * 255 + .5).clip(0, 255)
        out[far_from_person(out[..., 3])] = 0
        cover.append(float(pha.mean()))
        sys.stdout.buffer.write(out.tobytes())
    sys.stdout.buffer.flush()
    print("MATTE " + json.dumps({"frames": len(cover), "coverage": round(sum(cover) / max(1, len(cover)), 4)}), file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
