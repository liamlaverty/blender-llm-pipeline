#!/usr/bin/env bash
# usage: bash up.sh
# Starts a sandbox run (spec §3.1, §7.2, §11): checks the images, the /16 and the credential file,
# writes the run env file, creates the egress network and the proxy, and starts the cleanup ledger.
set -uo pipefail
B="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$B/../.." && pwd)"
SANDBOX="${BLLM_SANDBOX:-$HOME/bllm-sandbox}"
AGENT_IMAGE=bllm-agent:2.1.323
PROXY_IMAGE=bllm-proxy:1
NET_PREFIX=10.231
CLAUDE_ENV_FILE="${BLLM_CLAUDE_ENV:-$HOME/.config/bllm/claude.env}"

die() { echo "up.sh: $*" >&2; exit 1; }

for image in "$AGENT_IMAGE" "$PROXY_IMAGE"; do
  docker image inspect "$image" >/dev/null 2>&1 || die "image $image is missing: build it (see README)"
done

# The /16 must be ours alone (spec §3.2)
clash="$(docker network ls -q | xargs docker network inspect -f '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}' \
  | grep " ${NET_PREFIX//./\\.}\." | grep -v '^bllm-' || true)"
[ -z "$clash" ] || die "another network uses ${NET_PREFIX}.0.0/16: $clash"

# The credential file (spec §10): exists, mode 600 in a 700 folder, one plan token, no API key. Never printed.
[ -f "$CLAUDE_ENV_FILE" ] || die "no credential file at $CLAUDE_ENV_FILE (see README: create it in your own terminal)"
[ "$(stat -f '%Lp' "$CLAUDE_ENV_FILE")" = 600 ] || die "$CLAUDE_ENV_FILE must be mode 600"
[ "$(stat -f '%Lp' "$(dirname "$CLAUDE_ENV_FILE")")" = 700 ] || die "$(dirname "$CLAUDE_ENV_FILE") must be mode 700"
names="$(cut -d= -f1 "$CLAUDE_ENV_FILE" | tr '\n' ' ')"
[ "$names" = "CLAUDE_CODE_OAUTH_TOKEN " ] || die "the credential file must hold exactly one line, CLAUDE_CODE_OAUTH_TOKEN=… (found: ${names})"
bad="$(cut -d= -f2- "$CLAUDE_ENV_FILE" | tr -d 'A-Za-z0-9_-' | tr -d '\n' | wc -c | tr -d ' ')"
[ "$bad" = 0 ] || die "the token has $bad characters outside [A-Za-z0-9_-] (a wrapped line or a space?)"

RUN_ID="$(date -u +%Y%m%d-%H%M%S)"
RUN_LABELS="--label bllm=sandbox --label bllm.run-id=${RUN_ID}"
EGRESS="bllm-${RUN_ID}-egress"
PROXY="bllm-${RUN_ID}-proxy"
mkdir -p "$SANDBOX/env" "$SANDBOX/runs/$RUN_ID" && chmod 700 "$SANDBOX"
LEDGER="$SANDBOX/runs/$RUN_ID/cleanup.md"

cat > "$SANDBOX/env/$RUN_ID.env" <<EOT
# bllm sandbox run ${RUN_ID}. No secrets.
RUN_ID='${RUN_ID}'
RUN_LABELS='${RUN_LABELS}'
REPO_ROOT='${REPO_ROOT}'
SANDBOX='${SANDBOX}'
AGENT_IMAGE='${AGENT_IMAGE}'
PROXY_IMAGE='${PROXY_IMAGE}'
NET_PREFIX='${NET_PREFIX}'
EGRESS='${EGRESS}'
PROXY='${PROXY}'
LEDGER='${LEDGER}'
CLAUDE_ENV_FILE='${CLAUDE_ENV_FILE}'
EOT
cp "$SANDBOX/env/$RUN_ID.env" "$SANDBOX/env/current.env"
printf '# Cleanup ledger, run %s\n\n| name | type | owner | removed |\n| --- | --- | --- | --- |\n' "$RUN_ID" > "$LEDGER"

docker network create $RUN_LABELS --label bllm.role=egress "$EGRESS" >/dev/null || die "could not create $EGRESS"
echo "| $EGRESS | network | run | |" >> "$LEDGER"
docker run -d --name "$PROXY" $RUN_LABELS --label bllm.role=proxy \
  --network "$EGRESS" \
  --read-only --tmpfs /run --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges \
  --memory 256m --pids-limit 64 \
  "$PROXY_IMAGE" >/dev/null || die "could not start $PROXY"
echo "| $PROXY | container | run | |" >> "$LEDGER"

echo "run $RUN_ID: proxy $PROXY on $EGRESS; env $SANDBOX/env/current.env; ledger $LEDGER"
echo "docker VM: $(docker info --format '{{.MemTotal}} bytes, {{.NCPU}} CPUs'); free disk: $(docker run --rm --network none "$PROXY_IMAGE" df -k / | awk 'NR==2 {print int($4/1048576) " GB"}')"
