# The Claude sandbox

The pipeline's language-model calls normally go to a local model in LM Studio. An experiment can
instead send them to Claude, with each call run as a `claude -p` agent (Claude Code in headless
mode) inside its own locked-down Docker container. This page covers what that sandbox is, what it
protects against, and how to run it.

The scripts are in [scripts/claude-sandbox/](scripts/claude-sandbox/), and the Python side is
[research/claude_code.py](research/claude_code.py).

## Why a sandbox

The agent writes Python that the pipeline later runs in Blender, and it reads renders and briefs
that came from earlier model output. Everything it touches is treated as untrusted. The sandbox
makes sure an agent can only:

- reach one host: `api.anthropic.com`, on port 443;
- read its inputs: the system prompt, the request, the renders and, for the builder, the
  `assetkit` source;
- write to one directory, `/out`.

It can't reach the repo, the host, other agents, the local network or the rest of the internet,
and it has no shell. What it writes is checked before the pipeline uses any of it.

## How a call works

```
research.experiment ──► ModelClient ──► ClaudeCodeSDK (research/claude_code.py)
                                             │ writes in/system.md, in/request.jsonl, in/renders/*.png
                                             ▼
                                        run-call.sh ──► docker run bllm-agent  (one container per call)
                                                             │  own --internal network, 10.231.<n>.0/24
                                                             ▼
                                                        tinyproxy (bllm-proxy) ──► api.anthropic.com:443
                                             ▲
                                             │ reads out/_stream.jsonl, out/asset.py, out/assetkit-wishlist.md
                                        checks the output, then hands the rewriter a plan and a python block
```

An experiment opts in through its config:

```json
"provider": {"transport": "claude-code", "timeout_s": 1800, "usage_limit_wait_s": 604800, "usage_ceiling": 0.9}
```

`research/claude_code.py` stands in for the Anthropic SDK client, so the rest of the loop is
unchanged. Experiments that use LM Studio don't touch any of this.

There are two agent profiles, set in [profiles.env](scripts/claude-sandbox/profiles.env):

| Profile | Used for | Tools | Limits |
| --- | --- | --- | --- |
| `builder` | the rewriter (and repair) | Read, Glob and Grep on `/in`; Write and Edit in `/out` only | 50 turns, $5 a call |
| `critic` | the critic | none | 1 turn, $1 a call |

The builder writes `/out/asset.py`, and improves it with Edit as often as it likes. It replies
with a short plan. It also writes `/out/assetkit-wishlist.md`: the assetkit features that would
have helped it, which is how the assetkit gets improved between runs.

## What keeps it contained

**Network**
- A per-run egress network, with a [tinyproxy](scripts/claude-sandbox/images/proxy/) that
  accepts only HTTPS `CONNECT` to `^api\.anthropic\.com$` on port 443. Everything else is denied.
- One `--internal` network per call in flight. Its only other member is the proxy, so agents can't
  see each other. Network numbers are locked across processes, so two experiments can run side
  by side.
- No DNS inside the container (`--dns 127.0.0.1`). The proxy resolves the one name it allows.

**Container**
- A read-only root filesystem, with small `tmpfs` mounts for `/tmp` and the agent's home.
- `--cap-drop ALL`, `no-new-privileges`, and an unprivileged user (uid 10001).
- Memory, CPU and process limits, and a watchdog that kills the container after `timeout_s`.
- `/in` is mounted read-only (the builder also gets `scripts/assetkit` read-only), and `/out` is
  the only writable mount. The repo itself is never mounted.

**Claude Code**
- `--safe-mode`, `--strict-mcp-config`, user settings only, no session persistence, and
  permission mode `dontAsk`, so anything not allowed is denied rather than asked about.
- `WebFetch`, `WebSearch`, `Bash` and `Agent` are disallowed. The builder may write only under
  `/out`.
- Telemetry, error reporting and the auto-updater are off.

