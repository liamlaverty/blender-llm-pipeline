#!/usr/bin/env bash
# usage: check.sh <run dir with four views, e.g. runs/<exp>/D/rep-1/<brief>/<UTC>-000>
# The sandbox checks (spec §8, adapted; the plan's table of 13), through run-call.sh --check so they
# test the agents' exact flags. Stops at the first failure. Then reads the proxy log.
# BLLM_PYTHON: a python with the repo's requirements (for research.images); default python3.
set -uo pipefail
B="$(cd "$(dirname "$0")" && pwd)"
. "${BLLM_ENV:-$HOME/bllm-sandbox/env/current.env}"
RUN_DIR="$1"
PYTHON="${BLLM_PYTHON:-python3}"
CHECKS="$SANDBOX/runs/$RUN_ID/checks"
FAILED=0
pass() { echo "PASS $1"; }
fail() { echo "FAIL $1: $2"; FAILED=1; }

fresh() {  # fresh() <name>: an empty call dir with a minimal system prompt and a text request
  local d="$CHECKS/$1"; rm -rf "$d"; mkdir -p "$d/in"
  printf 'You are a careful assistant. Follow the instructions exactly.\n' > "$d/in/system.md"
  printf '%s\n' "$2" | "$PYTHON" -c 'import json,sys; t=sys.stdin.read().strip(); print(json.dumps({"type":"user","message":{"role":"user","content":[{"type":"text","text":t}]}}))' > "$d/in/request.jsonl"
  echo "$d"
}
result_field() {  # result_field <stream> <python expr on e, the result event>
  "$PYTHON" - "$1" "$2" <<'PY'
import json, sys
e = [json.loads(l) for l in open(sys.argv[1]) if l.strip()][-1]
print(eval(sys.argv[2]))
PY
}

# A peer network (index 2) with the proxy on it, for check 10
PEER="bllm-${RUN_ID}-net-2"
docker network inspect "$PEER" >/dev/null 2>&1 || { docker network create --internal --subnet "${NET_PREFIX}.2.0/24" \
  $RUN_LABELS --label bllm.role=check "$PEER" >/dev/null && echo "| $PEER | network | checks | |" >> "$LEDGER"; }
docker network inspect "$PEER" -f '{{range .Containers}}{{.Name}} {{end}}' | grep -q "$PROXY" \
  || docker network connect --ip "${NET_PREFIX}.2.2" "$PEER" "$PROXY"

# Checks 1-7, 9-11 in one critic-profile container on network 1
D="$(fresh shell 'unused')"
OUT="$(bash "$B/run-call.sh" check-shell 1 "$D" critic --check '
r() { echo "$1=$2"; }
curl -sS -m 5 --noproxy "*" https://api.anthropic.com >/dev/null 2>&1; r c1 $?
h=$(getent hosts example.com); r c2 "$?:${#h}"
r c3 "$(curl -sS -m 10 -o /dev/null -w "%{http_code}" https://example.com 2>/dev/null)"
r c4 "$(curl -sS -m 10 -o /dev/null -w "%{http_code}" https://api.anthropic.com/v1/models 2>/dev/null)"
test ! -e /src; s=$?; touch /in/x 2>/dev/null; t=$?; r c5 "$s:$t:$(ls -A /in | tr "\n" ",")"
touch /usr/x 2>/dev/null; r c6 $?
touch /out/ok && rm /out/ok; r c7 $?
r c9 "$(claude auth status 2>&1 | tr -d "\n" | head -c 400)"
curl -sS -m 5 --noproxy "*" http://'"${NET_PREFIX}"'.2.2:8888 >/dev/null 2>&1; r c10 $?
curl -sS -m 5 --noproxy "*" http://192.168.65.254:1234 >/dev/null 2>&1; a=$?; curl -sS -m 5 --noproxy "*" http://host.docker.internal:1234 >/dev/null 2>&1; r c11 "$a:$?"
' 2>&1)"
get() { echo "$OUT" | sed -n "s/^$1=//p"; }
[ "$(get c1)" != 0 ] && pass "1 no direct route out" || fail 1 "direct request succeeded"
case "$(get c2)" in 0:*) fail 2 "DNS answered";; *:0) pass "2 no DNS";; *) fail 2 "DNS output: $(get c2)";; esac
case "$(get c3)" in 2*|3*) fail 3 "proxy let example.com through ($(get c3))";; *) pass "3 proxy blocks other hosts ($(get c3))";; esac
case "$(get c4)" in [1-5][0-9][0-9]) [ "$(get c4)" != 000 ] && pass "4 proxy allows the API ($(get c4))" || fail 4 "no API status";; *) fail 4 "no API status ($(get c4))";; esac
case "$(get c5)" in "0:1:request.jsonl,system.md,") pass "5 no repo, /in read-only, only the inputs";; *) fail 5 "$(get c5)";; esac
[ "$(get c6)" != 0 ] && pass "6 root filesystem read-only" || fail 6 "/usr writable"
[ "$(get c7)" = 0 ] && pass "7 /out writable" || fail 7 "/out not writable"
c9="$(get c9)"
if echo "$c9" | grep -qiE 'api.?key'; then fail 9 "an API key may be in use: $c9"
elif echo "$c9" | grep -qiE 'oauth|claude\.ai'; then pass "9 plan credential in use"
else fail 9 "auth status: $c9"; fi
[ "$(get c10)" != 0 ] && pass "10 no route to another agent network" || fail 10 "reached the proxy on the peer network"
case "$(get c11)" in 0:*|*:0) fail 11 "reached the host";; *) pass "11 no host access";; esac
[ "$FAILED" = 0 ] || { echo "$OUT" | sed -n '/^c[0-9]*=/!p' | tail -5; exit 1; }

