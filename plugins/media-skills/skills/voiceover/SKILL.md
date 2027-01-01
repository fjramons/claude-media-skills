---
name: voiceover
description: Local text-to-speech for voice-over, narration and reading documents aloud, in Spanish, English and other languages, with Piper (CPU) and, on demand, Kokoro (GPU, more natural) or Fish Audio Drama 3 (expressive, emotion tags, cloned voices; user-installed). Use it whenever the user says "read this to me", "turn this into audio", "I want to listen to this document/minutes/summary", asks for a voice-over, narration, an audiobook or a voice for a script, or when a video needs narration (Kdenlive edits, Blender videos or animations), even without saying "TTS" or "synthetic voice" - e.g. "léeme esto", "pásalo a audio", "ponle voz en off", "quiero escuchar estas minutas", "narra este guion". Saves MP3/WAV next to the original with per-sentence timings. Also for expressive narration or a cloned voice - e.g. "que suene con más emoción", "usa mi voz". Also use it when a synthetic voice mispronounces a word or acronym and the user wants it fixed for the future - e.g. "lo pronuncia mal", "Kubernetes suena raro". Also use it to make test audio with known text for the `transcribe` skill.
---

# Voice-over: local text to speech

Shared rules for all media skills (language, configuration and folders, first-run setup,
improving the skills): `${CLAUDE_PLUGIN_ROOT}/references/common.md`. Read its section when it
applies. In particular, the **voice language comes from the user's context** (the language they

**Before finishing, leave nothing behind** (`common.md` §4): delete your own temporary files, ask
about anything doubtful, and if a result has a `cleanup` field, offer to delete that download.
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
| `--voice piper:en_US-joe-medium` / `--voice kokoro:af_heart` / `--voice drama:<saved voice>` | A specific voice (see "Choosing a voice" and "Drama 3"). |
| `--language es\|en\|…` | Auto-detection only tells Spanish from English. Pass it for short or mixed texts, and for any other language (which then needs an explicit `--voice`). |
| `--speed 0.9` | Slower (calm narration) or faster (`1.1`). |
| `--format wav\|mp3\|opus` | Default: whatever the `--output` extension says; without one, MP3 for documents and WAV with `--text`. |
| `--project DIR` | Folder with its own `voices.json` that changes the default voices for that project only. If omitted, the output folder is searched. |
| `--sentence-pause S` / `--paragraph-pause S` | Pauses, 0.3 s and 0.7 s by default. |
| `--seed N` | Drama 3 only: same seed + same voice = the same take; change it to get another take of a line. |
| `--no-pronunciations` | Ignore the pronunciation dictionaries for this run (see "Pronouncing acronyms and technical terms"). |
| `--keep-old` / `--force` | If the output exists the script stops (exit 3). `--keep-old` renames the previous version to `_OLD` (preferred); `--force` overwrites. Ask before using `--force`. |

