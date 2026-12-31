---
name: transcribe
description: Transcribe local audio or video to text with faster-whisper (NVIDIA GPU when available, CPU otherwise) and write, next to the original, clean text (.txt), subtitles (.srt and .vtt) and a JSON with per-word timings; from there, prepare summaries, minutes or key points. Use it whenever the user wants to know what is said in a recording, voice note, meeting, interview, podcast, lecture or video, or asks for subtitles, a transcript, minutes or a summary of something recorded, even without saying "transcribe" - e.g. "what does this audio say?", "get me the subtitles", "summarise this recorded meeting", "¿qué dice este audio?", "sácame los subtítulos", "resúmeme esta reunión grabada". Other skills such as `kdenlive` use it for subtitles and to propose cuts, and `voiceover` to measure accuracy.
---

# Transcribe audio and video

`scripts/transcribe.py` runs **faster-whisper**: on an NVIDIA GPU with CUDA when there is one,
otherwise on the CPU (int8, much slower). It runs with `uv`, which installs the dependencies in an
isolated, cached environment.

Shared rules for all media skills (language, configuration and folders, first-run setup,
improving the skills): `${CLAUDE_PLUGIN_ROOT}/references/common.md`. Read its section when it
applies.

**Before finishing, leave nothing behind** (`common.md` §4): delete your own temporary files, ask
about anything doubtful, and if a result has a `cleanup` field, offer to delete that download.

```bash
uv run --script "${CLAUDE_SKILL_DIR}/scripts/transcribe.py" "/absolute/path/recording.m4a"
uv run --script "${CLAUDE_SKILL_DIR}/scripts/transcribe.py" --check
```

The path may contain spaces: **always quote it**.

| Option | What for |
|---|---|
| `--formats txt,srt,vtt,json` | Choose which files to write. Default: all of them. |
| `--language es` | Force the language. Default: auto-detected. Force it for short or noisy audio, when detection fails, or when the context makes the language clear. |
| `--model large-v3-turbo` | The default model. `small` is lighter and less accurate. |
| `--output-dir DIR` / `--name BASE` | Change where and under which name outputs are saved. Default: next to the original, same name. |
| `--force` | Overwrite existing outputs. Without it the script refuses. |
| `--max-chars 32` | Shorter subtitle lines. Use it for vertical video: 9:16 fits about 32 characters. |
| `--device cpu` | Force the CPU. Normally leave `auto`: it uses CUDA if available, and if CUDA fails it falls back to the CPU and says so. |
| `--prompt "Kubernetes, Argo CD, Juan Pérez"` | Proper names and technical terms that must be spelled right. Use it if the user mentions them or if a first pass gets them wrong. |
| `--check` | Environment status (see below). |

The script detects the language and gives Whisper a well punctuated opening sentence in that
language. Without it, `large-v3-turbo` returns everything lower-case and unpunctuated, which
spoils paragraphs and subtitles.

It accepts any format ffmpeg understands, videos included (it extracts the audio). The last
output line is `RESULT_OK {json}`: output paths, language, device and compute type used, and speed
relative to real time. Read it to report to the user (in their language, `common.md` §1).

**Reference performance** (`large-v3-turbo`, mid-range NVIDIA GPU, RTX 5070 class): a 25-minute
meeting in English with several voices transcribes in about 30 s, plus ~70 s of loading the first
time, with about 4 % doubtful words versus 13 % with `small`. For meetings and interviews always
use `large-v3-turbo`. On the CPU expect roughly 1.5–3× real time for short clips and slower on long
ones: warn the user before long CPU jobs.

## Check and first use

`--check` reports uv and ffmpeg, whether CUDA is usable, the device and compute type `auto` will
pick, the model cache folder, whether the model is already downloaded, and the setup state; last
line `STATUS ok|degraded|missing` (exit 0 / 1 / 5). `degraded` means CPU only.

If `setup:` is `pending` or `STATUS` is not `ok`, follow the first-run setup in `common.md` §3.
Transcribe-specific points:

- **Needs** `uv` and `ffmpeg` (macOS: `brew install ffmpeg`; Linux: the distribution package, which
  needs administrator rights, so give the user the command instead of running it).
- **No usable GPU** (macOS, AMD, no NVIDIA driver): it works on the CPU, slower. Explain it, ask,
  and on a yes record `media-config setup-done transcribe "no-gpu"`.

