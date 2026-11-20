"""Plan usage as the sandboxed calls last reported it, and its pace.

    python scripts/claude-sandbox/usage.py                 # one line now
    python scripts/claude-sandbox/usage.py --every 600     # a line every 10 minutes, appended to --log

Reads only the ``rate_limit_event`` lines of the newest ``_stream.jsonl`` files under the current
sandbox run (``~/bllm-sandbox/env/current.env``), field by field; it never prints agent text. Each
line: the five-hour and seven-day windows' utilization and time to reset, the number of calls that
finished in the last hour, and the five-hour pace in points per hour since the previous line.
"""

import argparse
import datetime as dt
import glob
import json
import os
import shlex
import time


def _env(path):
    values = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            key, sep, value = line.strip().partition("=")
            if sep:
                values[key] = shlex.split(value)[0] if value else ""
    return values


def latest(run_dir, newest=40):
    """(windows, calls in the last hour): windows from the newest stream that reports them."""
    streams = sorted(glob.glob(os.path.join(run_dir, "*", "out", "_stream.jsonl")), key=os.path.getmtime)
    hour_ago = time.time() - 3600
    recent = sum(1 for path in streams if os.path.getmtime(path) >= hour_ago)
    for path in reversed(streams[-newest:]):
        windows = None
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"rate_limit_event"' not in line:
                    continue
                try:
                    info = json.loads(line).get("rate_limit_info") or {}
                except ValueError:
                    continue
                windows = info.get("unifiedWindows") or windows
        if windows:
            return windows, recent
    return {}, recent


def line(windows, recent, previous):
    now = time.time()
    parts = [dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")]
    for name in ("five_hour", "seven_day"):
        w = windows.get(name) or {}
        if "utilization" in w:
            left = (float(w.get("resetsAt", now)) - now) / 3600
            parts.append("{} {:.0f}% (resets in {:.1f} h)".format(name, 100 * float(w["utilization"]), left))
    parts.append("{} calls in the last hour".format(recent))
    five = (windows.get("five_hour") or {}).get("utilization")
    if previous and five is not None and previous[1] is not None and five >= previous[1]:
        hours = (now - previous[0]) / 3600
        if hours > 0:
            parts.append("pace {:.0f} points/h".format(100 * (five - previous[1]) / hours))
    return " | ".join(parts), (now, five)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--every", type=float, help="seconds between lines; omit for one line")
    parser.add_argument("--log", help="append lines here as well as printing them")
    args = parser.parse_args()
    env = _env(os.environ.get("BLLM_ENV") or os.path.expanduser("~/bllm-sandbox/env/current.env"))
    run_dir = os.path.join(env["SANDBOX"], "runs", env["RUN_ID"])
    previous = None
    while True:
        windows, recent = latest(run_dir)
        text, previous = line(windows, recent, previous)
        print(text, flush=True)
        if args.log:
            with open(args.log, "a", encoding="utf-8") as handle:
                handle.write(text + "\n")
        if not args.every:
            return 0
        time.sleep(args.every)


if __name__ == "__main__":
    raise SystemExit(main())
