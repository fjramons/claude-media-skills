# shellcheck shell=bash
# Safe reader for the media-skills user configuration.
#
# File: ${MEDIA_SKILLS_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/claude-media-skills/config.env}
# Format: KEY=value lines, '#' comments. The file is PARSED, never sourced or evaluated:
# no command substitution, no variable expansion (only a leading "~/" becomes $HOME).
# Only whitelisted key names are accepted. An environment variable with the same name wins.

media_config_file() {
  printf '%s\n' "${MEDIA_SKILLS_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/claude-media-skills/config.env}"
}

_media_key_ok() {
  [[ $1 =~ ^(MEDIA|INKSCAPE|BLENDER|KDENLIVE|VOICEOVER|TRANSCRIBE|IMAGE|AUDIO|ACCEPTED_LIMITATIONS|SETUP_DONE)_[A-Z0-9_]+$ ]]
}

# cfg KEY [DEFAULT] -> value from env, else config file, else DEFAULT
cfg() {
  local key=$1 def=${2-} line k v f
  _media_key_ok "$key" || { printf '%s\n' "$def"; return; }
  if [[ -n ${!key+x} ]]; then printf '%s\n' "${!key}"; return; fi
  f=$(media_config_file)
  if [[ -r $f ]]; then
    while IFS= read -r line || [[ -n $line ]]; do
      line=${line%$'\r'}
      [[ $line =~ ^[[:space:]]*# || $line != *=* ]] && continue
      k=${line%%=*}; k=${k//[[:space:]]/}
      [[ $k == "$key" ]] || continue
      v=${line#*=}
      v=${v#"${v%%[![:space:]]*}"}; v=${v%"${v##*[![:space:]]}"}
      if [[ $v == \"*\" || $v == \'*\' ]]; then v=${v:1:${#v}-2}; fi
      # shellcheck disable=SC2088  # literal "~/" prefix on purpose
      [[ $v == "~/"* ]] && v="$HOME/${v#\~/}"
      printf '%s\n' "$v"; return
    done < "$f"
  fi
  printf '%s\n' "$def"
}

# cfg_list KEY -> one item per line from a ':'-separated value
cfg_list() { local v; v=$(cfg "$1"); [[ -n $v ]] && printf '%s\n' "$v" | tr ':' '\n' | sed '/^$/d'; return 0; }
