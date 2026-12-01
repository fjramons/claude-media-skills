#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "kokoro>=0.9.4,<0.10",
#   "soundfile>=0.12,<0.14",
#   "numpy>=1.24,<3",
#   "pip>=24,<27",
#   # PyPI torch: on Linux x86_64 these wheels pull the CUDA libraries; on macOS they support
#   # Apple Silicon (MPS); elsewhere they are CPU builds. No CUDA index is forced anywhere else.
#   "torch>=2.8,<3; sys_platform == 'linux' and platform_machine == 'x86_64'",
#   "torch>=2.8,<3; sys_platform != 'linux' or platform_machine != 'x86_64'",
# ]
# ///
"""Kokoro engine (GPU when available) for voiceover.py. Not meant to be run directly.

Reads a JSON object from stdin: {"voice": "af_heart", "speed": 1.0, "sentences": [...], "dir": "..."}
and writes <dir>/f0000.wav, f0001.wav... (24 kHz). Ends with RESULT_OK {"sr": 24000, "n": N, "device": D}.
Device order: cuda > mps (Apple Silicon) > cpu. The first run downloads PyTorch and the model into
the uv and Hugging Face caches (several GB on Linux x86_64); voiceover.py asks for confirmation
first (--install-kokoro).
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")   # ops missing on MPS fall back to CPU

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
from kokoro import KPipeline  # noqa: E402


def pick_device():
    if torch.cuda.is_available():
        return "cuda"
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        return "mps"
    return "cpu"


p = json.load(sys.stdin)
dev = pick_device()
voice = p["voice"]
pipe = KPipeline(lang_code=voice[0], device=dev, repo_id="hexgrad/Kokoro-82M")
d = Path(p["dir"])
for i, sentence in enumerate(p["sentences"]):
    parts = [a.numpy() if hasattr(a, "numpy") else a for _, _, a in pipe(sentence, voice=voice, speed=p.get("speed", 1.0))]
    audio = np.concatenate(parts) if parts else np.zeros(2400, dtype=np.float32)
    sf.write(d / f"f{i:04d}.wav", audio, 24000)
print("RESULT_OK " + json.dumps({"sr": 24000, "n": len(p["sentences"]), "device": dev}))
