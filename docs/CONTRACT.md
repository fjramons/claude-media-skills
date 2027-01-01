# Contract shared by all skills in `media-skills`

Every skill in `plugins/media-skills/skills/` follows this contract, so that the skills can be
ported, maintained and tested the same way. `inkscape` is the reference implementation.

## Layout

```
plugins/media-skills/
├── .claude-plugin/plugin.json
├── hooks/hooks.json, hooks/permissions.py        # plugin-wide permission hook
├── references/common.md                          # language, config, first-run, leaving nothing behind, lessons
├── scripts/env_detect                            # environment detection, JSON
├── scripts/media-config                          # config CLI (get/set/setup-status/setup-done/reset)
├── .mcp.json, scripts/mcp-launch                 # PhotoCraft MCP server, confined to folders
├── scripts/media-cleanup, scripts/lib/cleanup.py  # what the skills leave on disk: list, remove, keep
├── scripts/lib/portable.sh                       # have, abspath, resolve, lower, detach, read_lines, os_name, file_mtime
├── scripts/lib/config.sh                         # cfg KEY [DEFAULT], cfg_list KEY, media_config_file
├── scripts/lib/mediaconfig.py                    # get/set_value/config_dir (Python)
├── skills/<skill>/{SKILL.md,scripts/,references/,assets/}
└── evals/<skill>-<case>/{prompt.md,case.yaml,graders/,place-files.sh,files/}
```

## Rules for scripts

- **Language:** comments, `--help`, messages and JSON keys in English. Messages are short; errors
  start with `[<script>] ERROR:`, warnings with `[<script>] WARNING:`. Scripts never translate:
  Claude relays them in the user's language.
- **Machine-readable results:** keep or add one final line `RESULT_OK {json}` (success) and
  `STATUS ok|degraded|missing` for `check`. Exit codes: 0 ok, 1 degraded/failed, 2 usage error,
  3 waiting for the user, 4 needs an accepted limitation, 5 application missing.
- **Locating files:** never a path under the user's personal skills folder. Bash: `SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"`,
  `PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"`, then source `"$PLUGIN_DIR/scripts/lib/portable.sh"`
  and `config.sh`. Python: `Path(__file__).resolve().parent`, and
  `sys.path.insert(0, str(PLUGIN_DIR / "scripts" / "lib"))` to import `mediaconfig`.
- **Paths may contain spaces, commas and accents.** Quote everything.
- **Portability (Linux + macOS):** bash ≥ 3.2: no `mapfile`/`readarray` (use `read_lines`), no
  `${x,,}` (use `lower`), no `declare -A`. No `realpath -m`/`readlink -f` (use `abspath`/`resolve`),
  no `setsid` directly (use `detach LOG CMD…`), no `sed -i`, no `stat -c` (use `file_mtime`), no
  `date -d`. Force `LC_ALL=C` around anything that parses numbers or tool output.
- **Configuration:** read with `cfg KEY DEFAULT` / `mediaconfig.get`. Never `source` a config
  file. Keys: `MEDIA_*`, `<SKILL>_*` (the prefix must be in `scripts/lib/mediaconfig.py` and `config.sh`), `ACCEPTED_LIMITATIONS_<SKILL>`, `SETUP_DONE_<SKILL>`.
  Personal data never goes in the skill folder: user preferences live in
  `mediaconfig.config_dir()` (`~/.config/claude-media-skills/`).
- **Nothing writes inside the plugin folder** at run time (it may be read-only, and in git
  installs it is replaced on every update).
- **Nothing is left behind:** working folders are removed also on failure (`TemporaryDirectory`,
  `trap`). Every large on-demand download goes in its own folder, with its own `UV_CACHE_DIR` when it
  brings packages (the shared uv cache is locked while an MCP server runs), is registered in
  `DOWNLOADS` of `scripts/lib/cleanup.py`, and the script that uses it adds `cleanup.offer(id)` to its
  `RESULT_OK` as `cleanup`, so that Claude asks the user whether to keep it.
- **Applications:** find them through `"$PLUGIN_DIR/scripts/env_detect" <app>` (JSON with
  `found`, `kind` flatpak|native|snap|appimage|macapp, `path`, `version`, `run`), never by a
  hard-coded path. GPU: `env_detect` → `gpu.best` = nvidia | apple | vaapi | cpu.
- **Encoders:** one table of abstract profiles; translate to the backend detected
  (`nvenc`, `videotoolbox`, `vaapi`, software `libx264`/`libx265`/`libsvtav1`), overridable with
  `MEDIA_FORCE_ENCODER`. Never use NVENC-only options with other backends.
- **Python with dependencies:** PEP 723 header run by `uv run --script`, with upper bounds on
  dependencies and platform markers on GPU wheels (`; sys_platform == 'linux' and platform_machine == 'x86_64'`).
- **`check` subcommand** in each skill's main script (or a `check.sh`): versions, minimum
  versions, GPU/encoder, sandbox, config/setup state (`media-config setup-status <skill>`).

