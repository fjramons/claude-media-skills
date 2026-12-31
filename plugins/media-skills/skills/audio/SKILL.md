---
name: audio
description: Clean, repair, separate, master and mix sound recordings locally with DeepFilterNet, Demucs and ffmpeg - remove background noise, hiss, wind or mains hum from a voice, split a song or a video into voice and music (karaoke, instrumental, stems), raise or even out the volume to podcast, YouTube, Spotify or broadcast loudness, put music that lowers itself under a voice, and measure a recording (loudness, peaks, noise, silences). Works on audio files and on the sound of a video without touching the picture. Use it whenever a recording sounds bad, too quiet or noisy, or someone wants the voice or the music out of something, even without naming a tool - e.g. "clean up this interview", "there's a fan in the background", "remove the vocals", "make it as loud as a normal podcast", "add background music to this recording", "quítale el ruido a este audio", "se oye fatal", "se oye muy bajo", "sepárame la voz de la música", "súbele el volumen al vídeo", "ponle música de fondo a esta locución". Not for transcribing (transcribe), reading text aloud (voiceover), or cutting and assembling video (kdenlive).
---

# Sound recordings

`scripts/audio_ops.py` cleans, separates, masters and mixes. The original is never written, and
the result is measured (loudness, noise, length) before it is delivered.

Shared rules for all media skills (language, configuration and folders, first-run setup,
improving the skills): `${CLAUDE_PLUGIN_ROOT}/references/common.md`. Read its section when it
applies.

**Before finishing, leave nothing behind** (`common.md` §4): delete your own temporary files, ask
about anything doubtful, and if a result has a `cleanup` field, offer to delete that download.

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/audio_ops.py" check
python3 "${CLAUDE_SKILL_DIR}/scripts/audio_ops.py" analyze "/path/interview.wav"
python3 "${CLAUDE_SKILL_DIR}/scripts/audio_ops.py" clean "/path/interview.wav" -o "/path/interview clean.wav"
```

| The user wants | Command |
|---|---|
| To know what is wrong with a recording | `analyze FILE...` |
| Less background noise behind a voice | `clean FILE -o OUT [--strength light\|normal\|full] [--hum 50] [--highpass 80] [--mono left]` |
| Voice and music apart, a karaoke version, stems | `separate FILE -o DIR [--stems all] [--format mp3]` |
| The right volume for where it is published | `master FILE -o OUT --target podcast\|streaming\|broadcast [--voice]` |
| Music under a voice | `mix --voice V --music M -o OUT [--intro 3 --outro 4] [--music-level -6]` |

FILE may be a video. If OUT is also a video (`.mp4`, `.mov`, `.mkv`), the picture is copied without
re-encoding and only the sound changes; with an audio extension you get just the sound. Read
[`references/recipes.md`](references/recipes.md) for complete examples (podcast, phone video,
interview with one bad side), the limits of each engine and what to listen for.

## How to work

1. **`analyze` first.** Its `advice` says what is needed. `voice_over_noise` is how many dB the
   voice stands above the background: over 40 is clean, under 25 the noise is noticeable. It cannot
   tell noise from music, so ask or use the context when music may be playing.
2. **Do only what is needed, in this order: separate, clean, master, mix.** Cleaning a good
   recording makes it worse, and mastering before cleaning raises the noise too. Keep WAV between
   steps and use the final format in the last one.
3. **You cannot hear the result; the user can.** Report the measures before and after in plain
   words, name the file, and ask them to listen when it matters. For a long or important
   recording, first deliver about 30 seconds in two strengths and let them choose.
4. If the user says that the voice sounds metallic, under water or cut, go back to
   `--strength normal` or `light`: some background is more natural than a damaged voice.

`clean` is made for speech. It treats music, applause, laughter and birds as noise: if they
matter, do not use it. A clipped (distorted) recording or a lot of echo is not repaired; say so
instead of promising it.

## Where to save

Next to the original, with a descriptive suffix in the user's language, or where they say.
**Originals are never replaced.** If the output exists the script stops (exit 3): ask, or use
another name; `--force` only after a yes.

## Exit codes

`RESULT_OK {json}` is the last line on success. 1 failed; 2 wrong request; **3 needs the user's
decision**; 5 program missing. For a download, exit 3 gives its size: tell the user and repeat with
`--install` after a yes. DeepFilterNet is about 36 MB; Demucs, with PyTorch, is **several GB**, so
always ask before it, and offer to delete it afterwards. Relay the `WARNING` lines that affect the result.

## With the other skills

- **kdenlive:** clean and master the sound of the clips *before* assembling, and put the clean
  files in the project. Its projects already lower the music under a voice-over, so do not use
  `mix` for a video that is going to be edited there.
- **transcribe:** do **not** clean before transcribing. In our tests, with noise as loud as the
  voice, the errors stayed the same (1–2 %). Try it only if the transcript comes out bad.
- **voiceover:** its files are already clean and at podcast loudness. Use `mix` to add music.

## Rights

Separating a commercial song for study, practice or private use is fine to do. If the user is going
to publish the result, remind them in one line that the rights to the song still apply. Do not
help to pass off someone's isolated voice as their own words.

## Check and first use

`check` ends in `STATUS ok|degraded|missing`. Only ffmpeg is essential. If `setup:` is `pending`,
follow `common.md` §3 and record it with `media-config setup-done audio`. Without DeepFilterNet
(no build for the system, or the user does not want it), `--engine ffmpeg` reduces steady hiss
only; the script warns when it achieved nothing, and so should you.
