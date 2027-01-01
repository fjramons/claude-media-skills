# Third-party notices

## aravindev/inkscape_mcp (MIT)

The Inkscape bridge extensions in
`plugins/media-skills/skills/inkscape/assets/extensions/` (`mcp_echo`, `mcp_inspect`,
`mcp_edit_xml`) and parts of `skills/inkscape/scripts/inklive.py` are adapted from
https://github.com/aravindev/inkscape_mcp at commit `7f0c997538c1fe6425953ba16410f78c6809db60`.
Only change: the exchange folder is `$INKSCAPE_PROFILE_DIR/claude-exchange`.

    MIT License
    
    Copyright (c) 2026 Aravind EV
    
    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:
    
    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.
    
    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

## Software and models used at run time (not redistributed)

These are downloaded or installed by the user, never shipped in this repository. Check each
licence before commercial use.

| Component | Licence | Used by |
|---|---|---|
| Inkscape | GPL-2.0-or-later | inkscape |
| Kdenlive / MLT | GPL-3.0 / LGPL-2.1 | kdenlive |
| Robust Video Matting (code and models) | GPL-3.0 | kdenlive |
| ONNX Runtime / NumPy | MIT / BSD-3-Clause | kdenlive |
| Blender | GPL-3.0-or-later | blender |
| GIMP, darktable | GPL-3.0-or-later | image |
| PhotoCraft | see its repository | image |
| Upscayl and its bundled models | AGPL-3.0; each model has its own licence | image |
| rembg / IS-Net model | MIT / Apache-2.0 | image |
| blender-mcp add-on | see its repository | blender (live mode) |
| DeepFilterNet | MIT or Apache-2.0 | audio |
| Demucs / HTDemucs model | MIT | audio |
| FFmpeg | LGPL/GPL depending on the build | kdenlive, audio, voiceover, transcribe |
| faster-whisper / Whisper models | MIT | transcribe |
| Piper (piper-tts) and voices | engine GPL-3.0; each voice has its own licence (see `skills/voiceover/references/voices.md`) | voiceover |
| Kokoro-82M | Apache-2.0 | voiceover |
| Poly Haven objects | CC0; found through the Poly Haven API | blender |
| NVIDIA SimReady Assets, Amazon Berkeley Objects, Google Scanned Objects | CC-BY-4.0, credit required | blender |
