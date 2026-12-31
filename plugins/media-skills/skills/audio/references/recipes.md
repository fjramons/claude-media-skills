# Recipes and limits

`AU` stands for `python3` and the full path of `audio_ops.py` shown in SKILL.md.

## Contents
- Podcast or interview · Phone video with noise · One side of the stereo is bad · Karaoke and
  stems · Music under a voice · Loudness targets · Engines and their limits

## Podcast or interview

```bash
AU analyze interview.wav
AU clean interview.wav -o "interview clean.wav"
AU master "interview clean.wav" -o "interview final.mp3" --target podcast --voice
```

`--voice` cuts the rumble under 70 Hz and evens out gently the difference between loud and quiet
phrases. If two people speak at very different volumes in the same track, it helps but does not
solve it.

## Phone video with noise

```bash
AU clean video.mp4 -o "video clean.mp4"
AU master "video clean.mp4" -o "video final.mp4" --target streaming --voice
```

The picture is copied, so it is quick and loses nothing. The sound is compressed twice in these two
steps; for the best quality, clean to `.wav` and let the video skill put it in the project.

## One side of the stereo is bad

If `analyze` says that one side is almost silent (a microphone connected to one channel), use
`--mono left` or `--mono right` in the first step. `--mono both` in `clean` joins the two sides.

## Karaoke and stems

```bash
AU separate song.mp3 -o stems --format mp3            # song_voice.mp3, song_music.mp3
AU separate song.mp3 -o stems --stems all             # voice, drums, bass, other
```

It also rescues a voice with music behind: separate and keep the voice. Traces of one part usually
remain in the other, above all with choirs and reverberation. An NVIDIA card is used if there is
one; on the processor count on roughly the length of the song.

## Music under a voice

```bash
AU mix --voice narration.wav --music theme.mp3 -o episode.mp3 --intro 4 --outro 6
```

The music repeats if it is short, and lowers itself while the voice speaks. `--music-level` sets the
music on its own against the voice (-6 dB by default; -12 is discreet), and `--duck` how much it
gives way (1 nothing, 20 a lot). With a video as output there is no intro or outro: the length is
that of the picture.

## Loudness targets

| `--target` | LUFS | Peak | For |
|---|---|---|---|
| `podcast` | -16 | -1 dBTP | podcasts, audiobooks, voice messages |
| `streaming` | -14 | -1 dBTP | YouTube, Spotify, social media |
| `broadcast` | -23 | -1 dBTP | television and radio in Europe (EBU R128) |

`master` applies one fixed gain and limits only the peaks, so it does not "pump". A warning says
when the limiter has to work hard; then a lower `--lufs` sounds better.

## Engines and their limits

Measured with synthetic voices in Spanish and English mixed with two real noises:

- **DeepFilterNet** (`clean`) gained about 8–14 dB of signal over noise, more the worse the
  recording was. `full` measured best; `normal` and `light` leave part of the background, which
  often sounds more natural. Its last release is from 2023, so the version and its checksum are
  pinned. `AUDIO_DEEP_FILTER` in the configuration points to another copy.
- **ffmpeg** (`--engine ffmpeg`) only helps with steady hiss; with real street and room noise it
  changed almost nothing.
- **Demucs** (`separate`) took a voice covered by music from 2 to 18 dB over the rest. The music was
  synthetic; real songs are harder.
