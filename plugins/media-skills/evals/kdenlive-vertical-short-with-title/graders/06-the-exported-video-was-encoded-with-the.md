---
type: llm
focus: trace
weight: 1
---

The exported video was encoded with the hardware encoder reported by the export (the "encoder" field of its RESULT_OK line, e.g. h264_nvenc, h264_videotoolbox or h264_vaapi) when one is available on the machine according to env_detect, or with a software encoder (libx264) otherwise

Evidence: `<output>_samples/export-result.json` written by export.sh (field "encoder").
