# Unattended mode

## When
- **The user asks for it:** "leave it exporting", "do it and show me later", "propose an edit".
- **The task is obvious and has no creative decisions:** normalize 40 clips, export to several
  profiles, transcribe and subtitle an already edited video, or an edit where the user already gave
  all the times.
- **Not** when you must choose which parts stay in an edit and the user has not asked for a
  proposal. Then the proposal table and their approval come first.

## Rules
1. **Never touch the originals.** Everything is written in the project folder (`media/normalized/`, `exports/`…).
2. **Do not overwrite a `.kdenlive` the user has edited.** If it must be regenerated, keep a dated
   copy first (`montage.2026-11-28T1830.kdenlive`) or create a new version (`montage_v2.kdenlive`).
3. **Leave a summary** in `<project>/DECISIONS.md` (in the user's language): which clips and spans
   were used and why, the final duration, the music, the exported profiles and anything doubtful.
4. **For jobs longer than a couple of minutes**, use `unattended.sh` so they go on even if the
   session closes.

## `unattended.sh`
```bash
S="${CLAUDE_SKILL_DIR}/scripts"
"$S/unattended.sh" "$PROJ" export-youtube -- "$S/export.sh" "$PROJ/montage.kdenlive" youtube "$PROJ/exports/montage_youtube.mp4"
# with optimize_video afterwards (long-term HEVC copy, montage_hevc.mp4):
"$S/unattended.sh" "$PROJ" export-archive --optimize "$PROJ/exports/montage.mp4" -- \
    "$S/export.sh" "$PROJ/montage.kdenlive" youtube "$PROJ/exports/montage.mp4"
```
- Status: `cat "$PROJ/jobs/<name>/DONE"` (if it exists, it finished; it contains `code=N`) or
  `tail "$PROJ/jobs/<name>/log"`.
- To stop it: Linux `kill -- -$(cat "$PROJ/jobs/<name>/pid")` (process group); macOS
  `kill $(cat "$PROJ/jobs/<name>/pid")`.
- A new job with the same name keeps the previous folder as `<name>.<date>`.
- Do not wait with a foreground `sleep`. If the job is long, tell the user how to check it, or
  use the session's background monitoring.

## Edit proposal (when the user gives no times)
1. Transcribe each clip with the `transcribe` skill (`--formats json,txt`) and get shots and
   silences with `scenes.sh`.
2. Pick spans by content: whole sentences (start and end on the word boundaries of the JSON,
   `segments[].words[]`, with about 0.2 s of margin), no long filler words, no silences over 1 s,
   no shaky shots.
3. Present it as a table before generating (in the user's language), unless the user asked to do
   it without review:

| # | Clip | In | Out | Dur. | Reason |
|---|---|---|---|---|---|
| 1 | square.mp4 | 0:03.2 | 0:09.0 | 5.8 s | Opening wide shot, no voice |

4. Fit the total duration to what was asked (e.g. 60 s for a short).
