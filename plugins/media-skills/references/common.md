# Shared rules for the media-skills skills

Every skill in this plugin (inkscape, blender, kdenlive, image, audio, voiceover, transcribe) follows these
rules. Each SKILL.md points here; read the section you need when it applies.

Paths below use `${CLAUDE_PLUGIN_ROOT}`, the plugin folder (already expanded in this file when it
is shown to you through a skill; otherwise it is two folders above the skill folder).

## 1. Language

- Always answer in the user's language, whatever language this file or the scripts use.
- Scripts print short English messages or JSON. **Never paste them to the user as they are**:
  relay what matters, translated. That covers `check` results, what `sanitize.py` removed,
  path errors, "LIVE_READY", "WAITING_FOR_USER", download sizes, and so on.
- Content you create for the user is in the user's language unless they ask otherwise: titles,
  captions, layer names, file names you choose, summaries, minutes, subtitles you write.
- For voice and transcription, the default language comes from the user's context (the language
  they write in, or the language of the document or audio), not from these English files.

## 2. Configuration

User settings live in `config.env`, managed only through
`${CLAUDE_PLUGIN_ROOT}/scripts/media-config` (`path`, `show`, `get`, `set`, `unset`). The file is
parsed, never executed. Keys that matter to every skill:

| Key | Meaning | Default |
|---|---|---|
| `MEDIA_SCRATCH_DIR` | Throw-away tests and samples | `~/tmp/claude-media` |
| `MEDIA_KEEP_DIR` | Work to keep when the session has no project folder | *(ask the user)* |
| `ACCEPTED_LIMITATIONS_<SKILL>` | Comma list the user approved, e.g. `no-gpu,no-live` | *(empty)* |
| `SETUP_DONE_<SKILL>` | Date the first-run setup finished | *(empty = first run)* |

Folder conventions:

- **The session has a project folder:** what the user asked for goes there. Side material of the
  skill itself (voice samples to choose from, comparison runs, test audio when the user is only
  testing the skill) goes to `MEDIA_SCRATCH_DIR` unless the user wants it in the project.
- **No project folder:** for tests use `MEDIA_SCRATCH_DIR/YYYYMMDD <name>`; for work to keep use
  `MEDIA_KEEP_DIR/YYYYMMDD <name>`. If `MEDIA_KEEP_DIR` is empty, ask once where to keep it and
  offer to save the answer with `media-config set MEDIA_KEEP_DIR …`. If you cannot tell which of
  the two it is, ask.
- Nothing important should stay in the scratch folder.

## 3. First-run setup

Run it when `media-config setup-status <skill>` prints `pending`, or when the skill's `check`
fails.

**Quick path:** if `check` says `STATUS ok` and only the setup is `pending`, nothing is missing:
tell the user in one line what was found (e.g. "Inkscape 1.4, sandbox and live mode available"),
record it with `media-config setup-done <skill>` (no limitations) and carry on with the task. No
question needed. Optional extras that are installed on demand (for example Kokoro voices) are not
limitations.

Full steps, when something is missing:

1. Run the skill's `check` (it calls `${CLAUDE_PLUGIN_ROOT}/scripts/env_detect`). Tell the user,
   in their language, what is there and what is missing.
2. Propose only the steps that make sense on their platform, and **ask before installing or
   changing anything**:
   - macOS: `brew install --cask <app>` (or the official download if there is no Homebrew).
   - Linux: `flatpak install --user flathub <id>` if Flatpak exists, otherwise the distribution
     package.
   - Both: the official `uv` installer (`curl -LsSf https://astral.sh/uv/install.sh | sh`), the
     Blender MCP add-on (see the README).
3. **Steps that need administrator rights** (`sudo apt/dnf/pacman install …`, `bwrap`,
   `flatpak remote-add --system`, GPU drivers, a macOS `.pkg`): never run them and never try to
   work around `sudo`. Give the user a block with the exact commands, one per line, a sentence on
   what each one does, and how to check afterwards (run `check` again). Offer a no-admin
   alternative when there is one (Flatpak `--user`, an AppImage).
4. If the environment cannot be completed, explain which features stay limited (no sandbox, no
   live mode, no GPU…) and **ask for permission to continue that way**.
5. Record the outcome: `media-config setup-done <skill> "<comma list of accepted limitations>"`.
   `media-config reset <skill>` forgets it (the user can ask for this any time).

Never run an application without its sandbox on your own initiative. Explain the risk, get an
explicit yes, record it as an accepted limitation, and with third-party files warn again each time.

Downloads (models, voices, Python packages) can be large. Anything over about 500 MB (a Whisper
model, Kokoro with PyTorch): say roughly how much and ask first. Smaller ones (a single Piper voice,
60-120 MB): just mention them in passing.

## 4. Leave nothing behind

The user should not find rubbish on their disk weeks later, nor lose anything they wanted. Before
the final answer of a task:

1. **Delete without asking** only what you created in this session and nobody needs: temporary
   files, comparison folders, drafts replaced by the final version, samples already discarded. Use
   the exact paths that you wrote, never a pattern in a folder that holds other things.
2. **Ask about the doubtful**: intermediate files that could be reused (projects, layered versions,
   clean audio, transcripts), samples not yet reviewed, and big downloads. One question for
   everything, with sizes, at the end; if there is no answer, keep it and say where it is.
3. **Never touch** originals, results, or anything you did not create.

Large engines are downloaded on demand, so they can also go on demand. When the result of a script
has a `cleanup` field, finish the task and ask once whether to keep that download for next time or
delete it (say its size and that it would be downloaded again):

- delete: `"${CLAUDE_PLUGIN_ROOT}/scripts/media-cleanup" remove <id>`
- keep: `… media-cleanup keep <id>`, and it will not be offered again.

Do not ask in the middle of a job, nor after each file of several. `media-cleanup list` shows
everything the skills have on disk; use it when the user asks what takes up space or wants to clean.
`remove leftovers` (working folders of runs that were cut short) is always safe. Items marked
`shared` may be used by other programs or be the user's own files: show them, do not delete them on
your own.

## 5. Improving the skills as you use them

These skills are meant to get better with use. A **lesson** is any of:

- the user corrected you or the result;
- an error you had to work around, and how;
- a new trap of the application or of its version;
- a step you had to repeat or a script you had to write by hand that the skill could provide;
- a request that should have triggered the skill and did not, or the other way round.

When you notice one:

1. **Finish the user's task first.** Never interrupt it and never change the skill silently.
2. At the end, tell the user in one line and propose the improvement.
3. If they say "not now", append it to the lessons inbox
   (`media-config learnings-path`; Markdown, one entry per lesson: date, skill, what happened,
   proposed change). Mention pending inbox entries for a skill once, the next time it is used.
4. If they accept, the change goes to the plugin's source (see `CONTRIBUTING.md` in the
   repository) **together with a test that protects it**: an eval case or assertion, a trigger
   phrase for the activation test, or a `selftest` check. Generalise it first: no personal paths,
   names or one-off details.
5. Personal preferences (folders, favourite voices) are configuration, not skill changes: store
   them with `media-config` or the skill's own preference file instead.
