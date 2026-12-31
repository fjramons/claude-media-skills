# Programs: which one, how to install it, limits

| Program | Used for | Install (Linux) | macOS |
|---|---|---|---|
| GIMP ≥ 3.0 | `edit`, `batch`, `compose` | `flatpak install --user flathub org.gimp.GIMP` | `brew install --cask gimp` |
| darktable with `darktable-mcp` (5.8 tested) | `develop` | `flatpak install --user flathub org.darktable.Darktable` | `brew install --cask darktable` |
| Upscayl | `upscale` | `flatpak install --user flathub org.upscayl.Upscayl` | not supported by this skill |
| PhotoCraft (early version) | `erase`, `psd`, MCP | bundle from https://github.com/storytold/photocraft/releases, then `flatpak install --user FILE` | see its releases |
| rembg | `cutout` | nothing: `uv` brings it on first use | the same |

The Flatpak builds are recommended on Linux because the script can close them to a single folder
without network. Native builds use bubblewrap; without it, and on macOS, the script stops with exit
4 until the user accepts `no-sandbox` (`media-config setup-done image "no-sandbox"`).

## Why this split

From a comparison with the same photos, files and tasks:

- **GIMP** is mature and completed everything, but writes PSD text as pixels.
- **PhotoCraft** is faster and keeps PSD text, adjustment layers and styles editable, and has
  content-aware fill; it is an early version, so nothing essential depends on it. Its
  background removal was worse than rembg's in three photos of four, and better in the other.
- **darktable** has the widest camera support and a stable release. The script uses its bundled MCP
  server only inside the sandbox, to set modules by name.
- **Upscayl** recovers visibly more detail than plain resizing. It *invents* plausible texture: do
  not use it to read a number plate, a face or a document, and say so if asked.

## `cutout` models

`isnet-general-use` (179 MB) is the default. `birefnet-general-lite` (225 MB) may do better with
hair and fine detail but is slower, `birefnet-portrait` (973 MB) is for people, `u2netp` (5 MB) for
very modest computers. `photocraft` uses PhotoCraft instead of rembg, with no download: rougher
edges, but it sometimes keeps a part of the subject that rembg loses. If the result warns about half-transparent areas, look at it with `sheet`
and try another model before accepting it.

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
