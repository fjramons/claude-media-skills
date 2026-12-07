# Changelog

All notable changes to `media-skills`. Versions follow [semver](https://semver.org).

## [0.1.2] - unreleased

### repository
- `tests/privacy_scan.sh` can scan another folder with `PRIVACY_SCAN_ROOT=/path`, so an installed
  copy (for example the one Claude Code clones from GitHub) is checked the same way as the
  repository. Same behaviour as in claude-office-skills.
- Tests: `selftest` checks that a scan of another folder passes when it is clean and fails when it
  holds a personal path (skipped in an installed copy, which has no `tests/`).

## [0.1.1] - unreleased

### inkscape
- `sanitize.py` now also removes hidden text (`display:none`, `visibility:hidden`, opacity 0,
  tiny font size) and `<title>`/`<desc>` that look like instructions for an assistant, plus the
  `<image>`/`<use>` elements left without an href. Visible text is never removed; suspicious visible
  text is reported in `visible_suspicious_texts`. `--keep-hidden-text` keeps the previous behaviour.
  Found while using the skill: a "clean" SVG still carried the injected instructions to whoever
  reused it.
- Tests: `selftest` checks hidden vs visible text and that `sanitize.py` and `svg_info.py` share the
  same detection patterns; the downloaded-SVG eval case gained a grader for it.

## [0.1.0] - unreleased

First public version, ported from personal skills that were in daily use.

- Skills: `inkscape`, `blender`, `kdenlive`, `voiceover`, `transcribe`.
- English skills; Claude answers and relays script messages in the user's language.
- Environment detection (`scripts/env_detect`) and guided first-run setup; nothing is installed
  without approval and admin commands are handed to the user.
- Configuration in `~/.config/claude-media-skills/config.env`, parsed safely (never executed).
- Inkscape sandbox backends: Flatpak (with gvfs blocked), bubblewrap, macOS `sandbox-exec`
  (experimental, unverified); `ink.sh probe` self-test; `ink.sh stop` reports a pending save dialog.
- Video encoders abstracted (NVENC, VideoToolbox, VAAPI, software).
- Permission hook for read-only commands.
- macOS support is experimental and untested.
