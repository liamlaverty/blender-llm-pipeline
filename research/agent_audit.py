"""Audit report for one sandboxed sub-agent call, from its ``claude -p`` stream-json record.

    python -m research.agent_audit <_stream.jsonl> --branch <name> --role <role> [--description …]

Fills ``research/templates/sub-agent-audit.md`` and writes
``runs/_sub-agent-token-reports/token-report-<branch>.md``. ``research.claude_code`` writes one after
every call; the CLI is for check runs and re-runs.

What is measured, all from the stream:

- **API calls** are distinct assistant message ids. One call can make several tool calls.
- **Tool time** runs from the assistant event holding a ``tool_use`` to the user event holding its
  ``tool_result``. The total is the union of those intervals, so parallel calls aren't counted twice.
- **Model time** per API call runs from the inputs it received (the call's start for the first, else
  the latest tool result before it) to its last streamed event.
- **Tokens** per API call come from its message usage. New context is uncached input plus cache
  writes. The next call's new context is shared equally between the tool results it received; the
  first call's is "Prompt, system prompt and tools". Output is shared equally between the call's
  tool calls, or goes to "Reasoning and report" when it made none. Thinking is only reported in total.
"""

import argparse
import collections
import datetime as dt
import json
import os
import re
import sys

from research import REPO_ROOT

TEMPLATE = os.path.join(REPO_ROOT, "research", "templates", "sub-agent-audit.md")
REPORTS_DIR = os.path.join(REPO_ROOT, "runs", "_sub-agent-token-reports")
PROMPT_ACTIVITY = "Prompt, system prompt and tools"
REASONING_ACTIVITY = "Reasoning and report"


def _time(stamp):
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


