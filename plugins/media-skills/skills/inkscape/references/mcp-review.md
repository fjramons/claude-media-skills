# Security review: Inkscape MCP servers

Date: 2026-12-01. Read-only review: nothing from the projects was run or installed. The key findings were checked by hand in the code.

| | aravindev/inkscape_mcp | shriinivas/inkmcp |
|---|---|---|
| Commit reviewed | `7f0c997538c1fe6425953ba16410f78c6809db60` (2026-11-23) | `a46287a17e39a04f940887f2197552f45f3d448c` (2026-01-14) |
| Licence | MIT | AGPL-3.0 (the README says GPL-3.0, but the LICENSE file is AGPL) |
| Authors | 1 main + 2 contributors + dependabot | 1 |
| MCP tools | 8, with about 100 operations | 1 (`inkscape_operation`) |
| How it talks to Inkscape | Headless: CLI with `--actions`. Live: D-Bus (jeepney) + `mcp_*` extensions | Live: `gdbus` + one extension |
| Network while working | None (checked) | None |
| Transport | stdio by default. Optional HTTP, without authentication | stdio only |
| Dependencies | `uv.lock` with 1057 hashes; `pip-audit`: 0 vulnerabilities | No pinned versions and no lock. Automatic `pip install` on first run |
| Release | The PyPI 2.0.0 wheel is **identical** to tag `v2.0.0` (SHA-256 `157880…2274`) | The published zip was built from `v1.0.0`, which predates the reviewed code |
| Malware / obfuscation | No | No |
| Verdict | **Usable with patches** | **Usable with patches** |

## Design risks (not malware)

### aravindev
1. **Arbitrary Python execution**: `inkscape_live execute_inkex` → `plugins/mcp_execute.py:171`, which calls `exec(compile(...))` with all builtins. The comment says "authenticated", but there is no authentication at all. In addition, the extension stays installed and hidden in the Inkscape profile.
2. **No path restriction.** `allowed_directories` exists in `config.py:137`, but it is not enforced anywhere. Every tool reads and writes any path.
3. **Injection in `--actions`.** Values received from the model (`format`, `output_path`, ids…) are joined with `;` without escaping (`tools/file_operations.py:248`, `cli_wrapper.py:266`). That allows chaining `file-open` and `export-filename:/any/path` + `export-do`.
4. **Options injected through `input_path`.** In some operations, `input_path` is passed as an argument without a preceding `--`, so values like `--shell` or `--pipe` would be interpreted as options. In addition, the child process inherits the MCP protocol's stdin.
5. **`apply_action` accepts any Inkscape action** (`tools/live.py:777`). **`inkscape_extension run` accepts undeclared parameters** (`tools/extension.py:188-191`; for example `--output=/path`) and runs extensions on the host, not inside the Flatpak.
6. **Hidden instructions.** `get_document_xml`/`save_snapshot` return the raw SVG; `inspect_*` and `metadata get` return document texts. Its instructions and its `SKILL.md` push the model towards `apply_action`/`execute_inkex`.
7. In live mode, it **auto-saves** the open document (can be disabled with `INKSCAPE_MCP_AUTO_SAVE=0`).
8. **Does not work as-is with Flatpak:**
   - the bus name is hard-coded (`dbus_client.py:14-20`);
   - extensions are installed into `~/.config/inkscape`, although it honours `INKSCAPE_PROFILE_DIR`;
   - it does not see the system extensions in `/app/share/...`.

### inkmcp
1. **Its main function is running unrestricted Python** inside Inkscape (`inkmcp/inkmcpops/execute_operations.py:122,125`), with `os` and `__import__` available.
2. **Communication through a fixed file**, `/tmp/mcp_params.json`. It is world-readable, follows symlinks and has race conditions. The Flatpak has its own `/tmp`, so it **would not work** as-is.
3. **Hard-coded bus name** in `inkmcp/inkscape_mcp_server.py:29-30`.
4. **On first run it does `pip install` without pinned versions** and leaves the server and its virtual environment inside Inkscape's extensions directory, where Inkscape can rewrite them.
5. **Few leaks to the model**: the response formatter is restrictive. The screenshot can still carry visually injected text.

## Recommendation

**aravindev, trimmed to what the skill does not cover.** The `inkscape` skill handles headless work (export, convert, booleans) with the sandboxed `ink.sh`. The MCP keeps only **live** work and analysis. That removes most of the risk surface at the root, instead of patching it tool by tool:

1. Only `inkscape_live` and `inkscape_analysis` are registered. `file`, `vector`, `system`, `extension`, `gradient` and `metadata` are removed; the skill covers their functions.
2. `execute_inkex` is removed, installation moves to an allow-list (`mcp_echo`, `mcp_edit_xml`, `mcp_inspect`, `mcp_path_edit`) and `mcp_execute` is deleted if it was already installed. `path_offset` is rewritten or removed.
3. `apply_action` moves to an allow-list (`select-*`, `object-*`, `path-*`, `layer-*`, align/distribute, `undo`/`redo`, `zoom-*`…). `file-*`, `export-*` and `quit*` are left out. `open_file`, `rasterize` and `save_snapshot` are restricted to the working folder (`_safe_path` with `realpath` + `is_relative_to`, rejecting a leading `-`).
4. The bus name and D-Bus path become configurable (`INKSCAPE_MCP_DBUS_NAME=org.inkscape.Inkscape.claude`); `INKSCAPE_PROFILE_DIR` points to the dedicated profile.
5. stdio is forced, subprocesses use `stdin=DEVNULL`, and `INKSCAPE_MCP_AUTO_SAVE=0`.
6. The local fork at `7f0c997` plus these patches is used, installed with `uv sync --frozen`. `7f0c997` is chosen over `v2.0.0` because it includes the exchange-folder isolation (PR #55, diff reviewed).

inkmcp remains a **rejected alternative**. Its value is code execution, which is exactly what we want to avoid, and adapting it requires more structural patches (communication channel, dependencies and packaging).
