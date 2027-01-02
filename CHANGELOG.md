# Changelog

All notable changes to `media-skills`. Versions follow [semver](https://semver.org).

## [0.11.0] - unreleased

macOS: the skills now work on a Mac without local changes. Tested on Apple Silicon with macOS 27.

### Shared
- `env_detect` finds the applications in `/Applications` and `~/Applications`, also in folders with
  spaces. The same mistake hid AppImages on Linux. GIMP is found under its current identifier too.
- Fixes for the bash 3.2 and the Python 3.9 that macOS brings: `abspath /` (used to refuse folders that
  are too wide), the permission hook and `media-config`.
- New `scripts/lib/macos.sb`, one `sandbox-exec` profile for Inkscape and the image programs: no network,
  none of the user's folders, no other applications, clipboard or keychain.
- `mcp-launch` finds `photocraft-cli` inside the macOS application.
- On Linux an AppImage is used only when the program is not installed in another way: a newer one no longer
  takes the place of a Flatpak, which left Inkscape, GIMP and Kdenlive unusable from the skills.
- With several installations of a program, `ink.sh` and `kmedia.sh` read the chosen one, not the last of the
  list. On a Mac, a `kdenlive` on PATH hid the `melt` of the application.
- macOS on Apple Silicon is no longer described as experimental; Intel Macs are still not tested.
- Tests: `core.abspath-root`, `core.old-python`, `mcp.mac-application`, `envdetect.appimage-*`, `*.reads-chosen-install`; the Linux detection tests also run on a Mac.

### image
- Every program runs in the sandbox on macOS; before, the skill always stopped with exit 4. `upscale`
  works with the Upscayl application, and `check` says when a program lacks its command-line tool.
- The default bold font on macOS is one that every Mac has.

### inkscape
- The macOS sandbox is tested and no longer asks for `unverified-sandbox`. Python scripts use a small
  environment prepared with `uv`: macOS does not let Inkscape's own Python run outside Inkscape.

### kdenlive
- Exporting a project works on macOS (`export.sh` used a `sed` form that only GNU accepts). VideoToolbox
  checked in every profile. Tests: `kdenlive.export-project-*`.

### voiceover
- Drama 3 on demand on Apple Silicon: `--install-drama` downloads it with pinned checksums, and
  `media-cleanup remove drama` frees the space. Nothing changes on Linux.

### audio
- `audio_ops.py` can be read by Python versions before 3.12 again, on Linux too.

## [0.10.1] - unreleased

### Shared
- `selftest` deletes its temporary folder and stops its programs also when it is interrupted (Ctrl-C,
  `kill`, closed terminal). Before, it cleaned only when it reached the end.
- Tests: new section `stop` (`stop.INT`, `stop.TERM` and `stop.HUP-leaves-nothing`).

## [0.10.0] - unreleased

### kdenlive
- New `remove_background.py`: cuts a person out of a video, with a green or blue cloth (colour key)
  or in front of any other background (Robust Video Matting, on the processor). It gives a
  transparent video for Kdenlive (FFV1) or other editors (ProRes 4444), or puts an image, a video or a
  colour behind. The sound is kept and the original is never written.
- `preview` comes first: a few seconds around the sharpest movement, with every setting side by side.
  How large the model sees the picture decides whether hands near the camera stay or vanish, and no
  value is best for every clip.
- Robust Video Matting (GPL-3.0) is downloaded only after asking, with its checksum verified, and
  `media-cleanup remove rvm` deletes it.
- Checked with one real recording without a green screen; the green screen, only with generated video.
- Tests: `kdenlive.bg-*`, evals `kdenlive-green-screen-new-background` and
  `kdenlive-remove-wall-asks-before-download`, and activation phrases.

## [0.9.0] - unreleased

### Shared: the skills leave nothing behind
- New rule for all skills (`common.md` §4): Claude deletes the temporary files it created, and asks
  about the doubtful ones and about large downloads before finishing.
- New `scripts/media-cleanup`: `list` shows what the skills have on disk with its real size, `remove`
  deletes a download or the remains of an interrupted run, and `keep` stops offering it. Models
  shared with other programs and the user's own files are shown but never removed.
- After using Demucs, rembg or Kokoro, the result carries a `cleanup` field so that Claude offers to
  delete them.
- The scripts no longer leave Python bytecode in the plugin folder.

### audio, image
- Demucs and rembg keep their packages in their own folder, so one command removes everything even
  while Claude is open. Copies downloaded with 0.7.0-0.8.1 are not reused: the skill asks before
  downloading them again. To free the old packages: `uv cache clean demucs torch rembg` and
  `uv cache prune`, with Claude closed.

### voiceover
- `--clean-kokoro` removes Kokoro and keeps every Piper voice.

## [0.8.1] - unreleased

### image
- `cutout --compare` removes the background with rembg and with PhotoCraft and puts both next to the
  original: in the user's review each won in two photos of four. The skill now compares before
  choosing, and asks when they differ in what counts as the subject.
- `erase` stops and asks (exit 3) when the area is large, or sizeable with a lot of detail around it;
  `--try-anyway` goes on.
- `engines.md` no longer says that rembg is better in general.
- Tests: `cutout-compare`, `cutout-compare-one-program`, `cutout-compare-needs-a-folder`,
  `erase-asks-when-risky` and `erase-small-is-not-stopped`.

## [0.8.0] - unreleased

### audio (new skill)
- `scripts/audio_ops.py`: measures a recording and says what it needs (`analyze`), removes noise from
  a voice (`clean`), splits voice and music (`separate`), sets the loudness for podcast, streaming or
  broadcast (`master`) and puts music under a voice (`mix`). It also works on the sound of a video,
  copying the picture untouched and keeping the timing.
- DeepFilterNet 0.5.6 is pinned with checksums and downloaded only after a yes; ffmpeg is the
  fallback and the script says when it achieved little. Demucs is offered with its size first.
- Tests: `selftest` section `audio`, three eval cases and an activation set.

### voiceover
- With a document, the format now comes from the extension of `--output` (it was always MP3);
  `--format` still wins.

### Shared
- `kdenlive` offers to clean or raise a bad recording before assembling; `transcribe` explains why
  cleaning first is not the default.
- Configuration keys that start with `IMAGE_` and `AUDIO_` are now read.

## [0.7.0] - unreleased

### image (new skill)
- Photos and bitmaps with `scripts/image_ops.py`: crop, resize, light, colour and formats (`edit`,
  `batch`), thumbnails and collages (`compose`), background removal (`cutout`), enlarging
  (`upscale`), small objects erased (`erase`), layered PSD kept editable (`psd`), RAW development
  (`develop`) and a contact sheet to review results (`sheet`).
- Each job uses the program that did it best in a comparison: GIMP, darktable, PhotoCraft, Upscayl
  or rembg. Only GIMP is essential.
- Every program runs without network and sees only a private folder with copies. Originals are never
  replaced and results are opened and measured before they are delivered.
- Portrait photos from phones keep their rotation, and metadata and colour profile survive (GIMP
  drops them without a window); `--strip-metadata` removes position and metadata.

### Shared
- New `scripts/mcp-launch` and `.mcp.json`: PhotoCraft's MCP server for step-by-step retouching,
  without a window or network; the project folder is read-only and it writes in one work folder.
- `env_detect` finds GIMP, darktable, PhotoCraft and Upscayl; the hook approves only `image_ops.py
  check` and `info`.
- Tests: `selftest` sections `image` and `mcp`; three eval cases and an activation set.

## [0.6.0] - unreleased

### blender
- New `scripts/object_library.py`: searches four free libraries at once (Poly Haven, NVIDIA SimReady
  Assets, Amazon Berkeley Objects, Google Scanned Objects; about 12,000 real-scale objects), shows
  size and picture, and fetches one object on demand with a size limit, damage checks and a credit
  line. No account, and no library is downloaded whole: only lists of names stay in the cache.
- New `scripts/import_object.py`: brings the object into the scene at real size, standing on the
  ground, with its parts in place and one empty to move it.
- New `references/object-libraries.md`: what each library is good for and what to watch out for.
- `plugin.json` declares the download hosts.
- Tests: `selftest` checks search, download, refusals and import against a local server; two
  activation phrases.

## [0.5.0] - unreleased

### blender
- New `scripts/rig_check.py`: measures a rigged character over its frames. Errors: vertices without
  weight (automatic weights can fail and still report success), feet that sink or slide, a loop
  that jumps. Warnings: where the mesh crosses itself or stretches, open or microscopic edges, more
  than 4 bones per vertex, IK targets out of reach. It never saves the scene.
- New `references/characters.md`: order of work for a simple character from code, the failures that
  show no message, test poses, walk cycle and loop; SKILL.md points to it.
- Tests: `selftest` checks a good walk, one with four defects, a mesh without weights and the usage
  error; eval case `blender-character-wave-loop`; two activation phrases.

## [0.4.0] - unreleased

### blender
- New `scripts/scene_check.py`: compares a scene with `parts.json` (sizes, gaps between attached
  parts, open meshes, ground contact, triangle budget) and warns about unapplied scales and loose
  vertices. It reads the scene and never saves it. Without a list it only reports.
- SKILL.md: when to use it, and a note that two MCP add-ons may compete for port 9876.
- Tests: `selftest` checks a matching scene, one with a wrong size and two kinds of gap, the run
  without a list and the usage error; first functional eval case, `blender-prop-with-measures`.

## [0.3.0] - unreleased

### voiceover
- New optional engine `drama:` for Fish Audio Drama 3 (expressive speech, emotion tags such as
  `[sighs]` or `<whisper>…</whisper>`, cloned voices), run through the community `fish_drama3`
  port of audio.cpp. The user installs it once: the script never downloads it and reads the
  binary and model from `VOICEOVER_DRAMA_CLI` / `VOICEOVER_DRAMA_MODEL` (plus `_CPU_LAYERS`,
  `_BACKEND`, `_THREADS`) in config.env. `references/drama3.md` covers the build, its traps (no
  spaces in the source path, the main branch, PTX for GPUs newer than the CUDA toolkit), package
  sizes, measured tuning on an 8 GB GPU and the licence.
- Drama voices are saved references (`--add-drama-voice NAME CLIP TRANSCRIPT`, 3-30 s, in the
  user's config folder), so the voice stays the same across sentences; `--voice drama:` with no
  name voices samples. All sentences go in one batch (one model load); a sentence that hits the
  generation limit is reported. `--seed` picks another take. Pronunciation entries for engine
  `drama` apply automatically.
- SKILL.md: when to offer it (cost, consent for cloning, licence), how to create a voice from a
  sample, tags, and listening before use; `--check` and `--list` report Drama 3.
- Tests: `selftest` uses a fake `audiocpp_cli` to check the exit code when it is not configured,
  saving voices to the user config (and rejecting short clips), the batch call with the reference
  and its transcript, `drama` pronunciations reaching only the audio, and unknown voices; two
  activation phrases.
- Piper is imported as `piper_tts` (piper-tts ≥ 1.9 deprecates `import piper`, removed in 2.0),
  falling back to `piper` on older versions; `selftest` checks that `--check` shows no deprecation
  warning.

### repository
- CONTRIBUTING.md: the eval command now carries `--scaffold --allow-tools Bash Write Edit` and a
  `TMPDIR` outside `/tmp` (the eval sandbox denies writes under `/tmp`, so its own workspace was
  read-only), and explains that the sandbox has no network, so cases needing a first download
  rely on `selftest`. Found while trying to run the voiceover evals: every case failed with Δ 0.

## [0.2.0] - unreleased

### voiceover
- Pronunciation dictionary: `--remember-pronunciation LANG WORD SPELLING [ENGINE]` saves a
  respelling in the user's `pronunciations.json` (config folder; a project `pronunciations.json`
  can add or override words). Whole words, case-sensitive, per language and optionally per engine.
  Only the audio changes: `.sentences.json` keeps the original text and lists the respellings
  applied under `pronunciations` (also in `RESULT_OK`). `--no-pronunciations` skips them; `--list`
  shows them. Found while using the skill: an English term in a Spanish script was read with
  English vowels, and respellings had to be remembered by hand on every voice-over.
- SKILL.md: the pronunciation section is no longer Piper-only, explains that transcription
  cannot judge vowel quality (the user chooses by ear), and adds a trigger for "it mispronounces X".
- Tests: `selftest` checks that respellings are written to the user config (also from a read-only
  plugin copy), reach only the audio, respect the engine and can be disabled; new eval case
  `voiceover-pronunciacion-para-siempre`; two activation phrases.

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
