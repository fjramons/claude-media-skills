---
name: voiceover
description: Local text-to-speech for voice-over, narration and reading documents aloud, in Spanish, English and other languages, with Piper (CPU) and, on demand, Kokoro (GPU, more natural). Use it whenever the user says "read this to me", "turn this into audio", "I want to listen to this document/minutes/summary", asks for a voice-over, narration, an audiobook or a voice for a script, or when a video needs narration (Kdenlive edits, Blender videos or animations), even without saying "TTS" or "synthetic voice" - e.g. "léeme esto", "pásalo a audio", "ponle voz en off", "quiero escuchar estas minutas", "narra este guion". Saves MP3/WAV next to the original with per-sentence timings. Also use it to make test audio with known text for the `transcribe` skill.
---

# Voice-over: local text to speech

Shared rules for all media skills (language, configuration and folders, first-run setup,
improving the skills): `${CLAUDE_PLUGIN_ROOT}/references/common.md`. Read its section when it
applies. In particular, the **voice language comes from the user's context** (the language they
write in, or the language of the document), not from these English files.

## Script

`"${CLAUDE_SKILL_DIR}/scripts/voiceover.py"`, run with `uv run`. The path may contain spaces:
**always quote it**.

```bash
V="${CLAUDE_SKILL_DIR}/scripts/voiceover.py"
uv run "$V" --check                                          # status; run it first in a session
uv run "$V" document.md                                      # -> document.mp3 next to the original
uv run "$V" --text "Script..." --output <project>/audio/voiceover_01.wav
uv run "$V" --text "..." --voice F --language en --output f.wav   # English female voice
uv run "$V" --list                                           # default, favourite and installed voices
```

| Option | What for |
|---|---|
| `--voice M` / `--voice F` | The **default** male or female voice for the language. The normal case. |
| `--voice piper:en_US-joe-medium` / `--voice kokoro:af_heart` | A specific voice (see "Choosing a voice"). |
| `--language es\|en\|…` | Auto-detection only tells Spanish from English. Pass it for short or mixed texts, and for any other language (which then needs an explicit `--voice`). |
| `--speed 0.9` | Slower (calm narration) or faster (`1.1`). |
| `--format wav\|mp3\|opus` | Default: MP3 for documents; with `--text`, whatever the `--output` extension says. |
| `--project DIR` | Folder with its own `voices.json` that changes the default voices for that project only. If omitted, the output folder is searched. |
| `--sentence-pause S` / `--paragraph-pause S` | Pauses, 0.3 s and 0.7 s by default. |
| `--keep-old` / `--force` | If the output exists the script stops (exit 3). `--keep-old` renames the previous version to `_OLD` (preferred); `--force` overwrites. Ask before using `--force`. |

Output:
- mono 48 kHz audio normalised to **-16 LUFS**, which fits music and clips without retouching;
- `<output>.sentences.json` with `start`, `end` and `text` of each sentence, useful to sync
  subtitles, cuts or scenes;
- a final line `RESULT_OK {json}` with the path, duration and voice.

Markdown is cleaned: headings, links, code, tables (each row is read as one sentence) and
emphasis. Long texts are split into sentences and paragraphs.

## First use

If `--check` shows `setup: pending` or `STATUS` is not `ok`, follow `common.md` §3. It needs
`uv` and `ffmpeg` (with libmp3lame and libopus for MP3/Opus); Piper and its Python packages are
fetched by `uv` on first run. Record the outcome with
`"${CLAUDE_PLUGIN_ROOT}/scripts/media-config" setup-done voiceover "<limitations>"`.

| | Linux | macOS |
|---|---|---|
| ffmpeg | distribution package, or Homebrew | `brew install ffmpeg` |
| Piper | CPU, any machine | CPU, any machine |
| Kokoro device | `cuda` with an NVIDIA GPU, else `cpu` | `mps` on Apple Silicon, else `cpu` |
| Kokoro download | **~5.6 GB** on x86_64 (PyTorch with CUDA libraries, even without NVIDIA) | ~1-2 GB (estimate) |

## Voices

Voices are resolved in this order: `--voice` > the project's `voices.json` > the user's
`voices.json` > the plugin defaults (`scripts/voices.default.json`, read-only: never edit it).
The user's file lives in the config folder (`--list` prints its path, normally
`~/.config/claude-media-skills/voices.json`) and holds `default` (overrides per group),
`favourites` (per group, in order of preference) and `tried_not_chosen`.

| Group | Plugin default (Piper) |
|---|---|
| es male | `es_ES-davefx-medium` |
| es female | `es_ES-sharvard-medium#1` |
| en male | `en_US-joe-medium` |
| en female | `en_US-ljspeech-high` |

