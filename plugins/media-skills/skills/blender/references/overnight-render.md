# Long unattended render (overnight)

For videos of several minutes or renders of many hours that the user wants to leave running on
their own. The goal: **nobody has to approve anything halfway** (neither the user nor Claude), and
the render keeps going even if the Claude session is closed. Worked example the numbers below
come from: a 120 s solar-system video (2880 frames, Cycles), driven by one script such as
`<project>/blender/scripts/solar_system.py`, with the project's own `CLAUDE.md` next to it.

In the commands below, `$SK` stands for `${CLAUDE_SKILL_DIR}/scripts` (quote it: it may contain
spaces).

## Contents
1. Overview
2. Phase A: attended
3. Phase B: unattended
4. Contract of the bpy script (flags and snippets)
5. Time budget: how to calibrate; GPU device
6. Mistakes that have already cost iterations
7. Narration (voice-over)

## 1. Overview

```
[user present]   downloads (one approval) → script → previews → animatic → calibration
                 → launch render_overnight.sh --detach, armed (the only Bash approval)
[Claude, alone]  reviews and fixes, calibrates and writes the GO file (Write, no Bash approval)
[night]          render_overnight.sh: resumable PNGs → MP4 encode → "FIN" in the log
                 post_render.sh: waits for "FIN" → optimize_video → archive copy
```

The trick is separating *launching the process*, which needs approval, from *giving it the start
signal*, which only requires creating a file. The permission is asked at the beginning, while the
user is there, and the remaining decisions (which engine, how many samples) are taken later without
bothering them.

## 2. Phase A: attended

1. **Design questions** at the start (style, duration/fps/resolution, engine, extras, hour
   budget). If the user is leaving, ask which rules to apply when deciding without them (for
   example "the highest-quality engine that fits in N hours").
