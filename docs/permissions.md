# Permissions

## What the plugin approves by itself

`plugins/media-skills/hooks/permissions.py` is a `PreToolUse` hook. It auto-approves only these
exact, single, read-only commands (no `;`, `&&`, pipes, redirections or substitutions), and only
when the script path resolves to this plugin's own copy:

| Command | Why it is safe |
|---|---|
| `python3 -I …/skills/inkscape/scripts/inklive.py ping` | Asks the live Inkscape window if it is alive |
| `python3 -I …/inklive.py inspect selection\|layers\|defs\|view\|pages\|element [--id X]` | Reads the open document |
| `…/skills/inkscape/scripts/ink.sh check` | Status report |
| `…/skills/image/scripts/image_ops.py check` · `info FILE…` | Status report; size and metadata of pictures |
| `python3 …/skills/audio/scripts/audio_ops.py check` · `analyze FILE…` | Status report; measures of recordings |
| `…/scripts/env_detect [app]` | Environment detection |
| `…/scripts/media-cleanup list` | Shows what the skills have on disk |
| `…/scripts/media-config path\|show\|get\|setup-status\|learnings-path` | Reads the configuration |

For anything else the hook gives no decision, so Claude Code asks as usual. In particular
`inklive.py edit|action|export|open`, renders, exports, installs, downloads and `media-cleanup remove` always prompt
unless **you** add a rule. Your own `deny` and `ask` rules always win over the hook.

## Optional rules you may add

If you prefer fewer prompts, you can add allow rules to `~/.claude/settings.json`. The
plugin path depends on how you installed it (`claude plugin details media-skills` shows it), so
use a wildcard:

```json
{
  "permissions": {
    "allow": [
      "Bash(*/media-skills/skills/kdenlive/scripts/kmedia.sh check)",
      "Bash(*/media-skills/skills/transcribe/scripts/transcribe.py --check)"
    ],
    "ask": [
      "Bash(python3 -I */media-skills/skills/inkscape/scripts/inklive.py edit *)",
      "Bash(python3 -I */media-skills/skills/inkscape/scripts/inklive.py action *)",
      "Bash(python3 -I */media-skills/skills/inkscape/scripts/inklive.py export *)",
      "Bash(python3 -I */media-skills/skills/inkscape/scripts/inklive.py open *)"
    ]
  }
}
```

Keep the `ask` rules for the live Inkscape bridge: they are the last line of defence if an
instruction hidden in an SVG ever got through.