**Licences differ between voices.** The plugin defaults are safe for commercial use; others are
not (`en_US-ryan-high` is non-commercial, `en_US-amy-medium` unclear). If the user picks one of
those for commercial work, say so and offer a permissive voice. Details and alternatives
in `references/voices.md`.

### Choosing a voice
- **Use the defaults** without asking.
- **If the user hesitates or wants another one**, offer the **favourites** of that group first,
  in order (`--list`). To let them choose by ear, generate the same short sentence with each
  candidate in `MEDIA_SCRATCH_DIR/YYYYMMDD Voice samples/` and tell them what to listen for. Do
  not offer voices in `tried_not_chosen` unless they ask for more options.
- **When they like a new voice**, save it as a favourite (written to the user's config folder,
  never to the plugin):
  ```bash
  uv run "$V" --remember en_F kokoro:af_heart
  ```
  To change a **default**, edit `default` in the user's `voices.json` and move the previous
  default to `favourites`.
- **For one project**, create `<project>/voices.json`, e.g. `{"en_F": "kokoro:af_heart"}`.

### On-demand downloads and disk space
- **Another Piper voice** downloads itself when used (60-120 MB, a few seconds) into
  `~/.cache/piper-voices` (or `$PIPER_VOICES`).
- **A Kokoro voice** needs PyTorch and the model the first time (size per platform in the table
  above and in `--check`). If Kokoro is not installed, the script stops with exit 3 and says how
  much it is. **Ask the user, telling them the size**, and only on a yes repeat with
  `--install-kokoro`. Afterwards it runs on the GPU when there is one (~1 s per sentence on CUDA).
- **When a project that used non-default voices is finished**, offer to free the space:
  ```bash
  uv run "$V" --clean     # keeps only the default Piper voices and removes Kokoro entirely
  ```
  `--clean` finds the uv cache with `uv cache dir` and runs `uv cache clean --force` with a fixed
  list of Kokoro packages, because MCP servers run with `uvx` keep the cache locked. It does not
  touch the `transcribe` environment or anything else.

## Working with the other skills

**kdenlive (voice-over in an edit).** When an edit has narration, or the user gives a script, it
does not need to be asked for explicitly:
1. If the user did not write the script, **show it to them before** voicing it.
2. Voice each block into `<project>/audio/voiceover_NN.wav`.
3. Add them to the edit JSON's voice-over list (see the `kdenlive` skill). The music ducks by
   itself while the voice plays.
3b. Place the first voice-over about 1 s in, and a line tied to a shot change about 0.5 s after
   the cut.
4. Use `.sentences.json` to fit clip durations to the voice, or to make subtitles without
   transcribing: `python3 "${CLAUDE_SKILL_DIR}/scripts/sentences_to_srt.py" OUT.srt
   a.sentences.json@START b.sentences.json@START` builds the `.srt` with each clip's start.

**blender (narrating animations).** Generate the voice-over **before** rendering, because its
duration sets the length of the scenes. In post-processing, mix voice and music with ducking (see
the `blender` skill's overnight render reference), or edit in Kdenlive if more editing is needed.

**transcribe (test audio).** Voice a known text, transcribe it and compare:
```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/transcribe/scripts/wer.py" text.sentences.json transcript.json
```
Reference measurement: WER 3.9 % in Spanish (51-word minutes) and 0 % in English, with the
default voices and `large-v3-turbo`.

## Pronouncing acronyms and technical terms (Piper)
Piper reads some acronyms as a word and mangles compounds it does not know. Cases tested with
`en_US-ryan-high`:

| In the script | Heard | Write in the text to voice |
|---|---|---|
| AKS | "axe" | `A-K-S` (EKS and GKE were fine) |
| cutover | "queued over" | `cut-over` |

- **Before voicing a technical script**, look for acronyms and jargon and test the doubtful ones.
  Voice each variant into a separate WAV and transcribe **each one separately**. If you
  concatenate them, Whisper skips short sentences and you cannot tell which is which.
- **Do not mistake Whisper errors for voice errors.** "Velero" came out as "Valero" or "Bolero"
  because Whisper does not know the word; with `--prompt "Velero, Kopia"` the same voice is
  transcribed correctly. Try `--prompt` before changing how something is spelt.
- **Respelt text goes to the audio only.** After voicing, restore the normal spelling in the
  `text` of each sentence in `.sentences.json`: the timings do not change. That way subtitles and
  keyword searches keep working (for example Blender scripts that sync animations to words of
  the voice). The visible script stays as it was.

## Where to save
- **Documents:** the audio goes next to the original with the same name, wherever it is
  (including synced folders).
- **Voice-overs:** in the project's `audio/` folder.
- **Tests and samples:** in `MEDIA_SCRATCH_DIR/YYYYMMDD …` (`common.md` §2).

Do not leave large audio files anywhere else.
