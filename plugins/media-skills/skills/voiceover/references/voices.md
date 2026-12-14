# Voices: defaults, licences and alternatives

Licences as published in each voice's `MODEL_CARD` in
[rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) (checked 2026-12-01). The
card states the licence of the **dataset** the voice was trained on, which is what limits how the
generated audio may be used. Re-check the card before publishing commercial work.

## Plugin defaults

Chosen so that the defaults are safe for commercial use.

| Group | Voice | Dataset licence | Commercial use |
|---|---|---|---|
| `es_M` | `piper:es_ES-davefx-medium` | CC0 | Yes |
| `es_F` | `piper:es_ES-sharvard-medium#1` | CC BY 3.0 (Sharvard corpus, Univ. of Edinburgh) | Yes, with attribution |
| `en_M` | `piper:en_US-joe-medium` | CC0 | Yes |
| `en_F` | `piper:en_US-ljspeech-high` | Public domain (LJ Speech) | Yes |

The model cards of several voices say they need Piper 1.5 or later (the script pins
`piper-tts>=1.5,<2`).

## Other voices worth knowing

| Voice | Dataset licence | Commercial use |
|---|---|---|
| `piper:en_US-ryan-high` | **CC BY-NC-SA 4.0** (RyanSpeech) | **No** (non-commercial, share-alike) |
| `piper:en_US-amy-medium` | **Unclear**: the card says "See URL" (MycroftAI/mimic3-voices), which publishes no `amy` licence | Unclear |
| `piper:en_US-john-medium`, `piper:en_US-norman-medium` | Public domain (LibriVox) | Yes |
| `piper:en_US-kristin-medium` | Public domain (LibriVox) | Yes |
| `piper:en_US-hfc_male`, `piper:en_US-hfc_female` | CC BY-NC-SA 4.0 | No |

If the user's work is commercial (a monetised channel, a client's video), say so before using a
non-commercial or unclear voice (such as `en_US-ryan-high` or `en_US-amy-medium`) and offer a
permissive one. To make one the
user's default, write it under `default` in the user's `voices.json` (see SKILL.md).

## Kokoro

`hexgrad/Kokoro-82M`: Apache-2.0 (model and voices). Usable commercially.

## Drama 3

Fish Audio Community License 1.0: free for non-commercial use and for commercial use under
USD 500,000 annual revenue; a product that ships it shows "Built with Fish Audio". A cloned voice
needs the consent of the person it belongs to. Details in `drama3.md`.
