#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["demucs>=4.1,<4.2", "numpy>=1.26,<3"]
# ///
"""Demucs in its own environment (helper of `audio_ops.py separate`, which adds the checks)."""
import sys

from demucs.separate import main

sys.exit(main(sys.argv[1:]))
