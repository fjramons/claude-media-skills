# Drama 3: install, tuning and licence

Fish Audio Drama 3 (MoE, 35B parameters, 3B active) runs locally through the community
`fish_drama3` port in [audio.cpp](https://github.com/0xShug0/audio.cpp) with GGUF packages from
[Jmica/Drama-3-GGUF](https://huggingface.co/Jmica/Drama-3-GGUF). The voiceover script only calls
an installed `audiocpp_cli`; on Linux it never downloads or builds anything. `${CLAUDE_PLUGIN_ROOT}` below
means the plugin folder shown in SKILL.md (the shell does not define it).

## Mac with Apple Silicon: on demand

```bash
uv run "$V" --install-drama            # after the user's yes: 17 GB, resumes if interrupted
"${CLAUDE_PLUGIN_ROOT}/scripts/media-cleanup" remove drama   # frees it; saved voices stay
```

It downloads audio.cpp's published Metal build (v0.9.9) and the Q2_K package, both pinned by
SHA-256, to `~/.cache/claude-media-skills/drama3`. Nothing has to be configured:
`VOICEOVER_DRAMA_BACKEND` is `metal` and `VOICEOVER_DRAMA_CPU_LAYERS` is `0` by default there, since
the processor and the GPU share one memory. Paths set by the user in `config.env` win, and that
installation is never deleted.

Measured on an M4 with 32 GB, Spanish: loading about 30 s, then about 2.8 s per second of audio; 19 GB
of memory at the peak (close heavy applications). Transcribing the result gave 1 wrong word in 20.
Macs with 24 GB or less, and Intel Macs, were not tested. The rest of this page is for Linux.

## Linux

Ask the user before starting: it takes a CUDA build (~10 min) and a 16-23 GB download. Keep both
in a folder of the user's choice for large AI models, not in `MEDIA_SCRATCH_DIR`.

## 1. Build audio.cpp (Linux, NVIDIA)

Needs git, CMake, a C++ compiler and the CUDA toolkit (`nvcc`).

```bash
D=/path/without/spaces/drama3          # the build fails if the source path has spaces
git clone --depth 1 https://github.com/0xShug0/audio.cpp.git "$D/src"
cmake -S "$D/src" -B "$D/src/build" -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES=native -DAUDIOCPP_MODEL_SET=custom -DAUDIOCPP_MODELS=fish_drama3
cmake --build "$D/src/build" --target audiocpp_cli -j "$(nproc)"
mkdir -p "$D/bin" && cp "$D/src/build/bin/audiocpp_cli" "$D/bin/"   # self-contained; src/ can go
```

- **Use the main branch.** The older `drama-3-native` branch cannot read current packages
  (`unknown precision 'iq3_xxs'`).
- **Paths with spaces** break the sentencepiece build (`invalid argument … -fmacro-prefix-map`).
  Build through a path without spaces (a symlink is enough) and move the binary afterwards.
- **GPU newer than the CUDA toolkit** (for example a Blackwell card, sm_120, with CUDA < 12.8):
  `native` fails. Use `-DCMAKE_CUDA_ARCHITECTURES=90-virtual` (PTX): the driver compiles it on
  the first run, which is then about 5x slower; later runs use the driver's cache.
- No `ninja`? Leave the default generator (Make).

## 2. Download a package

```bash
uv run --no-project --python 3.12 --with huggingface_hub hf download Jmica/Drama-3-GGUF \
  drama-3-backbone-8bit-experts-Q2_K.gguf LICENSE NOTICE --local-dir "$D/models"
```

| Package | Size | Use |
|---|---|---|
| `…-experts-Q2_K.gguf` | 15.9 GiB | 8-16 GB GPUs; tested on 8 GB: Spanish and English intelligible (WER ≈ 0-2 %) |
| `…-experts-Q3_K_S.gguf` | 18.9 GiB | 16 GB GPUs |
| `…-experts-Q4_K_S.gguf` | 22.9 GiB | 24 GB and more, best quality |

## 3. Configure the skill

```bash
MC="${CLAUDE_PLUGIN_ROOT}/scripts/media-config"
"$MC" set VOICEOVER_DRAMA_CLI "$D/bin/audiocpp_cli"
"$MC" set VOICEOVER_DRAMA_MODEL "$D/models/drama-3-backbone-8bit-experts-Q2_K.gguf"
"$MC" set VOICEOVER_DRAMA_CPU_LAYERS 34      # see tuning
```

| Key | Default | Meaning |
|---|---|---|
| `VOICEOVER_DRAMA_CLI` | *(none)* | `audiocpp_cli` with the `fish_drama3` model built in |
| `VOICEOVER_DRAMA_MODEL` | *(none)* | the `.gguf` package |
| `VOICEOVER_DRAMA_CPU_LAYERS` | `40` (Mac: `0`) | MoE expert layers kept in system RAM (0-40); fewer = faster, more VRAM |
| `VOICEOVER_DRAMA_BACKEND` | `cuda` (Mac: `metal`) | `cpu` works but is far slower |
| `VOICEOVER_DRAMA_THREADS` | CPU threads - 2 | CPU workers for the offloaded experts |

Then `voiceover.py --check` must print `drama: configured`, and a short sample with
`--voice drama:` must work.

## Tuning (measured, Q2_K, 8 GB laptop GPU, 124 GB RAM)

| CPU expert layers | Speed (generation time / audio time) | Peak VRAM |
|---|---|---|
| 40 | 2.1 | 5.4 GB |
| 34 | ~1.7 | 7.3 GB |
| 32 | 1.6 | 7.4 GB (no room for long sentences) |
| 30 | out of memory | |

Start at 40 and lower it while VRAM allows; leave ~0.8 GB free, because memory grows with the
reference clip and the sentence length. System RAM needed: about 11-12 GB. Each run also loads the
model (a few seconds) once, since all sentences go in one batch.

## Known limits

- Community port, "experimental": emotion cues can be stretched, words repeated or skipped, or a
  sentence can hit the generation limit (the script warns). Listen to the result.
- Spanish works but an English term inside a Spanish sentence may get English vowels: fix it with
  the pronunciation dictionary for engine `drama` (a written accent usually works, e.g.
  `Kubernétes`).
- Output is 44.1 kHz; the script converts to its usual 48 kHz, -16 LUFS.

## Licence (Fish Audio Community License 1.0)

- Free for research and non-commercial use, and for commercial use while the annual revenue of the
  user (and affiliates, and the client when producing for one) is below USD 500,000.
- Not allowed: offering it as a hosted speech service for third parties; imitating an identifiable
  person without consent; deceptive impersonation; removing watermarks; using it to train other
  generative models.
- A product that distributes it must show "Built with Fish Audio". The generated audio belongs to
  the user.
- Read the full `LICENSE` next to the package before commercial use.
