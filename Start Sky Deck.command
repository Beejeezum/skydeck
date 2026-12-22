#!/bin/zsh
set -eu
app_dir="${0:A:h}"
project_dir="${app_dir:h:h}"
state_dir="${SKY_DECK_STATE_DIR:-$project_dir/work/living-room-lab}"
python_bin="$state_dir/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then
  print 'The Sky Deck Python environment is missing. See Start-here.md for setup.'
  read -r '?Press Return to close.'
  exit 1
fi
export SKY_DECK_STATE_DIR="$state_dir"
export SKY_DECK_STATIC_DIR="$app_dir"
export SKY_DECK_PORT="${SKY_DECK_PORT:-8765}"
print "Sky Deck: http://127.0.0.1:$SKY_DECK_PORT/sky-deck-demo.html"
print 'Leave this window running. Press Control-C to stop.'
exec "$python_bin" "$app_dir/runtime/companion.py"
