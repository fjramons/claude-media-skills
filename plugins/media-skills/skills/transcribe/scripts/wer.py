#!/usr/bin/env python3
"""Word error rate (WER) between a reference text and a transcription.

  python3 wer.py REFERENCE.(txt|md|sentences.json) HYPOTHESIS.(txt|json)

Normalises (lower case, no punctuation) and counts substitutions, deletions
and insertions by edit distance. Useful with the `voiceover` skill: voice a
known text, transcribe it and compare. Standard library only.

Accepted JSON layouts:
  voiceover  {"sentences": [{"text": …}]}   (old locucion: {"frases": [{"texto": …}]})
  transcribe {"segments": [{"text": …}]}    (old transcribir: {"segmentos": [{"text": …}]})

Last line: RESULT_OK {"wer": …, "wer_pct": …, "reference_words": …}
"""
import json
import re
import sys
import unicodedata
from pathlib import Path


def _join(items):
    out = []
    for it in items:
        if isinstance(it, str):
            out.append(it)
        elif isinstance(it, dict):
            out.append(it.get("text", it.get("texto", "")))
    return " ".join(out)


def text_of(p):
    p = Path(p)
    if p.suffix == ".json":
        d = json.loads(p.read_text(encoding="utf-8"))
        for key in ("segments", "segmentos", "sentences", "frases"):
            if isinstance(d, dict) and key in d:
                return _join(d[key])
        print(f"[wer] ERROR: unknown JSON layout in {p}", file=sys.stderr)
        sys.exit(2)
    return p.read_text(encoding="utf-8")


def words(t):
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)          # markdown links
    t = unicodedata.normalize("NFC", t.lower())
    t = re.sub(r"[^\w\s']", " ", t)
    return t.split()


def wer(ref, hyp):
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(len(r), 1), len(r)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    w, n = wer(text_of(sys.argv[1]), text_of(sys.argv[2]))
    print(f"RESULT_OK {{\"wer\": {w:.4f}, \"wer_pct\": {100 * w:.1f}, \"reference_words\": {n}}}")
