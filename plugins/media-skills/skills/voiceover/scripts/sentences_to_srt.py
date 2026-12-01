#!/usr/bin/env python3
"""Build one .srt from the .sentences.json files written by voiceover.py.

    python3 sentences_to_srt.py OUTPUT.srt FILE.sentences.json[@START] [FILE2.sentences.json@START ...]
        [--max-chars 42]

START is where that voice-over begins in the edit, in seconds (default 0). Each sentence becomes
one cue (split in two lines when longer than --max-chars). Standard library only.
Last line: RESULT_OK {"output", "cues"}.
"""
import argparse
import json
import sys
from pathlib import Path


def ts(t: float) -> str:
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def wrap(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    words, best = text.split(), None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        score = max(len(a), len(b))
        if best is None or score < best[0]:
            best = (score, a + "\n" + b)
    return best[1] if best else text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("output", type=Path)
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--max-chars", type=int, default=42)
    a = ap.parse_args()
    cues = []
    for spec in a.inputs:
        path, _, start = spec.rpartition("@") if "@" in spec else (spec, "", "0")
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            offset = float(start)
        except (OSError, ValueError) as e:
            print(f"[sentences_to_srt] ERROR: {spec}: {e}", file=sys.stderr)
            return 2
        for s in data.get("sentences", data.get("frases", [])):
            text = (s.get("text") or s.get("texto") or "").strip()
            if text:
                cues.append((offset + float(s.get("start", s.get("inicio", 0))),
                             offset + float(s.get("end", s.get("fin", 0))), text))
    cues.sort()
    out = [f"{i}\n{ts(b)} --> {ts(e)}\n{wrap(t, a.max_chars)}\n" for i, (b, e, t) in enumerate(cues, 1)]
    a.output.write_text("\n".join(out), encoding="utf-8")
    print("RESULT_OK " + json.dumps({"output": str(a.output), "cues": len(cues)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