## Rules for SKILL.md

- English. Frontmatter: `name`, `description` (≤ 1,200 characters, the listing truncates at 1,536; trigger phrases first; a few
  example triggers in Spanish as well as English).
- Reference scripts as `"${CLAUDE_SKILL_DIR}/scripts/…"` (quoted) and shared files as
  `${CLAUDE_PLUGIN_ROOT}/…`. Both are substituted when the SKILL.md loads, **but not** in files
  under `references/` read later: there, say once that the placeholder means the folder shown in
  SKILL.md (the shell does not define these variables).
- Point to `${CLAUDE_PLUGIN_ROOT}/references/common.md` for language, config/folders, first-run
  setup, cleaning up and lessons; say in one line that §4 is read before finishing;
  keep only skill-specific details in the SKILL.md.
- No personal paths or conventions (absolute personal folders, synced-drive names, user names). Use `MEDIA_SCRATCH_DIR`,
  `MEDIA_KEEP_DIR` and the project folder.
- Platform notes as a short table (Linux / macOS) where behaviour differs.
- Keep every behaviour and safety rule of the original skill; translate, generalise, do not drop.

## Rules for evals

- Folder `plugins/media-skills/evals/<skill>-<case>/` in the `claude plugin eval` layout
  (`prompt.md`, `case.yaml` with `schema_version: "1.1"` and `name`, `graders/*.md`,
  optional `place-files.sh` + `files/`).
- Prompts keep the user's original language (Spanish cases stay Spanish: that is how the skills
  are really used); add English cases on top.
- No large binaries in the repo: generate media inputs in `place-files.sh` with ffmpeg
  (`evals/_inputs/generate.sh`).
- Graders must not assume NVIDIA: "encoded with the best hardware encoder available according to
  env_detect, or software if none".
- No personal paths; temporary folders from `${TMPDIR:-/tmp}`.

## Cross-skill interfaces (fixed names; skills call each other with these)

| Old | New | Interface |
|---|---|---|
| `transcribir/scripts/transcribir.py` | `transcribe/scripts/transcribe.py` | `FILE [--formats txt,srt,vtt,json] [--language xx] [--model M] [--device auto\|cuda\|cpu] [--output-dir DIR] [--name BASE] [--max-chars N] [--force] [--no-vad] [--prompt TEXT]`; last line `RESULT_OK {json}` |
| `transcribir/scripts/wer.py` | `transcribe/scripts/wer.py` | `REFERENCE.sentences.json HYPOTHESIS.json` → WER % |
| `locucion/scripts/locutar.py` | `voiceover/scripts/voiceover.py` | `FILE \| --text T --output F [--language es\|en\|…] [--voice M\|F\|piper:…\|kokoro:…] [--project DIR] [--speed X] [--format wav\|mp3\|opus] [--sentence-pause S] [--paragraph-pause S] [--keep-old] [--force] [--install-kokoro] [--list] [--remember GROUP VOICE] [--clean]`; writes `<base>.sentences.json` (was `.frases.json`); last line `RESULT_OK {json}` |
| `kdenlive/scripts/exportar.sh` | `kdenlive/scripts/export.sh` | `PROJECT\|VIDEO PROFILE OUTPUT [--srt F] [--subtitle-style S] [-- melt props]`; profiles `youtube`, `archive`, `archive-av1`, `messaging`, `draft` |
| `kdenlive/scripts/normalizar.sh`, `analizar.py`, `escenas.sh`, `desatendido.sh`, `kdenlive_proyecto.py`, `kflat.sh` | `normalize.sh`, `analyze.py`, `scenes.sh`, `unattended.sh`, `kdenlive_project.py`, `kmedia.sh` | same roles; `kmedia.sh melt\|ffmpeg\|ffprobe\|check ARGS` runs the tools that match the detected Kdenlive install |
| `blender/scripts/render_noche.sh`, `postproceso_tras_render.sh`, `bmcp.py` | `render_overnight.sh`, `post_render.sh`, `bmcp.py` | same roles |
| — | `image/scripts/image_ops.py` | `check \| info \| edit \| batch \| compose \| cutout \| upscale \| erase \| psd \| develop \| sheet \| fonts \| commands`; outputs with `-o`; last line `RESULT_OK {json}` |
| — | `audio/scripts/audio_ops.py` | `check \| analyze \| clean \| separate \| master \| mix`; last line `RESULT_OK {json}`; `clean` and `master` keep the length and timing |
| — | `kdenlive/scripts/remove_background.py` | `check \| analyze FILE \| preview FILE -o DIR \| run FILE -o OUT [--background B]`; `.mkv`/`.mov` transparent, `.mp4` with a background; last line `RESULT_OK {json}` |
| `optimize_video` from the author's dotfiles | `plugins/media-skills/scripts/optimize_video` | `optimize_video INPUT [OUTPUT]`: long-term archive encode (HEVC, quality-based), detected encoder; shared by blender and kdenlive |