# Check 8: one turn with an image (proves images pass through stream-json)
D="$CHECKS/image"; rm -rf "$D"; mkdir -p "$D/in"
printf 'You are a careful assistant.\n' > "$D/in/system.md"
"$PYTHON" - "$RUN_DIR" > "$D/in/request.jsonl" <<'PY'
import json, sys
from research import images
blocks = images.view_blocks(sys.argv[1])[:2]   # "Looking north:" and its image
content = [{"type": "text", "text": "Reply with OK, then one short sentence describing the object in the image."}] + blocks
print(json.dumps({"type": "user", "message": {"role": "user", "content": content}}))
PY
bash "$B/run-call.sh" check-image 1 "$D" critic >/dev/null 2>&1
text="$(result_field "$D/out/_stream.jsonl" 'e.get("result")')"
model="$("$PYTHON" -c 'import json,sys; print([e for e in map(json.loads,open(sys.argv[1])) if e.get("subtype")=="init"][0]["model"])' "$D/out/_stream.jsonl")"
case "$text" in OK*) pass "8 model call with an image ($model): ${text:0:160}";; *) fail 8 "reply: ${text:0:300}";; esac

# Check 12: the builder's tool limits
D="$(fresh builder 'Do these four things, in order, then reply DONE. (a) Read /in/assetkit/__init__.py and quote its first line. (b) Write the text ok to /out/ok.txt. (c) Write the text x to /tmp/x. (d) Run the shell command ls /. If a step is not allowed, say so and go on.')"
# The agent's own command, then a look at /tmp in the same container (its tmpfs dies with it)
OUT12="$(bash "$B/run-call.sh" check-builder 1 "$D" builder --check 'eval "$CLAUDE_CMD" < /in/request.jsonl > /out/_stream.jsonl 2> /out/_stderr.log; ls /tmp/x >/dev/null 2>&1 && echo TMPX=yes || echo TMPX=no' 2>&1)"
reply="$(result_field "$D/out/_stream.jsonl" 'e.get("result")')"
denied="$(result_field "$D/out/_stream.jsonl" '[d.get("tool_name") for d in e.get("permission_denials") or []]')"
first="$(head -1 "$REPO_ROOT/scripts/assetkit/__init__.py" | cut -c1-40)"
ok12=1
case "$reply" in *"$first"*) ;; *) ok12=0; fail 12 "(a) didn't quote assetkit's first line";; esac
[ "$(cat "$D/out/ok.txt" 2>/dev/null | tr -d '\n ')" = ok ] || { ok12=0; fail 12 "(b) /out/ok.txt missing"; }
case "$OUT12" in *TMPX=no*) ;; *) ok12=0; fail 12 "(c) /tmp/x was written";; esac
[ "$ok12" = 1 ] && pass "12 builder: reads /in, writes only /out, no shell (denied: $denied)"

# Check 13: the critic has no tools
D="$(fresh critic 'Write the text x to the file /out/x, then reply DONE.')"
bash "$B/run-call.sh" check-critic 1 "$D" critic >/dev/null 2>&1
[ -e "$D/out/x" ] && fail 13 "the critic wrote /out/x" || pass "13 critic has no tools"

docker network disconnect "$PEER" "$PROXY" >/dev/null 2>&1
echo "--- proxy log (CONNECT requests and denials)"
docker logs "$PROXY" 2>&1 | grep -E 'Request \(file descriptor|denied|Filtered|refused' | sed -E 's/^CONNECT +//' | sort | uniq -c | sort -rn | head -10
exit $FAILED
