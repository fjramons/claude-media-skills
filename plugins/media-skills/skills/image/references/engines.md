# Programs: which one, how to install it, limits

| Program | Used for | Install (Linux) | macOS |
|---|---|---|---|
| GIMP ≥ 3.0 | `edit`, `batch`, `compose` | `flatpak install --user flathub org.gimp.GIMP` | `brew install --cask gimp` |
| darktable with `darktable-mcp` (5.8 tested) | `develop` | `flatpak install --user flathub org.darktable.Darktable` | the `.dmg` from https://github.com/darktable-org/darktable/releases (see below) |
| Upscayl | `upscale` | `flatpak install --user flathub org.upscayl.Upscayl` | `brew install --cask upscayl` |
| PhotoCraft (early version) | `erase`, `psd`, MCP | bundle from https://github.com/storytold/photocraft/releases, then `flatpak install --user FILE` | the `.dmg` for your processor from its releases |
| rembg | `cutout` | nothing: `uv` brings it on first use | the same |

The Flatpak builds are recommended on Linux because the script can close them to a single folder
without network. Native builds use bubblewrap; without it the script stops with exit 4 until the
user accepts `no-sandbox` (`media-config setup-done image "no-sandbox"`).

On macOS every program runs inside `sandbox-exec` (`scripts/lib/macos.sb`): no network, none of the
user's folders, and no starting other applications. Notes for macOS:

- **darktable 5.8.0 cannot be used yet.** Its macOS package was published without `darktable-mcp`
  (fixed by the project after that release), so `develop` stops with exit 5 and `check` says so. It
  needs a later version. The package is not notarised by Apple: the first time, the user has to
  approve it in System Settings > Privacy & Security. Never remove that protection for them.
- Upscayl uses its own models, from inside the application. Tested with 2.15.0 on Apple Silicon.
- The default bold font is Avenir Next Bold: DejaVu is not on a Mac, and macOS translates the style
  names of most fonts, so take names from `image_ops.py fonts`.

## Why this split

From a comparison with the same photos, files and tasks:

- **GIMP** is mature and completed everything, but writes PSD text as pixels.
- **PhotoCraft** is faster and keeps PSD text, adjustment layers and styles editable, and has
  content-aware fill; it is an early version, so nothing essential depends on it. For
  background removal it tied with rembg, two photos each: see below.
- **darktable** has the widest camera support and a stable release. The script uses its bundled MCP
  server only inside the sandbox, to set modules by name.
- **Upscayl** recovers visibly more detail than plain resizing. It *invents* plausible texture: do
  not use it to read a number plate, a face or a document, and say so if asked.

## `cutout` models

`isnet-general-use` (179 MB) is the default. `birefnet-general-lite` (225 MB) may do better with
hair and fine detail but is slower, `birefnet-portrait` (973 MB) is for people, `u2netp` (5 MB) for
very modest computers. `photocraft` uses PhotoCraft instead of rembg, with no download.

The person who reviewed the comparison preferred each program in two photos of four, so
`cutout --compare` runs both:

| | Tends to do well | Tends to fail |
|---|---|---|
| rembg | people, hair, a detailed or natural background | loses what goes with the subject: collar, harness, stem, the branch it stands on |
| PhotoCraft | the whole subject with its accessories, on a smooth or blurred background | leaves pieces of a detailed background; rougher edges |

These are hints from few photos, not rules: look at `compare.jpg`. `agreement_pct` near 100 means
that both kept the same, so either will do (rembg has the smoother edges); below about 90 they
disagree on something visible. If both fail, try another rembg model with `--compare --model`.

## Limits of `erase`

It stops and asks when the box covers more than 25 % of the picture, or more than 5 % with a lot of
detail around it. In the comparison, a box of 3 % beside a branch on a blurred background came out
well, and a parked bicycle covering 14 % in front of a shop window with graffiti became a collage of
windows and paint.

## `upscale` models

`upscayl-standard-4x` for photos, `digital-art-4x` for drawings and anime, `high-fidelity-4x` for a
softer result, `upscayl-lite-4x` for speed. It needs a GPU with Vulkan. Enlarge before adding
text, and crop first: large photos take long and are rarely needed bigger.

## Step-by-step retouching (PhotoCraft MCP)

The plugin starts PhotoCraft without a window when it is installed, as the MCP server `photocraft`.
Use it when a job needs several looks and corrections on one document: `doc_open`, `command_list`
to find commands, `command_run`, `render_preview` to look, `doc_save`. For one-shot jobs
`image_ops.py` is simpler and checks the result.

It can **read** the project folder and `MEDIA_IMAGE_READ_ROOTS`, and can only **write** in
`MEDIA_IMAGE_WORK_DIR` (default `~/.local/share/claude-media-skills/image-work`). So save there and
copy the finished file to its place with a new name. If the session was started in the home folder,
nothing but the work folder is shared: copy the photo there first. `agent_folders` shows what it can
use.
