#!/usr/bin/env bash
# usage: down.sh [--yes]
# Lists what the current sandbox run left behind (spec §11), with the commands that remove it.
# Saves the proxy log first. Removes nothing unless the owner types "yes" (or passes --yes after
# agreeing), and only by name or run label, never with `prune`. Images are kept: remove them by
# hand when no more runs are planned (`docker rmi bllm-agent:2.1.323 bllm-proxy:1`).
set -uo pipefail
. "${BLLM_ENV:-$HOME/bllm-sandbox/env/current.env}"
LOG="$SANDBOX/runs/$RUN_ID/proxy.log"

containers="$(docker ps -a -q --filter "label=bllm.run-id=${RUN_ID}")"
networks="$(docker network ls -q --filter "label=bllm.run-id=${RUN_ID}")"
echo "run $RUN_ID"
echo "containers:"; docker ps -a --filter "label=bllm.run-id=${RUN_ID}" --format '  {{.Names}} ({{.Status}})'
echo "networks:";   docker network ls --filter "label=bllm.run-id=${RUN_ID}" --format '  {{.Name}}'
echo "commands:"
[ -n "$containers" ] && echo "  docker rm -f $(echo $containers)"
[ -n "$networks" ] && echo "  docker network rm $(echo $networks)"
[ -z "$containers$networks" ] && { echo "  nothing to remove"; exit 0; }

if docker inspect "$PROXY" >/dev/null 2>&1; then
  docker logs "$PROXY" > "$LOG" 2>&1 && echo "proxy log saved: $LOG"
fi

answer="${1:-}"
if [ "$answer" != "--yes" ]; then
  printf 'Remove these? Type yes: '; read -r answer
  [ "$answer" = yes ] || { echo "nothing removed"; exit 0; }
fi
[ -n "$containers" ] && docker rm -f $containers >/dev/null && echo "removed containers"
[ -n "$networks" ] && docker network rm $networks >/dev/null && echo "removed networks"
sed -i.bak 's/| |$/| yes |/' "$LEDGER" && rm -f "$LEDGER.bak"
echo "ledger updated: $LEDGER"