| | Linux x86_64 + NVIDIA | macOS / other |
|---|---|---|
| Device | CUDA float16 (CUDA libraries come as Python wheels, ~1.5 GB in the uv cache) | CPU int8 |
| Speed | many times faster than real time | slower; fine for short clips |
| Optional | | On Apple Silicon, `mlx-whisper` is faster; suggest it only if the user wants speed. This skill does not use it. |

### Before the first run with a new model

Each model is downloaded from Hugging Face the first time it is used: `large-v3-turbo` is about
**1.6 GB**, `small` about 500 MB (on Linux with NVIDIA, the CUDA libraries add ~1.5 GB to the uv
cache). If `--check` (add `--model M` for another model) says `NOT downloaded`, **tell the user the
approximate size and ask** before running it. If space is a concern, propose `small`.

## Where to save

Outputs go **next to the original, with the same name**, also when it is in a synced folder:
users want the transcript beside the recording.

- **If files with those names already exist** (e.g. from an earlier transcription), do not use
  `--force` without asking. The preferred option is to rename the old ones with an `_OLD` suffix
  (`recording_OLD.txt`) and keep the new ones under the normal name.
- **Only for tests or comparisons** (another model, other settings), use
  `--output-dir "<MEDIA_SCRATCH_DIR>/YYYYMMDD <name>"` (`common.md` §2;
  `"${CLAUDE_PLUGIN_ROOT}/scripts/media-config" get MEDIA_SCRATCH_DIR`) and, when done, move next
  to the original whatever the user wants to keep. Nothing to keep stays in the scratch folder.
- Model caches are large: do not leave other heavy files in the home folder.

## Long files

More than about 20–30 minutes of audio: run the script in the background. It prints progress to
stderr every 10 s. On the GPU it runs many times faster than real time.

## After transcribing

- **Show an excerpt** of the `.txt` so the user can check the quality, above all proper names and
  technical terms. Whisper often gets those wrong.
- **Summary, minutes or key points:** read the `.txt` and write the result to
  `<name>.summary.md` next to the original (choose the file name in the user's language, e.g.
  `<name>.resumen.md` for a Spanish speaker). Write it in the user's language, whatever the audio
  language. Unless the user asks for another format, use:
  - Summary in one paragraph.
  - Key points.
  - Decisions and tasks, with owner when mentioned.
  - Open questions or issues.

  Do not invent what is not said. If the audio is unclear at some point, say so.
- **If a term is repeatedly wrong** (e.g. a misspelled brand), fix it with a replacement in the
  `.txt`, `.srt` and `.vtt`, and tell the user.

## For other skills

The `.json` holds `language`, `duration` and `segments[]`. Each segment has `start`, `end`,
`text` and `words[]`, with `start`, `end`, `word` and `prob` per word. Use it to find phrases,
detect silences between words and propose cuts; the `kdenlive` skill does so.

## Measuring accuracy

To check quality against a known text, generate the audio with the **`voiceover`** skill,
transcribe it and compare:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/wer.py" text.sentences.json audio.json   # → WER in %
```

`wer.py` counts a compound spelled differently ("Four score"/"Fourscore", "battle-field"/"battlefield")
as errors. When reporting the WER, look at the differing words and say how many are only spelling
variants. `wer.py` also reads plain `.txt`/`.md` references and the older `.frases.json` layout. Reference
values with the default `voiceover` voices and `large-v3-turbo`: about 2–4 % in Spanish and 0–4 % in
English (the English residue is spelling variants such as "Four score" → "Fourscore"). Real
recordings, especially with several voices, will be worse.

In technical texts WER rises because of differences that are not errors: numbers as digits ("45"
instead of "forty-five"), words joined or split ("pvMigrate", "BareMetal", "zero copy") and product
names Whisper does not know ("Velero" transcribed as "Valero").
- Before blaming the voice, transcribe again with `--prompt` and the terms from the script.
- Count as voice errors only those that persist. For example, Piper read "AKS" as "axe"; see
  "Pronunciation" in the `voiceover` skill.

## Limitations

- **It does not tell speakers apart** (no diarization). If the user needs it, explain that it
  could be added with pyannote, which requires a Hugging Face token.
- **Loud music or heavy noise lowers accuracy**, but do not clean the audio first by default: in our
  tests it did not reduce the errors. If the transcript comes out bad, try the `audio` skill (`clean`,
  or `separate` when there is music). The silence filter (VAD) is on by default. If
  whispered or very short phrases get lost, try `--no-vad`.