**Output checks** (`_collect` in `research/claude_code.py`), before anything is used:
- `/out` may hold only the expected files, under size limits, and no links.
- The output must not contain anything that looks like an API key.
- The stream must show the plan credential in use (`apiKeySource: none`) and the model asked for.

The asset file then goes through the pipeline's normal [source guard and Blender
container](README.md#how-does-it-work), as a local model's would.

**The credential** is a dedicated Claude plan token (`claude setup-token`). You create it in your
own terminal, store it in `~/.config/bllm/claude.env` (mode 600, folder 700), and it's passed to
containers with `--env-file`. It's never printed or committed. The scripts refuse to run if
`ANTHROPIC_API_KEY` is set anywhere, so a call can't fall back to API billing by accident.

### What it doesn't protect against

- **Anthropic's API itself.** The agent can send anything it can read to the one host it's
  allowed to reach. Its inputs are prompts, renders and the assetkit, so keep secrets out of those.
- **The plan's usage.** Each call spends the token owner's plan. The usage policy below limits
  how fast, but it can't make a call free.
- **A container escape through a Docker or kernel bug.** That's beyond these settings. Keep
  Docker Desktop up to date.
- **Code the asset file runs later in Blender.** That's the Blender container's job (see
  [Running in Docker](README.md#running-in-docker)), not this sandbox's.

## Set-up, once

```bash
# The images (the only step that downloads anything)
docker build -t bllm-proxy:1 scripts/claude-sandbox/images/proxy
docker build -t bllm-agent:2.1.323 scripts/claude-sandbox/images/agent

# The credential: create it in your own terminal, and never paste it into a chat or a file in the repo
docker run --rm -it bllm-agent:2.1.323 claude setup-token
mkdir -p ~/.config/bllm && chmod 700 ~/.config/bllm
read -rs T && printf 'CLAUDE_CODE_OAUTH_TOKEN=%s\n' "$T" > ~/.config/bllm/claude.env && chmod 600 ~/.config/bllm/claude.env; unset T
```

Revoke the token when you've finished with it.

## Running it

Use `bash` to run the scripts: zsh splits `$RUN_LABELS` differently.

```bash
# 1. Start a sandbox run: checks the images, the subnet and the credential file; creates the
#    egress network and the proxy; writes ~/bllm-sandbox/env/current.env and a cleanup ledger.
bash scripts/claude-sandbox/up.sh

# 2. The 13 sandbox checks (below). Give it any run directory that has rendered views.
BLLM_PYTHON=<conda env python> bash scripts/claude-sandbox/check.sh runs/<experiment>/<…>/<run dir>

# 3a. One experiment
caffeinate -i python -m research.experiment run research/configs/claude-sonnet-<…>.json --rewriter research.rewriter:make

# 3b. Several, each as its own sequence with its own log, two at a time (a sequence already running is adopted)
nohup caffeinate -i bash scripts/claude-sandbox/run-queue.sh 2 research/configs/claude-sonnet-a.json research/configs/claude-sonnet-b.json … \
    > experiments/_queue-<date>.log 2>&1 &

# 3c. One scotcity sub-genre on its own (01 old town … 09 contemporary; the 4-iteration configs)
bash scripts/claude-sandbox/run-scotcity.sh 03

# 4. When every run is finished: lists what's left, saves the proxy log, removes only after a typed "yes"
bash scripts/claude-sandbox/down.sh
```

Running an experiment again resumes it. `run-sequence.sh` retries a run that exits before it's
finished, then merges its wishlists. Each sequence's log is at
`experiments/<id>/sequence-<time>.log`.

### The 13 checks

`check.sh` runs these in real sandbox containers, through the same `run-call.sh` as the agents:

1. No direct route out without the proxy.
2. No DNS.
3. The proxy refuses any other host.
4. The proxy lets the API through.
5. The repo isn't there, `/in` is read-only, and it holds only the inputs.
6. The root filesystem is read-only.
7. `/out` is writable.
8. A real model call with an image gets an answer.
9. The plan credential is in use, not an API key.
10. No route to another agent's network.
11. No route to the host.
12. The builder can read `/in` and write only `/out`, with no shell.
13. The critic has no tools.

## Plan usage

Calls are billed to the plan the token belongs to: the same plan, and the same five-hour and
weekly limits, that its owner uses day to day. Every call's stream reports both windows, and the
transport keeps the latest reading.

- **The usage policy, `~/bllm-sandbox/usage-policy.json`,** is read before every call, so editing
  it changes running experiments with no restart:

  ```json
  {"ceiling": 0.9, "pace": {"five_hour": 1.0}}
  ```

  - `ceiling`: if either window is at or above this share, wait for that window to reset.
  - `pace`: keep a window at or under the share of it that has gone by, times the factor. With
    `1.0` on `five_hour`, that's 20% after one hour, 40% after two, and so on: at most 20
    points an hour. `"seven_day": 1.0` paces the weekly window the same way.

  A waiting call prints why and for how long in its sequence log.
- **`usage_ceiling` in the config** is the default when there's no policy file.
  `BLLM_USAGE_CEILING` in the environment overrides both.
- **`usage_limit_wait_s`** is the longest a call waits, for the policy or for a hard limit, before
  it fails. The Sonnet configs use 7 days, so a run waits out a weekly window instead of failing.
- **`python scripts/claude-sandbox/usage.py`** prints the latest reading. With
  `--every 300 --log experiments/_usage-<date>.log` it keeps a log, with the pace in points per
  hour.

## Where things go

| What | Where |
| --- | --- |
| Per-call inputs and outputs | `~/bllm-sandbox/runs/<run id>/<agent id>/{in,out}/`, outside the repo. `_stream.jsonl` is the audit record; read it only with field-extracting scripts, since it holds agent text |
| Run env file and cleanup ledger | `~/bllm-sandbox/env/<run id>.env`, `~/bllm-sandbox/runs/<run id>/cleanup.md` |
| Audit report per call | `runs/_sub-agent-token-reports/token-report-<branch>.md` ([research/agent_audit.py](research/agent_audit.py), template [research/templates/sub-agent-audit.md](research/templates/sub-agent-audit.md)) |
| Assetkit wishlists | `experiments/<id>/assetkit-wishlist/…`, merged into `experiments/<id>/assetkit-wishlist.md` by `python -m research.assetkit_wishlist experiments/<id>` |
| Renders, ledgers, transcripts | as for any experiment: `runs/<id>/`, `experiments/<id>/` |

## Prompts and the assetkit

The builder uses the `local-v4-agent` rewriter prompt. It's the local prompt plus a `<tools>`
section: where the renders and the assetkit source are, the reply format (a plan only, because
the file is in `/out`), and the wishlist.

The assetkit grows from the agents' wishlists. Prompt versions written before a change keep the
rules file they were run with (`docs/asset-rules.v3.md` for v2, v3, local-v2, local-v3 and
local-v3-agent), so a paused experiment resumes with exactly the prompt it started with. Newer
versions get [docs/asset-rules.md](docs/asset-rules.md). The builder can also read
[scripts/assetkit/palette-guide.md](scripts/assetkit/palette-guide.md): measured colours showing
what a palette colour looks like once rendered, since it can't render anything itself.

## Gotchas

- Run the scripts with `bash`, not `zsh`.
- `/in` is read-only, so a mount inside it needs its mount point made on the host first.
  `run-call.sh` does this for `in/assetkit/`.
- The watchdog's `sleep` is a child of its subshell. Kill both, or the sleep holds the caller's
  output pipe open for the full timeout.
- To stop a sequence cleanly, stop its `run-sequence.sh` and `research.experiment` processes, and
  let any `run-call.sh` still running finish before starting new ones. `down.sh` is the only
  thing that removes containers and networks: by run label, after you agree, never with
  `docker prune`.