2. **External resources in a single approval:** check that the URLs exist and present the closed
   list (name, URL, licence). Some servers send images as `text/html` and without
   `Content-Length` (e.g. solarsystemscope.com): check the magic bytes with
   `curl -sL URL | head -c 8 | xxd -p` (JPEG `ffd8ff`, PNG `89504e47`, TIFF `49492a00`). Keep the
   licences in a credits file (`CREDITS.md`, named in the user's language).
3. **One bpy script** with flags (§4), saved in `blender/scripts/`.
4. **Previews:** one frame per shot at 50 %, joined into a contact sheet reviewed with Read:
   `ffmpeg -i a.png -i b.png … -filter_complex "[0][1][2]hstack=3[a];…;[a][b]vstack" sheet.jpg`
5. **Animatic:** the whole video at 25 % in EEVEE with about 8 samples and no motion blur
   (minutes), already edited with texts and music. Review it as a strip of one image per second:
   `ffmpeg -i animatic.mp4 -vf "fps=1,scale=320:-1,tile=10x12" -frames:v 1 sheet.jpg`.
   Look for: camera going through objects (white or black flash), texts over bright areas,
   exposure jumps, empty shots.
   **Also review every caption for overlaps before the final render**, not only the one the user
   points out. At 320 px they are invisible. Do it like this:
   - Render one frame every ~5 s with `--preview`.
   - Join them 4 at a time (`xstack`, 2×2 at 960 px each).
   - Crop doubtful areas at full resolution.
   - Also look at the moments each animated caption appears: if it shows up and disappears between
     two samples, you will not see it.

   In an explainer video (an isometric Kubernetes migration), the user spotted one overlap and
   there were 8 more. Every late pass forces another render. See "Captions that overlap" in §6.
6. **Arm the launcher** with the user present:
   ```bash
   "$SK/render_overnight.sh" --detach "<script.py>" "<out>" <total_frames>
   ```
   It detaches itself (survives the session) and logs to `<out>/render_overnight.log`. And, if
   there is a post-process, the second watcher:
   ```bash
   "$SK/post_render.sh" --detach "<out>/render_overnight.log" "<out>/<video>.mp4" [COMMAND]
   ```
   (log: `<out>/post_render.log`; default command: the plugin's `optimize_video`). Both print
   `RESULT_OK {"pid": …}`. They resolve Blender, the Cycles device and the post-process command at
   start, so a missing tool fails now, while the user is there.
   Remind the user that the computer must be **plugged in and must not sleep** (on macOS, e.g.
   `caffeinate -i` in a terminal, or the Energy settings).

## 3. Phase B: unattended

- Finish review and calibration and create `<out>/GO` with Write: `cycles 1024`, `eevee 64`,
  `cycles 512 --threshold 0.01`…
- Confirm it started **in the same turn**: PNGs appear in `<out>/frames/` and the log says
  `GO received`.
  - Create `GO` with Write, in a separate call, never with `printf` in the same Bash command that
    launches the detached process. That once lost the file: the launcher sat 15 min waiting with
    the GPU idle, and it was the user who noticed.
  - Check the log again a minute later.
- **If you re-render after changing the script,** first move `frames/` aside (to `frames_OLD/`,
  or to the trash with `gio trash`/the Finder). The render is resumable and would skip the old
  PNGs. Also move deliverables aside with an `_OLD` suffix so the encode does not overwrite them.
- **To stop a render,** find the PIDs with
  `ps -eo pid,args | grep -E "render_overnight.sh|<script>.py --"` and `kill` by PID.
  - `pkill -f <pattern>` also matches your own command line: it kills your shell (code 144) and
    leaves the launcher alive.
  - Kill `render_overnight.sh` first. Otherwise it starts the next attempt as soon as Blender dies.
- **Do not edit a launcher while it runs:** bash reads a script as it executes it, and a change
  breaks it. The plugin's `render_overnight.sh`/`post_render.sh` are wrapped in a function so they
  are parsed whole at start, but a project launcher you write is not, unless you do the same. To
  change parameters, change the `.py` defaults (read when Blender starts) or the content of `GO`
  before creating it.
- In the morning: the log ends in `FIN` (and the post-process log in `POSTPROCESS_OK`). Check with
  `ffprobe` duration, resolution, fps and that there is an audio track.

## 4. Contract of the bpy script

Flags the templates expect: `--rebuild --engine E [--samples N] --render` and `--encode`.
Also useful: `--preview f1,f2`, `--animatic`, `--calibrate`, `--save` and `--threshold`.

**Resumable render** (PNG, never direct video: an interruption does not lose what was done):
```python
for f in os.listdir(fdir):                       # placeholders from an interrupted run
    p = os.path.join(fdir, f)
    if os.path.getsize(p) == 0:
        os.remove(p)
sc.render.filepath = os.path.join(fdir, "")      # → 0001.png, 0002.png…
sc.render.use_overwrite = False
sc.render.use_placeholder = True
bpy.ops.render.render(animation=True, scene=sc.name)
```

**Editing in the VSE** (texts, fades and music go here and not in 3D: changing them does not force
a re-render). Blender 5.x API: `sequence_editor.strips`, not `sequences`.
```python
sc = bpy.data.scenes.new("Edit"); se = sc.sequence_editor_create(); st = se.strips
img = st.new_image("Frames", os.path.join(fdir, files[0]), 1, 1, fit_method="FIT")
for f in files[1:]:
    img.elements.append(f)
img.blend_alpha = 0.0; img.keyframe_insert("blend_alpha", frame=1)        # fade from black
t = st.new_effect(name="Title", type="TEXT", channel=2, frame_start=25, length=144)
t.text, t.font_size, t.location = "Title", 82, (0.5, 0.2)                 # area without highlights
t.use_shadow = True; t.blend_type = "ALPHA_OVER"                          # fades with blend_alpha
snd = st.new_sound("Music", music_path, 5, 1); snd.frame_final_end = total + 1
snd.volume = 0.0; snd.keyframe_insert("volume", frame=1)
im = sc.render.image_settings; im.media_type = "VIDEO"; im.file_format = "FFMPEG"
ff = sc.render.ffmpeg; ff.format = "MPEG4"; ff.codec = "H264"; ff.audio_codec = "AAC"
sc.render.use_sequencer = True; sc.render.filepath = mp4_path; sc.render.use_file_extension = False
bpy.ops.render.render(animation=True, scene=sc.name)
```
The encode runs in an empty session (`bpy.ops.wm.read_factory_settings(use_empty=True)`), without
building the 3D scene. Texts you put on screen are in the user's language.

**Calibration:** render one warm-up frame (compiles shaders and BVH), then 3-4 representative ones
(including the heaviest shot); time each `render.render` with `time.time()` and print the mean and
the expected hours (`mean * total / 3600`).

## 5. Time budget and GPU device

Reference measured on an RTX 5070 Laptop (8 GB, OptiX), solar-system scene at 1080p with motion
blur. Other GPUs differ: always calibrate on the user's machine.

| Configuration | s/frame | 2880 frames |
|---|---|---|
| EEVEE 64 samples (simple scene, glowing orbs) | ~0.8 | — |
| Cycles 64 samples, adaptive 0.02 | ~3.9 | ~3.1 h |
| Cycles 256 samples, adaptive 0.02 | ~4.2 | ~3.4 h |
| Cycles 1024 samples, adaptive 0.006 | ~10 | ~8 h |
| Cycles 1024 samples, adaptive 0.004 | ~14 | ~11 h |

With adaptive sampling, raising `samples` barely changes anything: **`adaptive_threshold` is what
matters**. Leave a 30-40 % margin over the user's budget, because close-up shots take longer than
the mean (in the example, the Earth shot reached 22 s with 0.004).

**Cycles on the GPU.** `render_overnight.sh` exports `BLENDER_CYCLES_DEVICE` from the detected GPU:
`OPTIX` (NVIDIA), `METAL` (Apple Silicon) or `NONE` (CPU); `media-config set BLENDER_CYCLES_DEVICE …`
overrides it. The bpy script applies it after any `read_factory_settings` (which resets the
preferences):
```python
def setup_cycles_device(sc):
    want = os.environ.get("BLENDER_CYCLES_DEVICE", "NONE").upper()
    p = bpy.context.preferences.addons["cycles"].preferences
    for t in ([want, "CUDA"] if want == "OPTIX" else [want]):
        if t == "NONE":
            break
        try:
            p.compute_device_type = t
        except TypeError:            # device type not compiled in / other platform
            continue
        p.refresh_devices()
        devs = [d for d in p.devices if d.type == t]
        if devs:
            for d in p.devices:
                d.use = d.type == t
            sc.cycles.device = "GPU"
            sc.cycles.denoiser = "OPTIX" if t == "OPTIX" else "OPENIMAGEDENOISE"
            print("CYCLES_DEVICE", t)
            return t
    sc.cycles.device = "CPU"
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    print("CYCLES_DEVICE CPU")
    return "CPU"
```
Outside the launcher (previews, calibration), set the variable the same way or run
`check.sh --devices` to see what Blender detects. The warning `HIPEW initialization failed` is
harmless on NVIDIA machines.

## 6. Mistakes that have already cost iterations

- **Instance shadows in EEVEE:** thousands of rocks instanced with Geometry Nodes, with a very
  distant point light, left square blotches on planets 100 units away, even with no rocks nearby.
  Fix: `visible_shadow = False` on the source objects of the instanced collection.
- **Light falling off with distance:** with a central point light, distant objects end up 6-7
  stops darker. Animate `scene.view_settings.exposure` with the target's distance, and compensate
  the background with a driver `base * pow(2, -exp)` (variable `SINGLE_PROP`, `id_type="SCENE"`,
  `data_path="view_settings.exposure"`).
- **Transparent shells** (atmosphere, corona): multiply the emission by `1 - Backfacing`;
  otherwise the back face draws a lit ring on the dark side too. And a corona must not emit over
  the star's disc (limit by `Facing` > ~0.35), or it washes it out.
- **Rings and thin planes lit on one side only:** if the camera sees the unlit face, they vanish
  against the black background. Orient the axis so the lit face looks at the camera.
- **Camera paths with Bézier keyframes** between distant targets can go through objects. Add an
  intermediate sideways exit keyframe and review the transition seconds in the animatic.
- **AgX desaturates highlights:** a very intense emissive star comes out pink or white. Lower the
  shot's emission or exposure and saturate the texture colour.
- **Captions that overlap** (explainer video, isometric with a tilted orthographic camera):
  - **3D text and lines at the same screen height.** With the camera tilted by an angle `t` over
    the horizontal, a point's screen height is `y·cos t + z·sin t`. A caption slightly in front of
    and above an edge can land right on it. Compute that height for the caption and the nearby
    edges (frame, slab edge, cards) and place it in the gap, with a margin of about 0.2 units.
  - **Arrows and arcs.** Check where each one ends: the tip landed on the target object's caption.
    Put the caption on the side opposite to where the arrow arrives.
  - **Panels with specular shine.** They reflect a nearby title as a faint "ghost". Use matte
    panels (`Roughness` 1 and `Specular IOR Level` 0).
  - **Light text over bright geometry** (clouds, emissives). Put a dark matte plate behind it,
    facing the camera, and move the text forward so the geometry does not cut through it.
  - **Labels animated in mid-scene.** They may appear over another permanent caption. Find them a
    free gap in the shot: do not squeeze them into the little space left between two elements.

## 7. Narration (voice-over)

If the video has narration, generate it with the **`voiceover`** skill **before calibrating and
launching the render**: its duration, and the per-sentence timings in `.sentences.json`, set how
long each scene lasts. That avoids re-rendering hours because the voice does not fit.

```bash
uv run --script "${CLAUDE_PLUGIN_ROOT}/skills/voiceover/scripts/voiceover.py" \
    --text "Script of scene 1…" --output "$PROJ/audio/narration_01.wav"   # default voice; --voice F for a female one
```
Write the script in the language the user wants for the video (pass `--language` if it is not
the default).

In the post-process (after `--encode`, on the master and without overwriting it), mix the voice
with the music, ducking the music while the voice speaks (sidechain):

```bash
ffmpeg -i master.mp4 -i narration_01.wav -filter_complex \
 "[1:a]adelay=3000|3000,apad,aformat=channel_layouts=stereo,asplit=2[voice][sc];\
  [0:a][sc]sidechaincompress=threshold=0.02:ratio=8:attack=50:release=400[mus];\
  [mus][voice]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]" \
 -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 256k master_narrated.mp4
```
- `adelay=3000|3000` makes the voice start at second 3. With several narrations, concatenate them
  first with silences, or edit in Kdenlive (`kdenlive` skill, which takes voice-over tracks and
  also ducks the music).
- Tested on a 120 s solar-system render: the voice sits about 10 dB above the music, and the music
  returns to its level when the voice ends.
