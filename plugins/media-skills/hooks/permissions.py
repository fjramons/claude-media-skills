#!/usr/bin/env python3
"""PreToolUse hook: auto-approve a few READ-ONLY commands of this plugin.

Allowed without a prompt (exact shape, single command, no shell operators):
  python3 -I <plugin>/skills/inkscape/scripts/inklive.py ping
  python3 -I <plugin>/skills/inkscape/scripts/inklive.py inspect <category> [--id X]
  <plugin>/skills/inkscape/scripts/ink.sh check
  <plugin>/skills/image/scripts/image_ops.py check | info FILE...
  python3 <plugin>/skills/audio/scripts/audio_ops.py check | analyze FILE...
  <plugin>/scripts/env_detect [app]
  <plugin>/scripts/media-cleanup list
  <plugin>/scripts/media-config path|show|get KEY [DEFAULT]|setup-status SKILL|learnings-path

Everything else (inklive edit/action/export/open, installs, renders...) gets no decision
from this hook, so Claude Code's normal permission flow applies. A user's deny/ask rules
always win over this hook.
"""
from __future__ import annotations  # macOS ships Python 3.9

import json
import os
import shlex
import sys

OPERATORS = set(";&|`<>\n\r") | {"$("}


def real(p: str) -> str:
    return os.path.realpath(os.path.expanduser(p))


def decide(cmd: str, root: str) -> str | None:
    if any(op in cmd for op in OPERATORS):
        return None
    try:
        argv = shlex.split(cmd)
    except ValueError:
        return None
    if not argv:
        return None
    inklive = real(os.path.join(root, "skills/inkscape/scripts/inklive.py"))
    ink = real(os.path.join(root, "skills/inkscape/scripts/ink.sh"))
    image_ops = real(os.path.join(root, "skills/image/scripts/image_ops.py"))
    env_detect = real(os.path.join(root, "scripts/env_detect"))
    media_config = real(os.path.join(root, "scripts/media-config"))

    if argv[:2] in (["python3", "-I"],) and len(argv) >= 4 and real(argv[2]) == inklive:
        sub = argv[3:]
        if sub == ["ping"]:
            return "inklive ping is read-only"
        if sub[0] == "inspect" and len(sub) in (2, 4) and sub[1] in (
                "selection", "layers", "defs", "view", "pages", "element"):
            if len(sub) == 2 or sub[2] == "--id":
                return "inklive inspect is read-only"
        return None
    audio_ops = real(os.path.join(root, "skills/audio/scripts/audio_ops.py"))
    if argv[0] == "python3" and len(argv) > 2 and real(argv[1]) == audio_ops:
        if argv[2:] == ["check"] or (argv[2] == "analyze" and len(argv) > 3 and not any(x.startswith("-") for x in argv[3:])):
            return "audio_ops check and analyze are read-only"
        return None
    first = real(argv[0])
    if first == ink and argv[1:] == ["check"]:
        return "ink.sh check is read-only"
    if first == image_ops and (argv[1:] == ["check"] or (
            argv[1:2] == ["info"] and len(argv) > 2 and not any(x.startswith("-") for x in argv[2:]))):
        return "image_ops check and info are read-only"
    if first == env_detect and len(argv) <= 2:
        return "env_detect is read-only"
    if first == real(os.path.join(root, "scripts/media-cleanup")) and argv[1:] == ["list"]:
        return "media-cleanup list is read-only"
    if first == media_config and len(argv) >= 2:
        sub = argv[1:]
        if sub in (["path"], ["show"], ["learnings-path"]) or (sub[0] == "get" and len(sub) in (2, 3)) \
                or (sub[0] == "setup-status" and len(sub) == 2):
            return "media-config read-only query"
    return None


def main() -> int:
    root = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CLAUDE_PLUGIN_ROOT", "")
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    if data.get("tool_name") != "Bash" or not root:
        return 0
    reason = decide(str((data.get("tool_input") or {}).get("command", "")).strip(), root)
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": f"media-skills: {reason}"}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
