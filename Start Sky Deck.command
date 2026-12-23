#!/bin/bash
# Bash3-compatible Mac launcher. Local settings are parsed as data, never sourced.
set -euo pipefail
app_dir="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"

fail() {
  printf '%s\n' "$1" 'See Start-here.md for local setup.' >&2
  if [[ -t 0 ]]; then read -r -p 'Press Return to close. ' _skydeck_reply || true; fi
  exit 1
}

config_file="$app_dir/.env.local"
seen_state=0
seen_python=0
seen_port=0
if [[ -e "$config_file" || -L "$config_file" ]]; then
  [[ -f "$config_file" && ! -L "$config_file" ]] || fail '.env.local must be a regular local file.'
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
      *) fail "Unsupported .env.local setting at line $line_number. Only state, Python and port keys are allowed." ;;
    esac
  done < "$config_file"
fi

if [[ "${SKY_DECK_STATE_DIR+x}" == x ]]; then
  configured_state="$SKY_DECK_STATE_DIR"
else
  legacy_project_dir="$(cd -P -- "$app_dir/../.." && pwd -P)"
  configured_state="$legacy_project_dir/work/living-room-lab"
  [[ -d "$configured_state" ]] || fail 'Set external SKY_DECK_STATE_DIR and SKY_DECK_PYTHON in .env.local.'
fi
[[ "$configured_state" == /* && -d "$configured_state" ]] || fail 'SKY_DECK_STATE_DIR must be an existing absolute directory.'
state_dir="$(cd -P -- "$configured_state" && pwd -P)"
[[ "$state_dir" != "$app_dir" && "$state_dir" != "$app_dir/"* ]] || fail 'Keep private state outside the application/repository directory.'

if [[ "${SKY_DECK_PYTHON+x}" == x ]]; then
  python_bin="$SKY_DECK_PYTHON"
else
  python_bin="$state_dir/.venv/bin/python"
fi
[[ "$python_bin" == /* && -f "$python_bin" && -x "$python_bin" ]] || fail 'Set SKY_DECK_PYTHON to the existing absolute Python executable.'
port_raw="${SKY_DECK_PORT-8765}"
port_pattern='^[0-9]{1,5}$'
[[ "$port_raw" =~ $port_pattern ]] || fail 'SKY_DECK_PORT must be a decimal port from 1 to 65535.'
port_value=$((10#$port_raw))
[[ "$port_value" -ge 1 && "$port_value" -le 65535 ]] || fail 'SKY_DECK_PORT must be from 1 to 65535.'

export SKY_DECK_STATE_DIR="$state_dir"
export SKY_DECK_PYTHON="$python_bin"
export SKY_DECK_STATIC_DIR="$app_dir"
export SKY_DECK_PORT="$port_value"
export PYTHONDONTWRITEBYTECODE=1
printf 'Sky Deck: http://127.0.0.1:%s/sky-deck-demo.html\n' "$SKY_DECK_PORT"
printf '%s\n' 'Leave this window running. Press Control-C to stop.'
exec "$python_bin" "$app_dir/runtime/companion.py"
