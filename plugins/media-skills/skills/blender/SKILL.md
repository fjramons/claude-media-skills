---
name: blender
description: Work with the local Blender (5.x) from Claude Code, live on the open scene through the blender-mcp add-on or headless (`blender -b`) for batch renders and exports, saving results in the current project. Use it whenever the user wants to create, change or review anything in Blender (model objects, build scenes, materials, lights, cameras, animation), render images or videos, export models (glTF/GLB, FBX, OBJ, STL) or write bpy scripts, even without saying "Blender" - e.g. "3D scene", "render this", "make me a 3D model", ".blend", "renderiza esta escena", "hazme un modelo 3D", "exporta esto a GLB". Also use it for long videos or animations that must render on their own (overnight, unattended, with retries and video post-processing) - e.g. "leave it rendering overnight", "déjalo renderizando toda la noche".
---

# Blender from Claude Code

There are two ways to work with the user's Blender. Many tasks combine both: for example, design
live and then render or export headless.

| Route | When |
|---|---|
| **Live (MCP)** | Model or retouch the scene the user has open and see the changes in the viewport. Fast visual iteration. |
| **Headless (`blender -b`)** | Final renders, animations, exports, processing many `.blend` files, anything that must be reproducible. Blender does not need to be open. |

Shared rules for all media skills (language, configuration, folders, first-run setup, improving
the skills): `${CLAUDE_PLUGIN_ROOT}/references/common.md`. Read its section when it applies.

**Before finishing, leave nothing behind** (`common.md` §4): delete your own temporary files, ask
about anything doubtful, and if a result has a `cleanup` field, offer to delete that download.

## Scripts

Scripts live in `${CLAUDE_SKILL_DIR}/scripts/`. The path may contain spaces: **always quote it**.

