# Contributing

These skills are meant to **improve with use**. Each skill tells Claude to notice lessons while
working (a correction, a workaround, a new application quirk, a missed trigger), finish the task,
and then propose the improvement (`plugins/media-skills/references/common.md` §5).

## Flow for every change

1. **Edit the source**, never an installed copy. With a git-hosted marketplace Claude Code keeps a
   copy under `~/.claude/plugins/cache/`; changes there are lost on the next update.
2. If you work with Claude, have it load the `skill-creator` skill before touching a `SKILL.md`.
3. Follow [`docs/CONTRACT.md`](docs/CONTRACT.md) (portability, configuration, messages, evals).
4. **Add a test that protects the change**: an eval case or grader in
   `plugins/media-skills/evals/`, a phrase in the activation test set, or a check in
   `plugins/media-skills/scripts/selftest`.
5. Bump `version` in `plugins/media-skills/.claude-plugin/plugin.json` (semver) and add an entry to
   [`CHANGELOG.md`](CHANGELOG.md). Several small lessons can go into one version.
6. Run, and keep green:
   - `plugins/media-skills/scripts/selftest`
   - `claude plugin validate . --strict`
   - `tests/privacy_scan.sh` (no personal paths, names or metadata)
   - the evals of the skill you touched, from your own terminal:
     ```bash
     cd plugins/media-skills
     TMPDIR="$HOME/eval-tmp" claude plugin eval --case '<skill>-*' --scaffold --allow-tools Bash Write Edit
     ```
     (create the `TMPDIR` folder first). `--allow-tools` grants the tools the cases need, or the
     agents can only read; `--scaffold` runs the cases' `place-files.sh`. The run's sandbox denies
     writes under `/tmp`, so with the default `TMPDIR` even its own workspace is read-only:
     point `TMPDIR` anywhere else. If every case fails the same way with and without the plugin
     (Δ 0), read the trace (`--keep-temp`) before blaming the skill. The sandbox has no network,
     so cases that need a first download (voiceover's Piper packages, for example) cannot pass
     there; for those, `selftest` is the check that counts. It also blocks Flatpak and programs
     installed by Homebrew: with ffmpeg and melt only there, the `kdenlive-*` cases that make a
     video fail before any script of the skill does its work. They need a native ffmpeg and melt.
   - in a manual test with `claude -p` that redirects `XDG_DATA_HOME`, also set
     `FLATPAK_USER_DIR="$HOME/.local/share/flatpak"`. Without it `mcp-launch` cannot find apps
     installed as user Flatpaks (PhotoCraft) and their MCP servers fail to connect. Claude Code
     remembers a failed connection for 15 minutes, so your normal sessions can then start
     without those servers too
7. Reload: `/reload-plugins` for a local marketplace or `--plugin-dir`; for a git marketplace,
   `/plugin marketplace update` and `/plugin update media-skills@claude-media-skills`.
8. Open a pull request.

## Generalise before committing

Lessons come from real use and often contain personal details. Before they go into the repository,
remove names, personal paths and one-off details; express folders with `MEDIA_SCRATCH_DIR`,
`MEDIA_KEEP_DIR` or "the project folder". Personal preferences belong in the user's
`config.env` / `voices.json`, not in the skills.
