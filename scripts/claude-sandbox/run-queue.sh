#!/usr/bin/env bash
# usage: run-queue.sh <slots> <config.json> [<config.json> …]
#
# Runs each config as its own sequence (run-sequence.sh, its own log in experiments/<id>/), with at
# most <slots> running at once, starting the next as soon as one finishes. Each sequence stays
# discrete: stop one by killing its run-sequence.sh, and re-run run-scotcity.sh or this queue to
# resume it. A sequence that's already running is adopted, not started again. Run it detached under
# caffeinate, from the repo root:
#   nohup caffeinate -i bash scripts/claude-sandbox/run-queue.sh 2 research/configs/a.json … \
#       > experiments/_queue-<date>.log 2>&1 &
set -uo pipefail
cd "$(dirname "$0")/../.."
SLOTS="${1:?usage: run-queue.sh <slots> <config.json> …}"
shift
POLL_S="${POLL_S:-60}"
stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }

pids=()
running() {   # prune finished sequences; print how many are still running
  local alive=()
  for pid in ${pids[@]+"${pids[@]}"}; do kill -0 "$pid" 2>/dev/null && alive+=("$pid"); done
  pids=(${alive[@]+"${alive[@]}"})
  echo "${#pids[@]}"
}

for config in "$@"; do
  # A sequence for this config already running (started by an earlier queue or run-scotcity.sh) is
  # adopted: it takes a slot, and isn't started twice.
  adopted="$(pgrep -f "run-sequence.sh $config\$" | head -1)"
  if [ -n "$adopted" ]; then
    pids+=("$adopted")
    echo "$(stamp) adopted $(basename "$config" .json), already running (pid $adopted)"
    continue
  fi
  while [ "$(running)" -ge "$SLOTS" ]; do sleep "$POLL_S"; done
  id="$(basename "$config" .json)"
  mkdir -p "experiments/$id"
  log="experiments/$id/sequence-$(date -u +%Y%m%dT%H%M%SZ).log"
  bash scripts/claude-sandbox/run-sequence.sh "$config" > "$log" 2>&1 < /dev/null &
  pids+=("$!")
  echo "$(stamp) started $id (pid $!), log $log"
done
while [ "$(running)" -gt 0 ]; do sleep "$POLL_S"; done
echo "$(stamp) queue done"