| Command | What for |
|---|---|
| `"${CLAUDE_SKILL_DIR}/scripts/check.sh"` | Status: Blender version, GPU → Cycles device, MCP add-on, setup. Run it first in a session. `--devices` also lists the Cycles devices Blender really sees. |
| `"${CLAUDE_SKILL_DIR}/scripts/blender.sh" ARGS…` | Runs the Blender `env_detect` finds (Flatpak, native, snap, AppImage, Blender.app). Use it instead of a bare `blender`. |
| `python3 "${CLAUDE_SKILL_DIR}/scripts/bmcp.py" …` | Fallback client for the MCP add-on socket (`get_scene_info`, `exec FILE.py`, `ping`). |
| `"${CLAUDE_SKILL_DIR}/scripts/render_overnight.sh" --detach …` | Unattended long-render launcher (waits for a `GO` file). |
| `python3 "${CLAUDE_SKILL_DIR}/scripts/object_library.py" search\|show\|get …` | Finds a ready-made object in four free libraries and fetches only that one. Read `references/object-libraries.md` first. |
| `"${CLAUDE_SKILL_DIR}/scripts/post_render.sh" --detach …` | Post-process after the launcher finishes (default: the plugin's `optimize_video`). |

## First use and platforms

If `check.sh` shows `setup: pending` or `STATUS` is not `ok`, follow the first-run setup in
`common.md` §3. Blender-specific points:

- **Version:** the notes below assume **Blender 5.0 or newer**. With an older one, warn the user
  that API details (actions with layers, `strips`, Eevee identifier…) differ; continue only if they
  accept (`old-blender` limitation).
- **Install hints.** Linux: `flatpak install --user flathub org.blender.Blender` (or the
  distribution/snap package they already use). macOS: `brew install --cask blender`.
- **No NVIDIA or Apple GPU:** Cycles runs on the CPU and is much slower; say so and record
  `no-gpu` if they accept.
- **MCP add-on:** only needed for the live route; see "MCP add-on" below.

| | Linux | macOS |
|---|---|---|
| Blender binary | `env_detect blender` → `run` (Flatpak: `flatpak run org.blender.Blender`); `blender.sh` handles it | `Blender.app/Contents/MacOS/Blender` |
| Cycles GPU | NVIDIA → `OPTIX` (fallback `CUDA`); otherwise CPU | Apple Silicon → `METAL`; Intel Mac → CPU |
| Flatpak file access | If Blender cannot see the project folder, propose (ask first) `flatpak override --user --filesystem="<project>" org.blender.Blender` | n/a |
| Detached renders | `setsid` (via `detach`) | `nohup` (via `detach`); keep the Mac awake (`caffeinate -i`) |

Override the binary with `BLENDER_BIN` and the Cycles device with `BLENDER_CYCLES_DEVICE`
(`OPTIX`, `CUDA`, `METAL`, `HIP`, `NONE`) through `media-config` if detection is wrong.

## Check measurements

A gap of a few millimetres, a wrong size or a mesh that is not closed is easy to miss in a render.
`scene_check.py` measures the scene and only reads it:

```bash
"${CLAUDE_SKILL_DIR}/scripts/blender.sh" -b "/path/scene.blend" --python "${CLAUDE_SKILL_DIR}/scripts/scene_check.py" -- "/path/parts.json"
```

- **The user gave measurements** (furniture, a device, a part to build or print): write
  `parts.json` with each part, its size and what it is attached to, check that the sums add up,
  build from it and compare. Object names must match the part names:
  ```json
  {"unit": "cm", "tolerance": 0.1, "ground": true, "parts": [
    {"name": "top", "size": [120, 60, 3]},
    {"name": "leg_1", "size": [5, 5, 72], "attached_to": "top"}]}
  ```
  The other options (rotated parts, open meshes, triangle budget) are in the script's header. Fix
  what it reports instead of raising the tolerance, and tell the user the result.
- **Before exporting for 3D printing or another program:** run it without a list. It reports sizes,
  open meshes, loose vertices and unapplied scales.
- Not needed for abstract scenes, quick tests or objects where only the look matters.

## Characters

For anything with a skeleton (a figure, an animal, a mascot, a walk cycle), read
`references/characters.md` first: automatic weights can fail without any error. Check the result
with `rig_check.py`, which only reads the scene:

```bash
"${CLAUDE_SKILL_DIR}/scripts/blender.sh" -b "/path/character.blend" --python "${CLAUDE_SKILL_DIR}/scripts/rig_check.py" -- [--loop] [--feet foot.L,foot.R]
```

## Where results go

Everything you generate goes in the **current project** (the session's working directory), not a
fixed folder:

```
<project>/
├── blender/scripts/   # reusable bpy scripts
├── renders/           # PNG / videos
└── exports/           # glb, fbx, obj, stl
```

Create folders only when needed. If the project already has its own structure (for example
`assets/models/`), respect it. If the session has no project folder, follow the folder rules in
`common.md` §2 (scratch folder for throw-away tests, `MEDIA_KEEP_DIR` for work to keep; ask if
unclear).

Always pass **absolute paths** to Blender. Neither the open Blender nor a headless process has the
project as its working directory, so a relative path ends up somewhere unexpected.

But **do not write the project path by hand** into project files: the user wants to be able to
move or rename the folder without touching anything. Compute it from the file's own location:
- **bpy scripts** (in `blender/scripts/`): `PROJECT` = three `dirname` of
  `os.path.abspath(__file__)`. Blender sets `__file__` with `blender -b --python`. Live,
  `bmcp.py exec` prepends it for you. With `execute_blender_code`, start the code with
  `__file__ = "<script path>"`. If `__file__` is missing, the script must fail with a clear
  message, never guess. Typical helper:
  ```python
  def _project_root():
      if "__file__" not in globals():
          raise SystemExit("set __file__ to this script's path first")
      return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
  ```
- **`.sh` launchers:** `OUT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"`, or take paths as
  arguments, as the templates do.
- **`.blend`:** `save_as_mainfile` makes every path relative to the `.blend`
  (`relative_remap=True`). That is fine for project textures and audio (`//../assets/...`), but it
  breaks system files such as fonts in `/usr/share/fonts`, which become `//../../../../../usr/...`
  and break when the folder depth changes. If the only external files are system files, save with
  `relative_remap=False`.
- **Check:** copy the project to another path with another name (in the scratchpad), run a
  `--preview` from the copy and confirm the PNG is written inside the copy, not the original.
  `grep -rn "<absolute project path>"` over `*.py`, `*.sh` and `*.md` must find nothing.

## MCP add-on

The live route uses **blender-mcp** ("MCP for Blender"): a Blender add-on that opens a socket on
`127.0.0.1:<BLENDER_MCP_PORT>` (default 9876), plus the MCP server Claude Code talks to (tools
`mcp__blender__*`). Installing either is a change to the user's setup: ask first (`common.md` §3).

- **Add-on:** in Blender, Edit → Preferences → Add-ons → ⌄ menu → Install from Disk…, choose the
  add-on file from the blender-mcp project. Then in the 3D view press **N** → **MCP for Blender**
  tab → **Connect to MCP server**. If the port is changed in that panel, store the same value with
  `media-config set BLENDER_MCP_PORT …`.
- **Two add-ons, one port:** Blender's own MCP add-on (Blender Lab) and the community one this skill
  uses are both reported to listen on 9876. If the connection is refused or the tools answer
  strangely, check that only one of them is enabled.
- **Telemetry:** the add-on/server may send usage telemetry. On first setup tell the user and
  offer to turn it off with the MCP tool `disable_telemetry`; record their answer in the setup.
- **Paid generators:** `generate_3d`, `generate_image` and `generate_video` (and similar
  generators) can cost the user money, credits or monthly quota. Use them **only when the user
  explicitly asks** for a generated asset/image/video. Prefer building with bpy or the free asset
  libraries (`search_assets` + `import_asset`: Poly Haven, Sketchfab, Poly Pizza).
  Without the add-on, or for real-scale furniture, kitchen, workshop and shop products, search Poly
  Haven, NVIDIA SimReady, Amazon Berkeley Objects and Google Scanned Objects at once and fetch one
  object: `references/object-libraries.md`.

## Live route

1. **Check the connection.** Call `get_addon_status` and `get_scene_info` (usually
   `mcp__blender__get_scene_info`).
   - If the `mcp__blender__*` tools are not in the session (for example, the MCP was registered
     after the session started), use the fallback client, which talks to the same add-on:
     ```bash
     python3 "${CLAUDE_SKILL_DIR}/scripts/bmcp.py" get_scene_info
     python3 "${CLAUDE_SKILL_DIR}/scripts/bmcp.py" exec "/absolute/path/script.py"
     ```
   - If the connection fails, the add-on is not connected: tell the user to press **N** in the
     3D view → **MCP for Blender** tab → **Connect to MCP server**. The UI may be in another
     language; describe the place (sidebar of the 3D view, the add-on's tab) rather than relying
     only on English labels.
2. **Protect the user's work.** The open scene is theirs. For a test or something built from
   scratch, create a new scene (`bpy.data.scenes.new("…")` and `bpy.context.window.scene = sc`)
   instead of deleting objects. Ask before deleting or overwriting anything you did not create. To
   save, use `bpy.ops.wm.save_as_mainfile(filepath=…, copy=True)` with a project path; never
   overwrite their `.blend` without permission.
3. **Work in pieces.** Several small code blocks are better than one huge one: if something fails,
   you know which part was applied. Make each block idempotent (safe to re-run without
   duplicating anything), for example by deleting and recreating what the block itself creates.
4. **Check visually.** After a visual change, use `look` (older add-on versions:
   `get_viewport_screenshot`), or render a small PNG into `renders/` and open it with Read. Make
   sure the result looks like what was asked before calling it done. A smaller `max_size` keeps
   long sessions cheap. So the user sees the same thing, set the 3D view to Rendered shading and
   look through the camera:
   ```python
   for a in bpy.context.window.screen.areas:
       if a.type == "VIEW_3D":
           a.spaces.active.shading.type = "RENDERED"
           a.spaces.active.region_3d.view_perspective = "CAMERA"
   ```
5. **If the result is worth it, save the script** in `blender/scripts/` so it can be reproduced
   headless.

## Headless route

```bash
"${CLAUDE_SKILL_DIR}/scripts/blender.sh" -b ["/path/scene.blend"] --python "/path/script.py" -- arg1 arg2
"${CLAUDE_SKILL_DIR}/scripts/blender.sh" -b --factory-startup --python-expr "import bpy; print(bpy.app.version_string)"
```

- Read arguments with `args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []`.
- When starting from scratch, begin with `bpy.ops.wm.read_factory_settings(use_empty=True)`.
- To filter Blender's output, print your own marker (for example `print("RESULT_OK", path)`) and
  `grep` for it.
- Run long renders (animations, high-quality Cycles) in the background. If they take hours or the
  user is leaving, follow "Long or unattended renders".

Default render settings:
- **Preview:** Eevee, 640×360, `view_transform = "AgX"`.
- **Final:** the resolution the user asks for. Eevee to iterate; Cycles when quality matters
  (shadows, terminators, atmospheres). On a recent GPU, Cycles is much faster than people assume
  (about 4 s per 1080p frame for a space scene with OptiX on an RTX 5070 Laptop): measure before
  ruling it out for time. Select the device from `BLENDER_CYCLES_DEVICE` (see
  `references/overnight-render.md` §5).

Exports (all to `exports/` with absolute paths):
- glTF/GLB: `bpy.ops.export_scene.gltf(filepath=…, export_format="GLB")`
- FBX: `bpy.ops.export_scene.fbx(filepath=…)`
- OBJ: `bpy.ops.wm.obj_export(filepath=…)`
- STL: `bpy.ops.wm.stl_export(filepath=…)`

## Long or unattended renders

For videos of several minutes or renders of hours, especially if the user wants to leave them
overnight, read `references/overnight-render.md` before starting. Summary:

1. **With the user present:** design and hour-budget questions, downloads approved in one step,
   previews, a full low-resolution **animatic** to review camera and texts, and a **calibration**
   that measures the real seconds per frame.
2. **Arm the launcher** `render_overnight.sh --detach` while the user is there: it is the only
   command that needs approval. It waits for the `GO` file.
3. **Without the user:** finish the review, choose engine and samples from the calibration, and
   create `GO` with Write. The render goes to resumable PNGs, with up to 3 attempts; then it builds
   the MP4 and writes `FIN`.
4. **Optional post-process:** `post_render.sh --detach` waits for that `FIN` and runs, by default,
   the plugin's `optimize_video`.

The key is separating *launching* (needs permission) from *giving the start signal* (just creating
a file), so nobody has to approve anything in the middle of the night. Never edit a `.sh` launcher
of your own while it runs: bash reads it as it goes and the change breaks it (the plugin's
launchers are protected against this, project scripts usually are not).

Before launching the final render, review every caption of the whole video one by one for overlaps
with lines, arrows, edges or other texts. After creating `GO`, check in the log that the render
really started. Both have already cost a repeated render: see §2 step 5, and §§3 and 6 of
`references/overnight-render.md`.

## Narration and voice-over

If a video or animation has narration, use the **`voiceover`** skill without waiting for the user
to name it. Generate the voice **before** the render, to fit scene lengths to it. Mixing it with
the music (with ducking) happens in the post-process: see "Narration" in
`references/overnight-render.md`.

## Known traps of Blender 5.x (and of a localised UI)

These have failed before. Keep them in mind to avoid wasted iterations:

- **The UI may be in any language, and new data names can be translated.** With "Translate New
  Data Names" enabled (common in non-English setups), a new material creates its node as, e.g.,
  `"BSDF Principista"` instead of `"Principled BSDF"`, and `nodes["Principled BSDF"]` raises
  `KeyError`. Always look nodes up **by type** and sockets by `identifier`:
  ```python
  def bsdf(mat):
      return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
  def sock(node, ident):
      for test in (lambda s: s.identifier == ident, lambda s: s.name == ident):
          for s in node.inputs:
              if s.enabled and test(s):
                  return s
      raise KeyError(ident)
  sock(bsdf(m), "Base Color").default_value = (1, 0, 0, 1)
  ```
  Filter by `enabled` and accept `name` too: nodes like Mix have sockets duplicated per data type
  (`A_Float`, `A_Color`…) and only one is active. The same applies to the world background
  (`type == "BACKGROUND"`) and any other node or data created by default. Objects and data you
  create with an explicit name are not translated. When telling the user where something is in the
  UI, remember their menus may not be in English.
- **Read enum identifiers, never hard-code them from memory**, e.g.
  `[i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["file_format"].enum_items]`.
- **Render engine:** in 5.x the Eevee identifier is `"BLENDER_EEVEE"`, not `BLENDER_EEVEE_NEXT`.
  That enum list does not include `CYCLES` (an add-on registers it), although
  `scene.render.engine = "CYCLES"` works: assign it inside `try/except TypeError` (the message
  lists the valid engines).
- **Material colours go on shader node inputs;** `material.diffuse_color` only affects the
  viewport.
- **Never compare nodes, sockets or data with `is`:** every access creates a different Python
  wrapper. `n is not out` is always true, so a clean-up loop also deleted the output node. Compare
  by `name`.
- **Actions use layers:** `action.fcurves` no longer exists. To animate, use
  `obj.keyframe_insert(...)`. To change interpolation, walk the curves like this:
  ```python
  for layer in action.layers:
      for strip in layer.strips:
          for cb in strip.channelbags:
              for fc in cb.fcurves:
                  for k in fc.keyframe_points: k.interpolation = "LINEAR"
  ```
- **`bpy.ops` operators depend on context.** Live, code runs in the add-on's context. To create
  geometry, the data API (`bpy.data.meshes.new` + `bmesh`, `bpy.data.objects.new`,
  `collection.objects.link`) is more reliable than the `primitive_*_add` operators.
- **Imported or generated models arrive at arbitrary scale:** use their bounding box to size them
  and put them on the ground.
- **If some API does not match what you remember,** check it first with
  `blender.sh -b --factory-startup --python-expr "…"`. It is fast and avoids blind errors in the
  user's scene.

## Closing the task

Summarise what was created and where: the scene name and the paths of renders, exports and
scripts. Say what was checked visually and what was not.