Output:
- mono 48 kHz audio normalised to **-16 LUFS**, which fits music and clips without retouching;
- `<output>.sentences.json` with `start`, `end` and `text` of each sentence, useful to sync
  subtitles, cuts or scenes (always the original spelling, and `pronunciations` with the
  respellings applied to the audio);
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
| Drama 3 | user-installed (audio.cpp build + 16-23 GB model), see "Drama 3"; NVIDIA GPU with ≥ 8 GB recommended | Apple Silicon with 32 GB: on demand with `--install-drama` (17 GB). Not tested with less memory |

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
  uv run "$V" --clean-kokoro   # removes only Kokoro (what `media-cleanup remove kokoro` does)
  ```
  `--clean` finds the uv cache with `uv cache dir` and runs `uv cache clean --force` with a fixed
  list of Kokoro packages, because MCP servers run with `uvx` keep the cache locked. It does not
  touch the `transcribe` environment or anything else.

## Drama 3: expressive and cloned voices (optional)
Fish Audio Drama 3 sounds much more natural than Piper, follows emotion tags and can speak with a
cloned voice. It is **slow** (about 1.5-2x real time on an 8 GB laptop GPU, plus model load) and
on Linux the user installs it once; this skill does not download it there.

- **Not set up?** `--check` prints `drama: not configured`, and using a `drama:` voice stops with
  exit 3. Offer it only when the user wants more expressive narration or a cloned voice, tell them
  the cost (build + 16-23 GB) and, on a yes, follow `references/drama3.md` (install, then
  `media-config set VOICEOVER_DRAMA_CLI …` / `VOICEOVER_DRAMA_MODEL …`).
- **On a Mac with Apple Silicon** it is downloaded on demand: without it the script stops with exit 3
  and says the size (17 GB). Ask, and on a yes run `voiceover.py --install-drama` in the background
  (an interrupted download continues when repeated). Results then carry `cleanup`: **at the end of the
  session ask whether to free the space** and run `media-cleanup remove drama` or `keep drama`. The
  saved voices are never deleted. It takes about 3x real time plus half a minute to load, and about
  19 GB of memory: suggest closing heavy applications first.
- **Voices are saved references.** Each sentence is generated separately, so without a reference
  the voice may change between sentences. A saved voice is a 3-30 s clean clip plus its exact
  transcript, stored in the user's config folder:
  ```bash
  uv run "$V" --add-drama-voice narrator clip.wav "Exact words said in the clip."
  uv run "$V" --text "..." --voice drama:narrator --output <project>/audio/voiceover_01.wav
  ```
  To create one, voice a sample with `--voice drama:` (no name: no reference, for samples only)
  into `MEDIA_SCRATCH_DIR`, let the user listen, and save the one they like with its text. Then
  offer it as a favourite with `--remember`.
- **Cloning a real person's voice needs that person's consent.** Clone the user's own voice when
  they ask, or a voice they confirm they have permission to use; never imitate a public figure or
  someone who has not agreed. This is also a condition of the model's licence.
- **Tags** go in the text passed with `--text`: bracket cues such as `[sighs]`, `[laughs]`,
  `[pause]` and spans such as `<whisper>…</whisper>`, `<slow>…</slow>`. Tags may be written in the
  user's language. Markdown documents have their HTML tags removed, so tags only work with `--text`.
  Other engines would read them aloud: use them only with `drama:` voices.
- **Listen before using a take.** The model can stretch a reaction, repeat or skip words; the
  script warns when a sentence hits the generation limit. Re-voice a bad sentence with another
  `--seed`, or transcribe and check it (see "transcribe" below). Pronunciation fixes for this
  engine go in the dictionary with engine `drama`.
- **Licence:** Fish Audio Community License. Free for non-commercial use and for commercial use
  under USD 500,000 annual revenue; no hosted TTS service for others; a product that ships it shows
  "Built with Fish Audio". Mention it if the user plans commercial use. Details in
  `references/drama3.md`.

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

## Pronouncing acronyms and technical terms
Voices read some acronyms as a word, mangle compounds they do not know, or read an English
term with English vowels inside a Spanish sentence. The fix is to **respell the word in the
audio only**. Cases tested:

| Engine | In the script | Heard | Respelling |
|---|---|---|---|
| Piper (`en_US-ryan-high`) | AKS | "axe" | `A-K-S` (EKS and GKE were fine) |
| Piper (`en_US-ryan-high`) | cutover | "queued over" | `cut-over` |
| expressive LLM-based TTS, Spanish | Kubernetes | /kubernetis/ | `Kubernétes` (a written accent pushes Spanish vowels) |

**Pronunciation dictionary.** Respellings that will be needed again go in a dictionary, so every
later voice-over gets them without anyone remembering:
```bash
uv run "$V" --remember-pronunciation es Kubernetes "Kubernétes"          # every engine
uv run "$V" --remember-pronunciation en AKS A-K-S piper                  # only for Piper voices
```
- It is written to the user's config folder (`pronunciations.json`, path in `--list`), never to the
  plugin. A `<project>/pronunciations.json` with the same layout adds or overrides words for one
  project.
- Whole words, case-sensitive, per language; an entry can be per engine (`piper`, `kokoro`…,
  `*` for any other), because one voice may need a respelling that another does not.
- The script respells only what is sent to the voice: `.sentences.json`, subtitles and keyword
  searches keep the normal spelling (it lists what it applied under `pronunciations`).
- Save a respelling **when the user confirms by ear** that it sounds right. If only one engine
  mispronounces the word, save it for that engine.

**Finding the right respelling.**
- **Before voicing a technical script**, look for acronyms and jargon not yet in the dictionary
  and test the doubtful ones. Voice each variant into a separate WAV in
  `MEDIA_SCRATCH_DIR/YYYYMMDD …` and transcribe **each one separately**. If you concatenate them,
  Whisper skips short sentences and you cannot tell which is which.
- **Transcription cannot judge vowels.** Whisper writes the known word whatever the vowel quality
  (every Kubernetes variant came back as "Kubernetes"). Use it to check the word is still
  understood; let the user choose by ear among the variants that pass (written accent, `C` for
  `K`, hyphenated, syllables).
- **Do not mistake Whisper errors for voice errors.** "Velero" came out as "Valero" or "Bolero"
  because Whisper does not know the word; with `--prompt "Velero, Kopia"` the same voice is
  transcribed correctly. Try `--prompt` before changing how something is spelt.
- The visible script stays as it was. If you respell by hand instead of using the dictionary,
  restore the normal spelling in the `text` of each sentence in `.sentences.json` (timings do not
  change), so subtitles and Blender scripts synced to words keep working.

## Where to save
- **Documents:** the audio goes next to the original with the same name, wherever it is
  (including synced folders).
- **Voice-overs:** in the project's `audio/` folder.
- **Tests and samples:** in `MEDIA_SCRATCH_DIR/YYYYMMDD …` (`common.md` §2).

Do not leave large audio files anywhere else.
