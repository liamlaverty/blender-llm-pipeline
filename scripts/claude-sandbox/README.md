# Claude sandbox

Runs each model call as a sandboxed `claude -p` agent, for experiments whose config says
`"provider": {"transport": "claude-code"}` (`research/claude_code.py`). The design follows
`_notes/tasks/autoresearch.docker-infra.impl-spec.md`. The plan, with each spec section mapped to
what's here, is `_notes/tasks/autoresearch.docker-infra.impl-plan.md`.

- Each call runs in its own container, on its own `--internal` network (`10.231.<n>.0/24`).
- Its only way out is a tinyproxy that allows `api.anthropic.com:443`. There's no DNS.
- The root filesystem and `/in` are read-only. `/out` is the only writable path.
- It runs as an unprivileged user with no capabilities.

| File | What it does |
| --- | --- |
| `images/agent/` | `bllm-agent:2.1.323`: Debian slim, Node 22 (arm64), Claude Code 2.1.323, user 10001 |
| `images/proxy/` | `bllm-proxy:1`: tinyproxy, `ConnectPort 443`, the one-host filter |
| `up.sh` | Starts a run: checks the images, the `/16` and the credential file; egress network, proxy, run env file, cleanup ledger |
| `run-call.sh` | One call: `<agent-id> <net-index> <call-dir> <profile> [--check '<sh>']`. The only place the container's flags are written |
| `profiles.env` | `builder` (Read/Glob/Grep on `/in`, Write/Edit in `/out`, 50 turns, $5) and `critic` (no tools, 1 turn, $1) |
| `check.sh` | The 13 sandbox checks, through `run-call.sh --check`, then the proxy log |
| `down.sh` | Lists what's left and removes it only after a typed `yes` |
| `run-sequence.sh` | Runs several experiment configs one after another, retrying any that exit unfinished, and merges each one's wishlists |
| `run-queue.sh` | `run-queue.sh 2 <config>…` runs each config as its own sequence, two at a time, starting the next when one finishes |
| `run-scotcity.sh` | `run-scotcity.sh 03` starts one scotcity sub-genre as its own detached sequence, with its own log in `experiments/<id>/` |

## Set-up, once

```bash
# Images (downloads during the build only)
docker build -t bllm-proxy:1 scripts/claude-sandbox/images/proxy
docker build -t bllm-agent:2.1.323 scripts/claude-sandbox/images/agent

# The credential: a dedicated plan token, created in your own terminal, never pasted into a session
docker run --rm -it bllm-agent:2.1.323 claude setup-token
mkdir -p ~/.config/bllm && chmod 700 ~/.config/bllm
read -rs T && printf 'CLAUDE_CODE_OAUTH_TOKEN=%s\n' "$T" > ~/.config/bllm/claude.env && chmod 600 ~/.config/bllm/claude.env; unset T
```

Revoke the token when the trial is over.

## Each run

```bash
bash scripts/claude-sandbox/up.sh
BLLM_PYTHON=<conda env python> bash scripts/claude-sandbox/check.sh runs/<experiment>/<…>/<run dir with views>
caffeinate -i python -m research.experiment run research/configs/claude-sonnet-<…>.json --rewriter research.rewriter:make
bash scripts/claude-sandbox/down.sh       # lists, then asks
```

## Plan usage

Every call is billed to the plan the token belongs to, the same plan its owner uses day to day.
Two provider keys keep a long run from using all of it:

- `usage_ceiling` (0–1): before each call, if the last call reported either plan window (five-hour
  or seven-day) at or above this share, the call waits for that window to reset. The configs use
  0.9, which leaves a tenth of each window for the owner. `BLLM_USAGE_CEILING=0.8` in the
  environment overrides it for calls still to come; it's read before each call.
- `~/bllm-sandbox/usage-policy.json`, read before every call, so edits apply to running experiments:
  `{"ceiling": 0.9, "pace": {"five_hour": 1.0}}`. `ceiling` overrides the config's. `pace` keeps a
  window at or under its elapsed share times the factor: with 1.0 on `five_hour`, 20% after one hour,
  40% after two, so no more than 20 points an hour. A paused call prints why and for how long.
- `usage.py` prints the windows the last call reported; `--every 300 --log <file>` keeps a log with the pace.
- `usage_limit_wait_s`: the longest a call waits, for the ceiling or for a hard limit, before it
  fails. The configs use 604800 (7 days), so a run waits out the weekly window instead of failing.

## Where things go

- **Run data:** `~/bllm-sandbox/`, outside the repo and `/tmp`. Each run has an env file (no
  secrets), the cleanup ledger, and one directory per call, with `in/` and `out/` (`_stream.jsonl`
  is the audit record; open it only with field-extracting scripts).
- **Audit reports:** `runs/_sub-agent-token-reports/token-report-<branch>.md`, one per call
  (`research/agent_audit.py`, template `research/templates/sub-agent-audit.md`). The branch is
  `<experiment>--<variant>--<slot>--<brief>--i<iteration>--<role>--<n>`.
- **Assetkit wishlists:** `experiments/<id>/assetkit-wishlist/…`, merged by
  `python -m research.assetkit_wishlist experiments/<id>`.

## Gotchas

- Run the scripts with `bash`: the tool shell is zsh, which keeps `$RUN_LABELS` as one argument.
- `/in` is read-only, so a mount inside it needs its mount point made on the host first.
  `run-call.sh` makes `in/assetkit/` for the builder.
- The watchdog's `sleep` is a child of its subshell. Kill both, or the sleep holds the caller's
  output pipe open for the full timeout.