def _fmt_s(seconds):
    if seconds is None:
        return "–"
    if seconds < 60:
        return "{:.1f} s".format(seconds)
    return "{}m {:02d}s".format(int(seconds // 60), int(round(seconds % 60)))


def _pct(part, whole):
    return "{:.0f}%".format(100 * part / whole) if whole else "–"


def _n(value):
    return "{:,}".format(int(round(value)))


def branch_name(*parts):
    """A file-safe branch name: the parts joined by ``--``, each lower-case ``a-z0-9._-``."""
    return "--".join(re.sub(r"[^a-z0-9._-]+", "-", str(part).lower()).strip("-") for part in parts if part != "")


def activity(tool_name, tool_input):
    """A coarse activity label for a tool call, by tool and target."""
    path = str((tool_input or {}).get("file_path") or (tool_input or {}).get("path") or "")
    if tool_name == "Read":
        if path.startswith("/in/assetkit"):
            return "Read assetkit source"
        if path.startswith("/in/renders"):
            return "Read renders"
        if path.startswith("/out/"):
            return "Read own output"
        return "Read inputs"
    if tool_name in ("Write", "Edit"):
        name = os.path.basename(path) or "?"
        if path.startswith("/out/"):
            return "{} {}".format(tool_name, name)
        return "{} outside /out (denied)".format(tool_name)
    if tool_name in ("Glob", "Grep"):
        return "Search ({})".format(tool_name)
    return "{} (not allowed)".format(tool_name)


def analyse(events, started=None, finished=None):
    """The measures as a dict, from a list of stream-json events."""
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    denied_ids = {d.get("tool_use_id") for d in result.get("permission_denials") or []}

    calls = collections.OrderedDict()       # message id -> call
    tools = {}                               # tool_use id -> tool call
    last_input_at = started                  # when the latest inputs arrived
    pending_thinking = 0                     # estimated thinking tokens not yet given to a call
    for event in events:
        kind = event.get("type")
        at = _time(event.get("timestamp"))
        if kind == "system" and event.get("subtype") == "thinking_tokens":
            pending_thinking += event.get("estimated_tokens_delta") or 0
        if kind == "assistant":
            message = event.get("message") or {}
            call = calls.get(message.get("id"))
            if call is None:
                call = calls[message.get("id")] = {"inputs_at": last_input_at, "first_at": at, "last_at": at,
                                                   "usage": {}, "tools": [], "results_in": [], "weight": 0.0}
            call["last_at"] = at or call["last_at"]
            call["usage"] = message.get("usage") or call["usage"]
            call["weight"] += pending_thinking
            pending_thinking = 0
            for block in message.get("content") or []:
                # Its share of the output: about four characters a token
                call["weight"] += len(block.get("text") or block.get("thinking") or "") / 4
                if block.get("type") == "tool_use":
                    call["weight"] += len(json.dumps(block.get("input") or {})) / 4
                if block.get("type") == "tool_use":
                    tool = {"id": block.get("id"), "name": block.get("name"), "input": block.get("input") or {},
                            "start": at, "end": None, "call": message.get("id")}
                    tool["activity"] = activity(tool["name"], tool["input"])
                    if tool["id"] in denied_ids:
                        tool["activity"] += " (denied)" if "denied" not in tool["activity"] else ""
                    tools[tool["id"]] = tool
                    call["tools"].append(tool["id"])
        elif kind == "user":
            content = (event.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_result" and block.get("tool_use_id") in tools:
                    tools[block["tool_use_id"]]["end"] = at
            last_input_at = at or last_input_at

    # Which call received each tool's result: the first call that started after the result arrived
    ordered = list(calls.values())
    for tool in tools.values():
        receiver = next((c for c in ordered if tool["end"] and c["first_at"] and c["first_at"] >= tool["end"]), None)
        if receiver is not None:
            receiver["results_in"].append(tool["id"])

    def usage(call, key):
        return (call["usage"] or {}).get(key) or 0

    new_context = {id_: usage(c, "input_tokens") + usage(c, "cache_creation_input_tokens") for id_, c in calls.items()}
    # The stream's per-message usage holds the output counted when streaming began, not the final
    # count. The result event's total is exact, so share it between calls by what each wrote.
    result_usage = result.get("usage") or {}
    total_output = result_usage.get("output_tokens")
    if total_output is None:
        total_output = sum(usage(c, "output_tokens") for c in calls.values())
    weights = sum(c["weight"] for c in calls.values())
    for call in calls.values():
        call["output"] = total_output * call["weight"] / weights if weights else total_output / max(1, len(calls))
    tokens_new = collections.Counter()
    tokens_out = collections.Counter()
    for index, (id_, call) in enumerate(calls.items()):
        if index == 0 or not call["results_in"]:
            tokens_new[PROMPT_ACTIVITY if index == 0 else REASONING_ACTIVITY] += new_context[id_]
        else:
            for tool_id in call["results_in"]:
                tokens_new[tools[tool_id]["activity"]] += new_context[id_] / len(call["results_in"])
        output = call["output"]
        if call["tools"]:
            for tool_id in call["tools"]:
                tokens_out[tools[tool_id]["activity"]] += output / len(call["tools"])
        else:
            tokens_out[REASONING_ACTIVITY] += output

    durations = {}
    for tool in tools.values():
        durations[tool["id"]] = (tool["end"] - tool["start"]).total_seconds() if tool["end"] and tool["start"] else None
    intervals = sorted((t["start"], t["end"]) for t in tools.values() if t["start"] and t["end"])
    tool_time, cursor = 0.0, None
    for start, end in intervals:                       # union of intervals
        if cursor is None or start > cursor:
            tool_time += (end - start).total_seconds()
            cursor = end
        elif end > cursor:
            tool_time += (end - cursor).total_seconds()
            cursor = end
    model_time = 0.0
    for call in calls.values():
        begin = call["inputs_at"] or call["first_at"]
        if begin and call["last_at"]:
            model_time += max(0.0, (call["last_at"] - begin).total_seconds())

    by_activity = collections.OrderedDict()
    for tool in tools.values():
        row = by_activity.setdefault(tool["activity"], {"calls": 0, "time": 0.0})
        row["calls"] += 1
        row["time"] += durations[tool["id"]] or 0.0

    # Wall-clock: the host's own start and finish when given (they include the container's start-up,
    # as model time's first call does), else Claude Code's duration, else the stream's timestamps.
    measured = (finished - started).total_seconds() if started and finished else None
    stamps = [_time(e["timestamp"]) for e in events if e.get("timestamp")]
    started = started or (min(stamps) if stamps else None)
    finished = finished or (max(stamps) if stamps else None)
    wall = measured or (result.get("duration_ms") or 0) / 1000 or (
        (finished - started).total_seconds() if started and finished else 0)
    peaks = [usage(c, "input_tokens") + usage(c, "cache_creation_input_tokens") + usage(c, "cache_read_input_tokens")
             for c in calls.values()]
    return {
        "model": init.get("model"),
        "api_key_source": init.get("apiKeySource"),
        "cli_version": init.get("claude_code_version"),
        "tools_available": init.get("tools"),
        "wall_s": wall,
        "model_s": model_time,
        "tool_s": tool_time,
        "api_calls": len(calls),
        "tool_calls": len(tools),
        "new_context_tokens": sum(new_context.values()),
        "cache_read_tokens": sum(usage(c, "cache_read_input_tokens") for c in calls.values()),
        "output_tokens": total_output,
        "started": started,
        "finished": finished,
        "thinking_tokens": (result_usage.get("output_tokens_details") or {}).get("thinking_tokens"),
        "peak_context": max(peaks) if peaks else 0,
        "reported": {"num_turns": result.get("num_turns"), "duration_ms": result.get("duration_ms"),
                     "duration_api_ms": result.get("duration_api_ms"), "total_cost_usd": result.get("total_cost_usd"),
                     "input_tokens": result_usage.get("input_tokens"), "output_tokens": result_usage.get("output_tokens"),
                     "cache_read_input_tokens": result_usage.get("cache_read_input_tokens"),
                     "cache_creation_input_tokens": result_usage.get("cache_creation_input_tokens")},
        "result": {"subtype": result.get("subtype"), "is_error": result.get("is_error"),
                   "stop_reason": result.get("stop_reason"), "terminal_reason": result.get("terminal_reason"),
                   "api_error_status": result.get("api_error_status")},
        "denials": [{"tool": d.get("tool_name"), "target": (d.get("tool_input") or {}).get("file_path")}
                    for d in result.get("permission_denials") or []],
        "api_retries": sum(1 for e in events if e.get("type") == "system" and e.get("subtype") == "api_retry"),
        "rate_limit": next((e.get("rate_limit_info") for e in reversed(events) if e.get("type") == "rate_limit_event"), None),
        "time_by_activity": by_activity,
        "tokens_by_activity": {name: {"new_context": tokens_new.get(name, 0), "output": tokens_out.get(name, 0)}
                               for name in list(tokens_new) + [n for n in tokens_out if n not in tokens_new]},
        "slowest": sorted(({"tool": t["name"], "activity": t["activity"],
                            "target": str(t["input"].get("file_path") or t["input"].get("pattern") or "")[:80],
                            "seconds": durations[t["id"]]} for t in tools.values() if durations[t["id"]] is not None),
                          key=lambda row: -row["seconds"])[:5],
    }


def _table(header, rows):
    if not rows:
        return "None."
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def render(data, branch, role, agent_id, description, effort, started, finished, notes=()):
    with open(TEMPLATE, encoding="utf-8") as handle:
        template = handle.read()
    wall = data["wall_s"]
    reported = data["reported"]
    started = started or data["started"]
    finished = finished or data["finished"]
    time_rows = [(name, row["calls"], _fmt_s(row["time"]), _pct(row["time"], data["tool_s"]))
                 for name, row in sorted(data["time_by_activity"].items(), key=lambda kv: -kv[1]["time"])]
    time_rows.append(("Model (all API calls)", data["api_calls"], _fmt_s(data["model_s"]), _pct(data["model_s"], wall) + " of wall"))
    token_rows = [(name, _n(row["new_context"]), _n(row["output"]))
                  for name, row in sorted(data["tokens_by_activity"].items(),
                                          key=lambda kv: -(kv[1]["new_context"] + kv[1]["output"]))]
    slow_rows = [(row["tool"], row["activity"], "`{}`".format(row["target"]) if row["target"] else "", _fmt_s(row["seconds"]))
                 for row in data["slowest"]]
    note_lines = list(notes)
    note_lines.append("Output by activity is estimated: the total is exact (the result event), shared between API "
                      "calls by the text, tool input and estimated thinking each one wrote.")
    result = data["result"]
    note_lines.append("Result: `{}`{}, stop reason `{}`, terminal reason `{}`.".format(
        result["subtype"], " (error)" if result["is_error"] else "", result["stop_reason"], result["terminal_reason"]))
    note_lines.append("Credential source: `{}`; Claude Code {}; tools available: {}.".format(
        data["api_key_source"], data["cli_version"], ", ".join(data["tools_available"] or []) or "none"))
    if data["denials"]:
        note_lines.append("Permission denials: " + "; ".join(
            "{} {}".format(d["tool"], d["target"] or "").strip() for d in data["denials"]) + ".")
    if data["api_retries"]:
        note_lines.append("API retries: {}.".format(data["api_retries"]))
    if reported.get("total_cost_usd") is not None:
        note_lines.append("API-equivalent cost reported by Claude Code: ${:.4f} (the plan pays; no money is spent).".format(
            reported["total_cost_usd"]))
    windows = ((data["rate_limit"] or {}).get("unifiedWindows") or {})
    if windows:
        note_lines.append("Plan usage after the call: " + ", ".join(
            "{} {:.0%}".format(name.replace("_", "-"), window.get("utilization") or 0) for name, window in windows.items()) + ".")
    values = {
        "role": role, "description": description, "branch": branch, "agent_id": agent_id,
        "model": data["model"] or "?", "effort": effort or "?",
        "started": started.strftime("%Y-%m-%d %H:%M:%S UTC") if started else "?",
        "finished": finished.strftime("%Y-%m-%d %H:%M:%S UTC") if finished else "?",
        "wall_time": _fmt_s(wall),
        "model_time": _fmt_s(data["model_s"]), "model_time_pct": _pct(data["model_s"], wall),
        "tool_time": _fmt_s(data["tool_s"]), "tool_time_pct": _pct(data["tool_s"], wall),
        "api_calls": data["api_calls"], "tool_calls": data["tool_calls"],
        "new_context_tokens": _n(data["new_context_tokens"]), "cache_read_tokens": _n(data["cache_read_tokens"]),
        "output_tokens": _n(data["output_tokens"]),
        "thinking_tokens": _n(data["thinking_tokens"]) if data["thinking_tokens"] is not None else "?",
        "peak_context": _n(data["peak_context"]),
        "reported": "{} in + {} cache write + {} cache read + {} out / {} turns / {}".format(
            _n(reported.get("input_tokens") or 0), _n(reported.get("cache_creation_input_tokens") or 0),
            _n(reported.get("cache_read_input_tokens") or 0), _n(reported.get("output_tokens") or 0),
            reported.get("num_turns"), _fmt_s((reported.get("duration_ms") or 0) / 1000)),
        "time_table": _table(("Activity", "Calls", "Time", "Share of tool time"), time_rows),
        "token_table": _table(("Activity", "New context", "Output"), token_rows),
        "slowest_table": _table(("Tool", "Activity", "Target", "Time"), slow_rows),
        "notes": "\n".join("- " + line for line in note_lines),
        "json": json.dumps(dict(data, branch=branch, role=role, agent_id=agent_id,
                                started=started.isoformat() if started else None,
                                finished=finished.isoformat() if finished else None,
                                wall_s=round(wall, 3)),
                           default=str, sort_keys=True).replace("--", "-\\u002d"),   # never close the comment
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda match: str(values.get(match.group(1), match.group(0))), template)


def write_report(stream_path, branch, role, agent_id="", description="", effort=None, started=None, finished=None,
                 notes=(), reports_dir=REPORTS_DIR):
    """Write ``token-report-<branch>.md`` for one call's stream; return its path."""
    with open(stream_path, encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    data = analyse(events, started, finished)
    os.makedirs(reports_dir, exist_ok=True)
    path = os.path.join(reports_dir, "token-report-{}.md".format(branch))
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(render(data, branch, role, agent_id, description, effort, started, finished, notes))
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.agent_audit", description=__doc__.splitlines()[0])
    parser.add_argument("stream")
    parser.add_argument("--branch", required=True)
    parser.add_argument("--role", required=True)
    parser.add_argument("--agent-id", default="")
    parser.add_argument("--description", default="")
    parser.add_argument("--effort")
    args = parser.parse_args(argv)
    print(write_report(args.stream, branch_name(args.branch), args.role, args.agent_id, args.description, args.effort))
    return 0


if __name__ == "__main__":
    sys.exit(main())
