# Claude sandbox scripts

How the sandbox works, what it protects against, set-up, running and plan usage are all in
[SANDBOX.md](../../SANDBOX.md) at the top of the repo. This is the list of files.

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

Also here: `usage.py`, which prints plan usage now, or keeps a log of it.
