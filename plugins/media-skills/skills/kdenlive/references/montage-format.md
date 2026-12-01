# Montage JSON → `kdenlive_project.py generate`

All times are in **seconds**. Paths can be relative to the folder where the `.kdenlive` is saved
(recommended) or absolute. Files written with the original Spanish keys (`perfil`, `clips[].archivo`,
`entrada`, `salida`, `fundido`, `encuadre: "rellenar"`, `titulos`, `musica`, `subtitulos`,
`locuciones`…) are still accepted.

```json
{
  "profile": {"width": 1920, "height": 1080, "fps": 25},

  "clips": [
    {"file": "media/normalized/square.mp4", "in": 3.2, "out": 9.0},
    {"file": "media/normalized/fountain.mp4", "in": 0, "out": 6, "crossfade": 1.0},
    {"file": "media/normalized/street.mp4", "in": 12, "out": 18,
     "volume_db": -6, "framing": "fill", "framing_x": -0.3},
    {"file": "media/normalized/screen.mp4", "in": 0, "out": 5, "mute": true}
  ],

  "titles": [
    {"text": "Holidays 2026", "start": 0.5, "duration": 3.5, "position": "center",
     "size": null, "color": "255,255,255,255", "fade": 0.5}
  ],

  "music": [
    {"file": "media/music.mp3", "start": 0, "in": 0, "out": null,
     "volume_db": -14, "fade_in": 2, "fade_out": 3}
  ],

  "subtitles": "transcript/montage.srt",

  "labels": {"music": "Música", "voice": "Voz", "titles": "Títulos", "subtitles": "Subtítulos",
             "sequence": "Secuencia 1", "sequences_folder": "Secuencias", "guide_category": "Categoría"}
}
```

## Clips (the main sequence, in order)

| Field | Meaning |
|---|---|
| `file` | Video, or video with audio. Use the **normalized** ones if the original was VFR, rotated or HDR. |
| `in`, `out` | Span of the source file. Without `out`, up to the end. |
| `crossfade` | Seconds of dissolve with the **previous** clip. The clip goes on the other video track (V1↔V2) and starts `crossfade` seconds before the previous one ends, so **the edit gets shorter** by that amount. At most half of either clip. The audio crosses with a fade-out and a fade-in. |
| `volume_db` | Gain of the clip's audio, e.g. `-6`. |
| `mute` | `true` to leave out the clip's audio. |
| `framing` | `"fit"` (default) shows it whole, with bars if the orientation changes. `"fill"` fills the frame cropping the rest: what a vertical short made from horizontal material uses. |
| `framing_x`, `framing_y` | With `fill`, move the crop between -1 and 1. 0 is the centre; -1 shows the left or top edge and 1 the right or bottom one. |

Without `crossfade`, the clip goes right after the previous one on the same track (hard cut).

## Titles (track "Titles", above everything)
- `position`: `top` / `center` / `bottom`. `size` in pixels. Default 1/12 of the short side, and
  it shrinks by itself if the text does not fit horizontally.
- `text` accepts `\n` to break lines. `color` is `R,G,B,A`. `fade` makes the title appear and
  disappear with transparency.
- Titles cannot overlap each other: they share a track.
- Title text is content: write it in the user's language.

## Music (track "Music")
- `start`: position in the edit. `in` and `out`: span of the file.
- Without `out`, the music lasts until the end of the edit, or until the file ends if shorter
  (`"to_end": false` disables this).
- `fade_in` and `fade_out` in seconds. `volume_db`: -12 to -18 is usual under voice; -6 to -10
  as the only sound; -16 to -20 when the clips keep their own sound and the user wants the music
  "quiet" or "in the background".
- If the music is shorter than the edit, the end is silent: tell the user and offer to loop it,
  trim the edit or fade the clips' own sound up.
- Several music pieces cannot overlap each other.

## Subtitles
`subtitles` points to an `.srt`, usually made with the `transcribe` skill. It becomes
`<project>.kdenlive.ass` with Kdenlive's style, sized to the resolution: bigger font and higher
bottom margin when vertical. It appears as an **editable subtitle track** in Kdenlive and is
burned in by the melt export.

**Mind the times:** an `.srt` generated from an original clip has that clip's times. To use it in
an edit with cuts, transcribe the **exported edit** (e.g. the draft) or shift the times.

## Labels
Names shown inside Kdenlive (tracks, sequence, bin folder, subtitle track, guide categories).
Defaults are English (`Music`, `Voice`, `Titles`, `Subtitles`, `Sequence 1`, `Sequences`,
`Category`). They are content: when the user works in another language, set `labels` to that
language (the example above is Spanish).

## Voice-overs
```json
"voiceovers": [{"file": "audio/voiceover_01.wav", "start": 1.0, "volume_db": 0}],
"music_ducking_db": -12
```
- The audio files come from the **`voiceover`** skill, normalized to −16 LUFS, and go on a "Voice" track.
- **Automatic music ducking:** while a voice-over plays, the music drops `music_ducking_db`
  (default −12 dB) with 0.3 s ramps. Voice-overs less than ~1 s apart count as one span. It is
  written as keyframes in the music's volume filter, so it can be retouched in Kdenlive. `0`
  disables it.
- With the `.sentences.json` from `voiceover` you can fit clip durations to the narration, or make
  an `.srt` without transcribing.
- Clips' own sound under narration: default `"volume_db": -12`; `"mute": true` if it is
  distracting (wind, traffic).
- Placement: start the first voice-over about 1 s in; a line tied to a shot change starts about
  0.5 s after the cut.
- Subtitles from narration: `voiceover/scripts/sentences_to_srt.py OUT.srt a.sentences.json@1.0
  b.sentences.json@15.5` builds one `.srt` with each voice-over's start in the edit.

## Structure it generates (in case it must be read or retouched)
MLT track order: black, Music, Voice, A2, A1, V1, V2, Titles. Audio from bottom to top, then video
from bottom to top. Crossfades are `luma` transitions (`kdenlive_id=dissolve`) between V1 and V2,
with `reverse=1` when the incoming clip is on V1. Each clip's effects (audio fades
`fadein`/`fadeout`, `volume`, `qtblend` for the framing, and `brightness` with `alpha=-1` for title
fades, labelled `fade_from_black`/`fade_to_black` in `kdenlive_id`) go as `<filter>` inside the `<entry>`, with `in`/`out` **in source-file time**.

## Real reference project
`assets/reference_26.08.kdenlive` (and its `.ass`) was made by hand in Kdenlive 26.08.3 (Spanish
UI) with 2 clips, a "Dissolve" composition, a title, music with a fade and a subtitle. Note: in it
the dissolve ended up on V1 and the music has a fade-out instead of a fade-in, because of how it
was made by hand. Use it to see how Kdenlive writes each element. If a generated project "changes
on open", compare with a copy saved by Kdenlive (see the traps in `SKILL.md`). Its clip paths
(`media/clip_A.mp4`, `media/clip_B.mp4`, `media/musica.wav`) are not shipped, so it cannot be
exported as it is; `root` was neutralised to `.` and its custom profile to `atsc_1080p_25`.
