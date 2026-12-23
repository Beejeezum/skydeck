#!/bin/bash
# Bash3-compatible. Read paths as literal data; never source .env.local.
set -euo pipefail
app_dir="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
fail() { printf '%s\n' "$1" 'See runtime/AERODATABOX.md for setup.' >&2; exit 1; }
if [[ "$#" -gt 0 ]]; then
  [[ "$#" == 1 && "$1" == --status ]] || fail 'No key arguments are accepted. Use the hidden Terminal prompt.'
fi
config_file="$app_dir/.env.local"
seen_state=0
seen_python=0
seen_port=0
if [[ -e "$config_file" || -L "$config_file" ]]; then
  [[ -f "$config_file" && ! -L "$config_file" ]] || fail '.env.local must be a regular local file.'
  # These paths select an interpreter: reject writable-by-others configuration
  # before interpreting even the whitelisted assignments. BSD stat on macOS.
  if [[ "$(uname -s)" == Darwin ]]; then
    config_owner="$(stat -f '%u' "$config_file")"
    config_mode="$(stat -f '%Lp' "$config_file")"
  else
    config_owner="$(stat -c '%u' "$config_file")"
    config_mode="$(stat -c '%a' "$config_file")"
  fi
  [[ "$config_owner" == "$(id -u)" ]] || fail '.env.local must belong to the current user.'
  (( (8#$config_mode & 0022) == 0 )) || fail '.env.local must not be group/world writable.'
  line_number=0
  blank_or_comment='^[[:space:]]*(#.*)?$'
  while IFS= read -r config_line || [[ -n "$config_line" ]]; do
    line_number=$((line_number + 1))
    config_line="${config_line%$'\r'}"
    [[ "$config_line" =~ $blank_or_comment ]] && continue
    [[ "$config_line" == *=* ]] || fail "Invalid .env.local assignment at line $line_number."
    config_key="${config_line%%=*}"
    config_value="${config_line#*=}"
    case "$config_value" in
      \"*\") config_value="${config_value#\"}"; config_value="${config_value%\"}" ;;
      \'*\') config_value="${config_value#\'}"; config_value="${config_value%\'}" ;;
      \"*|\'*) fail "Unmatched .env.local quote at line $line_number." ;;
    esac
    case "$config_key" in
      SKY_DECK_STATE_DIR)
        [[ "$seen_state" == 0 ]] || fail 'Duplicate SKY_DECK_STATE_DIR in .env.local.'
        seen_state=1
        if [[ "${SKY_DECK_STATE_DIR+x}" != x ]]; then export SKY_DECK_STATE_DIR="$config_value"; fi
        ;;
      SKY_DECK_PYTHON)
        [[ "$seen_python" == 0 ]] || fail 'Duplicate SKY_DECK_PYTHON in .env.local.'
        seen_python=1
        if [[ "${SKY_DECK_PYTHON+x}" != x ]]; then export SKY_DECK_PYTHON="$config_value"; fi
        ;;
      SKY_DECK_PORT)
        [[ "$seen_port" == 0 ]] || fail 'Duplicate SKY_DECK_PORT in .env.local.'
        seen_port=1
        if [[ "${SKY_DECK_PORT+x}" != x ]]; then export SKY_DECK_PORT="$config_value"; fi
        ;;
      *) fail "Unsupported .env.local setting at line $line_number." ;;
    esac
  done < "$config_file"
fi
if [[ "${SKY_DECK_STATE_DIR+x}" == x ]]; then
  configured_state="$SKY_DECK_STATE_DIR"
else
  legacy_project_dir="$(cd -P -- "$app_dir/../.." && pwd -P)"
  configured_state="$legacy_project_dir/work/living-room-lab"
fi
[[ "$configured_state" == /* && -d "$configured_state" ]] || fail 'Configure the existing external SKY_DECK_STATE_DIR first.'
if [[ "${SKY_DECK_PYTHON+x}" == x ]]; then python_bin="$SKY_DECK_PYTHON"; else python_bin="$configured_state/.venv/bin/python"; fi
[[ "$python_bin" == /* && -f "$python_bin" && -x "$python_bin" ]] || fail 'Configure the existing absolute SKY_DECK_PYTHON executable first.'
export SKY_DECK_STATE_DIR="$configured_state"
export PYTHONDONTWRITEBYTECODE=1
exec "$python_bin" "$app_dir/runtime/configure_aerodatabox.py" "$@"
