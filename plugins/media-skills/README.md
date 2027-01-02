# media-skills

Claude Code plugin with seven skills for local media work: **inkscape** (sandboxed SVG creation,
tracing and export, plus live editing), **blender** (live via the MCP add-on and headless renders,
including unattended overnight renders), **kdenlive** (footage analysis, editable projects,
exports for YouTube, shorts, archive and messaging), **image** (photos: tone, formats, batches,
cut-outs, thumbnails, PSD and RAW development), **audio** (noise, separation, loudness, mixing), **voiceover** (local text-to-speech with Piper
and Kokoro) and **transcribe** (local faster-whisper transcription with subtitles).

Linux and macOS on Apple Silicon are supported; Intel Macs are not tested. On first use each skill
checks your system and guides the setup without installing anything unasked. Full documentation, requirements and configuration:
see the repository README (`../../README.md`).

Install:

```
/plugin marketplace add fjramons/claude-media-skills
/plugin install media-skills@claude-media-skills
```
