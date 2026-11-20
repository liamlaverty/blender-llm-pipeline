#!/usr/bin/env bash
# usage: run-call.sh <agent-id> <net-index> <call-dir> <profile> [--check '<sh script>']
# Runs one agent call in its own container (spec §4, §7.1): its own --internal network with the
# proxy at .2, the hardened flag set, /in read-only, /out read-write. This is the only place the
# container's flags are written. With --check, the same container runs the sh script instead of
# claude; the script can use $CLAUDE_CMD.
# Environment from the caller: MODEL, EFFORT (default high), MAX_TOKENS (default 24000),
# EXPERIMENT (a label), TIMEOUT_S (default 1800).
# <call-dir> holds in/ (system.md, request.jsonl, …) and gets out/ (_stream.jsonl, _stderr.log, …).
set -uo pipefail
B="$(cd "$(dirname "$0")" && pwd)"
. "${BLLM_ENV:-$HOME/bllm-sandbox/env/current.env}"
AGENT_ID="$1"; NET_INDEX="$2"; CALL_DIR="$3"; PROFILE="$4"; shift 4
CHECK=""
while [ $# -gt 0 ]; do case "$1" in
  --check) CHECK="$2"; shift 2;;
  *) echo "unknown arg $1" >&2; exit 2;; esac; done
. "$B/profiles.env"

die() { echo "run-call.sh: $*" >&2; exit 2; }
case "$AGENT_ID" in *[!a-z0-9-]*|"") die "agent id must be a-z0-9- only: $AGENT_ID";; esac
case "$NET_INDEX" in *[!0-9]*|"") die "bad net index $NET_INDEX";; esac
[ "$NET_INDEX" -ge 1 ] && [ "$NET_INDEX" -le 254 ] || die "net index out of range: $NET_INDEX"
[ -d "$CALL_DIR/in" ] || die "no $CALL_DIR/in"
# Only one credential, and never an API key (spec §10)
[ -z "${ANTHROPIC_API_KEY:-}" ] || die "ANTHROPIC_API_KEY is set in this environment; refusing"
grep -q '^ANTHROPIC_API_KEY' "$CLAUDE_ENV_FILE" && die "$CLAUDE_ENV_FILE contains ANTHROPIC_API_KEY; refusing"
docker inspect -f '{{.State.Running}}' "$PROXY" 2>/dev/null | grep -q true || die "proxy $PROXY is not running: run up.sh"

MODEL="${MODEL:-claude-sonnet-5-5}"; EFFORT="${EFFORT:-high}"; MAX_TOKENS="${MAX_TOKENS:-24000}"
EXPERIMENT="${EXPERIMENT:-none}"; TIMEOUT_S="${TIMEOUT_S:-1800}"
NET="bllm-${RUN_ID}-net-${NET_INDEX}"
PROXY_IP="${NET_PREFIX}.${NET_INDEX}.2"
NAME="bllm-${RUN_ID}-${AGENT_ID}"
mkdir -p "$CALL_DIR/out"

# The agent's network: reuse on retry, connect the proxy only if it isn't already (spec §3.2, §7.1)
if ! docker network inspect "$NET" >/dev/null 2>&1; then
  docker network create --internal --subnet "${NET_PREFIX}.${NET_INDEX}.0/24" \
    $RUN_LABELS --label bllm.role=agent-net "$NET" >/dev/null || die "could not create $NET"
  echo "| $NET | network | net-${NET_INDEX} | |" >> "$LEDGER"
fi
docker network inspect "$NET" -f '{{range .Containers}}{{.Name}} {{end}}' | grep -q "$PROXY" \
  || docker network connect --ip "$PROXY_IP" "$NET" "$PROXY" || die "could not connect the proxy to $NET"

W=""
cleanup() {
  # The watchdog's sleep is its child: kill both, or the sleep outlives the call (spec §12)
  [ -n "$W" ] && { pkill -P "$W" 2>/dev/null; kill "$W" 2>/dev/null; wait "$W" 2>/dev/null; }
  docker network disconnect "$NET" "$PROXY" >/dev/null 2>&1
}
trap cleanup EXIT

CLAUDE='claude -p --model "$MODEL" --effort "$EFFORT" --system-prompt-file /in/system.md '"${PROFILE_FLAGS}"' --safe-mode --setting-sources user --strict-mcp-config --mcp-config "{\"mcpServers\":{}}" --permission-mode dontAsk --disallowedTools WebFetch WebSearch Bash Agent --no-session-persistence --input-format stream-json --output-format stream-json --verbose'
if [ -n "$CHECK" ]; then
  ROLE=check; CMD="CLAUDE_CMD='$CLAUDE'; $CHECK"
else
  ROLE=agent; CMD="$CLAUDE < /in/request.jsonl > /out/_stream.jsonl 2> /out/_stderr.log"
fi

# Watchdog (spec §7.1), killed on exit so it can't outlive this call
# Its fds go to /dev/null, so a caller capturing this script's output never waits on it.
( sleep "$TIMEOUT_S"; docker kill "$NAME" ) </dev/null >/dev/null 2>&1 & W=$!

ASSETKIT=()
# The mount point must exist on the host: /in is read-only, so Docker can't create it there
[ "$PROFILE" = builder ] && { mkdir -p "$CALL_DIR/in/assetkit"; ASSETKIT=(-v "${REPO_ROOT}/scripts/assetkit":/in/assetkit:ro); }

docker run --rm --name "$NAME" \
  $RUN_LABELS --label bllm.role=$ROLE --label "bllm.profile=${PROFILE}" --label "bllm.agent-id=${AGENT_ID}" \
  --label "bllm.model=${MODEL}" --label bllm.cli-version=2.1.323 --label "bllm.experiment=${EXPERIMENT}" \
  --network "$NET" --dns 127.0.0.1 \
  --user 10001:10001 --read-only \
  --tmpfs /tmp:rw,size=256m --tmpfs /home/agent:rw,size=256m,uid=10001,gid=10001 \
  --cap-drop ALL --security-opt no-new-privileges \
  --memory 1536m --cpus 1 --pids-limit 256 \
  -v "${CALL_DIR}/in":/in:ro ${ASSETKIT[@]+"${ASSETKIT[@]}"} -v "${CALL_DIR}/out":/out:rw \
  --env-file "$CLAUDE_ENV_FILE" \
  -e "MODEL=${MODEL}" -e "EFFORT=${EFFORT}" -e "CLAUDE_CODE_MAX_OUTPUT_TOKENS=${MAX_TOKENS}" \
  -e "HTTPS_PROXY=http://${PROXY_IP}:8888" -e "HTTP_PROXY=http://${PROXY_IP}:8888" \
  -e CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 -e DISABLE_TELEMETRY=1 -e DISABLE_ERROR_REPORTING=1 \
  -e DISABLE_AUTOUPDATER=1 -e ENABLE_CLAUDEAI_MCP_SERVERS=false \
  "$AGENT_IMAGE" sh -c "$CMD"
code=$?
echo "exit=$code"
exit $code
