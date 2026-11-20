#!/usr/bin/env bash
# usage: run-sequence.sh <config.json> [<config.json> …]
#
# Runs Sonnet experiments one after another, through the sandbox that up.sh started. After each,
# merges its assetkit wishlists. Re-running an experiment resumes it, so a run that exits early
# (a crash, or a loop stopped by errors) is retried up to RETRIES times, PAUSE_S apart, before the
# sequence moves on. Re-running the whole script skips experiments that are already finished.
#
#   BLLM_PYTHON   the conda env python (default: the paint-by-language-model env)
#   BLLM_USAGE_CEILING  overrides the configs' usage_ceiling for the calls still to come
#
# Run it detached, under caffeinate, from the repo root:
#   nohup caffeinate -i bash scripts/claude-sandbox/run-sequence.sh research/configs/a.json … \
#       > experiments/_sequence-<date>.log 2>&1 &
set -uo pipefail
PY="${BLLM_PYTHON:-/opt/homebrew/anaconda3/envs/paint-by-language-model/bin/python}"
RETRIES="${RETRIES:-3}"
PAUSE_S="${PAUSE_S:-900}"
export PYTHONUNBUFFERED=1

stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }

finished() {   # "<id>: 18/18 loops finished, …" -> true when every loop is done
  "$PY" -m research.experiment status "$1" 2>/dev/null | tail -1 |
    awk '{ for (i = 1; i <= NF; i++) if ($(i + 1) == "loops" && $(i + 2) == "finished,") { split($i, n, "/"); ok = (n[1] == n[2]) } }
         END { exit ok ? 0 : 1 }'
}

for config in "$@"; do
  id="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["id"])' "$config")"
  attempt=0
  while ! finished "$config"; do
    if [ "$attempt" -gt "$RETRIES" ]; then
      echo "$(stamp) $id: still unfinished after $RETRIES retries; moving on"
      break
    fi
    [ "$attempt" -gt 0 ] && { echo "$(stamp) $id: exited unfinished; retrying in ${PAUSE_S}s"; sleep "$PAUSE_S"; }
    attempt=$((attempt + 1))
    echo "$(stamp) $id: run (attempt $attempt)"
    "$PY" -m research.experiment run "$config" --rewriter research.rewriter:make
    echo "$(stamp) $id: exited with $?"
  done
  "$PY" -m research.experiment status "$config" 2>&1 | tail -1
  if [ -d "experiments/$id/assetkit-wishlist" ]; then
    "$PY" -m research.assetkit_wishlist "experiments/$id" && echo "$(stamp) $id: wishlist merged"
  fi
done
echo "$(stamp) sequence done"
