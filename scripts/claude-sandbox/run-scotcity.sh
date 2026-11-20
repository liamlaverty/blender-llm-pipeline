#!/usr/bin/env bash
# usage: run-scotcity.sh <NN>      e.g. run-scotcity.sh 01   (01 old town … 09 contemporary)
#
# Starts one scotcity sub-genre as its own sequence, detached and under caffeinate, through
# run-sequence.sh: research/configs/claude-sonnet-scotcity-<NN>-*-d-15it.json. Its log is
# experiments/<id>/sequence-<UTC stamp>.log. Each sub-genre is launched on its own, so they can be
# started, stopped and resumed one at a time; running the same NN again resumes it.
set -euo pipefail
cd "$(dirname "$0")/../.."
NN="${1:?usage: run-scotcity.sh <NN>, e.g. 01}"
configs=(research/configs/claude-sonnet-scotcity-"$NN"-*-d-15it.json)
[ -f "${configs[0]}" ] && [ "${#configs[@]}" -eq 1 ] || { echo "no single config for sub-genre $NN" >&2; exit 2; }
config="${configs[0]}"
id="$(basename "$config" .json)"
if pgrep -f "research.experiment run $config" >/dev/null; then
  echo "$id is already running" >&2; exit 1
fi
mkdir -p "experiments/$id"
log="experiments/$id/sequence-$(date -u +%Y%m%dT%H%M%SZ).log"
nohup caffeinate -i bash scripts/claude-sandbox/run-sequence.sh "$config" > "$log" 2>&1 < /dev/null &
echo "started $id (pid $!), log $log"
