#!/usr/bin/env python3
"""Minimal fallback client for the socket of the blender-mcp add-on ("MCP for Blender").

Use it when the mcp__blender__* tools are not loaded in the session; it talks to the same add-on.

  python3 bmcp.py COMMAND [JSON_PARAMS]     e.g. bmcp.py get_scene_info
  python3 bmcp.py exec FILE.py              run a bpy script in the open Blender (__file__ is set)
  python3 bmcp.py ping                      exit 0 if the add-on socket answers, 1 otherwise

Port: BLENDER_MCP_PORT (environment or media-config; default 9876). Host: 127.0.0.1.
Options: --timeout SECONDS (default 180), before the command.
"""
import json
import os
import socket
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent.parent.parent
sys.dont_write_bytecode = True  # nothing is written inside the plugin
sys.path.insert(0, str(PLUGIN_DIR / "scripts" / "lib"))
import mediaconfig  # noqa: E402

HOST = "127.0.0.1"


def port() -> int:
    raw = mediaconfig.get("BLENDER_MCP_PORT", "9876")
    try:
        return int(raw)
    except ValueError:
        sys.exit(f"[bmcp] ERROR: BLENDER_MCP_PORT is not a number: {raw!r}")


def call(cmd_type, params=None, timeout=180):
    with socket.create_connection((HOST, port()), timeout=timeout) as s:
        s.sendall(json.dumps({"type": cmd_type, "params": params or {}}).encode())
        buf = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            try:
                return json.loads(buf)
            except json.JSONDecodeError:
                continue
    return json.loads(buf)


def main(argv):
    timeout = 180
    if len(argv) >= 2 and argv[0] == "--timeout":
        timeout = float(argv[1])
        argv = argv[2:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    try:
        if argv[0] == "ping":
            with socket.create_connection((HOST, port()), timeout=min(timeout, 3)):
                print(f"MCP add-on listening on {HOST}:{port()}")
            return 0
        if argv[0] == "exec":
            if len(argv) != 2:
                print("[bmcp] ERROR: usage: bmcp.py exec FILE.py", file=sys.stderr)
                return 2
            # Prepend __file__ so the script can compute the project root from its own location
            # (project-relative paths), exactly as with `blender -b --python`.
            path = os.path.abspath(argv[1])
            with open(path, encoding="utf-8") as fh:
                code = f"__file__ = {path!r}\n" + fh.read()
            print(json.dumps(call("execute_code", {"code": code}, timeout), indent=1, ensure_ascii=False))
            return 0
        params = json.loads(argv[1]) if len(argv) > 1 else {}
        print(json.dumps(call(argv[0], params, timeout), indent=1, ensure_ascii=False)[:3000])
        return 0
    except (ConnectionRefusedError, socket.timeout, OSError) as exc:
        print(f"[bmcp] ERROR: cannot reach the MCP add-on on {HOST}:{port()} ({exc}). "
              "In Blender: N panel > 'MCP for Blender' tab > Connect.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
