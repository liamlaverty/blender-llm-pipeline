"""The ``claude-code`` transport: each model call is one sandboxed ``claude -p`` agent.

Selected by ``"provider": {"transport": "claude-code"}`` in an experiment config. ``ModelClient``
calls ``sdk.beta.messages.stream(**request)`` as it does for the Claude API or LM Studio; this
module answers it by running ``scripts/claude-sandbox/run-call.sh`` (the sandbox in
``_notes/tasks/autoresearch.docker-infra.impl-plan.md``: its own ``--internal`` network, egress only
to ``api.anthropic.com`` through the proxy, read-only inputs, ``/out`` as the only writable path).

- **Profiles:** ``rewriter`` and ``repair`` run as the *builder* (``Read``, ``Glob``, ``Grep`` on
  ``/in``; ``Write``/``Edit`` only in ``/out``; up to 50 turns). Every other role runs as the
  *critic* (no tools, one turn). The profiles are in ``scripts/claude-sandbox/profiles.env``.
- **Inputs:** ``/in/system.md``, ``/in/request.jsonl`` (the request's user message as stream-json,
  images included), ``/in/renders/*.png`` (the same images as files) and, for the builder,
  ``/in/assetkit/`` (read-only).
- **The builder's output:** ``/out/asset.py`` becomes the reply text as ``PLAN: …`` plus one python
  block, the form the ``local-v3`` parser reads, so the rewriter is unchanged. ``/out/assetkit-wishlist.md``
  is copied to ``<experiment>/assetkit-wishlist/<loop>/<iteration>-<role>.md``.
- **Checks on the output** (spec §9) before anything is read: the init event's model and
  ``apiKeySource: none``, the result event, no links, only the expected files under size caps, and
  no credential in any of them.
- **Errors** carry a ``status_code`` (and a ``body``), so ``research.client.classify`` sorts them as
  for the API. A plan usage limit (a ``rate_limit_event`` with status ``rejected``) waits for the
  reset inside the call, up to ``usage_limit_wait_s``.
- **Audit:** after every call, ``research.agent_audit`` writes
  ``runs/_sub-agent-token-reports/token-report-<branch>.md``.

Never passes the host environment to the container; the credential is only in the env file that
``run-call.sh`` hands to Docker.
"""

import base64
import contextlib
import datetime as dt
import fcntl
import hashlib
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
import types

from research import REPO_ROOT, agent_audit

RUN_CALL = os.path.join(REPO_ROOT, "scripts", "claude-sandbox", "run-call.sh")
DEFAULT_ENV = os.path.join(os.path.expanduser("~"), "bllm-sandbox", "env", "current.env")
BUILDER_ROLES = ("rewriter", "repair")
NET_INDICES = range(4, 40)                  # 1-3 are the checks' (spec §3.2)
ALLOWED_OUT = {"_stream.jsonl": 64 << 20, "_stderr.log": 1 << 20, "asset.py": 256 << 10,
               "assetkit-wishlist.md": 32 << 10}
CREDENTIAL_MARKER = b"sk-ant-"              # the prefix of every Anthropic token and key
DEFAULT_USAGE_LIMIT_WAIT_S = 6 * 3600
WINDOW_SECONDS = {"five_hour": 5 * 3600, "seven_day": 7 * 24 * 3600}   # the plan's usage windows
DEFAULT_TIMEOUT_S = 1800
_FENCE = re.compile(r"```\w*\s*\n.*?```", re.DOTALL)


class SandboxError(Exception):
    """An error with an HTTP-like status, so ``research.client.classify`` treats it as the API's."""

    def __init__(self, message, status_code, error_type="api_error", retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.body = {"error": {"type": error_type, "message": message}}
        headers = {"retry-after": str(retry_after)} if retry_after is not None else {}
        self.response = types.SimpleNamespace(headers=headers)


def _client_error(message):
    return SandboxError(message, 400, "invalid_request_error")


def _transient(message, status=503, error_type="api_error", retry_after=None):
    return SandboxError(message, status, error_type, retry_after)


def read_env(path):
    """``KEY='value'`` lines of a sandbox run env file (no secrets in it)."""
    values = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key] = shlex.split(value)[0] if value else ""
    return values


class _IndexPool:
    """Network indices, one per call in flight, so no two live agents share a network (spec §3.2).

    Threads in this process share the free list; other processes (two experiments run side by side)
    are kept off an index by an exclusive ``flock`` on ``<lock_dir>/net-<n>.lock``, which the OS
    releases if a process dies.
    """

    def __init__(self, indices, lock_dir=None):
        self._free = list(indices)
        self._lock = threading.Condition()
        self._lock_dir = lock_dir

    def _lock_path(self, index):
        directory = self._lock_dir or os.environ.get("BLLM_LOCK_DIR") or os.path.expanduser("~/bllm-sandbox/locks")
        os.makedirs(directory, exist_ok=True)
        return os.path.join(directory, "net-{}.lock".format(index))

    def _claim(self):
        """An index free here and not locked by another process, with its open lock file; or None."""
        for index in list(self._free):
            handle = open(self._lock_path(index), "a")
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                handle.close()
                continue
            self._free.remove(index)
            return index, handle
        return None

    @contextlib.contextmanager
    def lease(self):
        with self._lock:
            claimed = self._claim()
            while claimed is None:
                self._lock.wait(timeout=5)       # another process may release one without notifying us
                claimed = self._claim()
        index, handle = claimed
        try:
            yield index
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()
            with self._lock:
                self._free.append(index)
                self._lock.notify()


class ClaudeCodeSDK:
    """The ``sdk`` object ``ModelClient`` uses: ``.beta.messages.stream(**request)``."""

    _counter = itertools.count(1)
    # The plan's usage windows as the last call reported them, shared by every loop in the process:
    # {"five_hour": {"utilization": 0.42, "resetsAt": 1795176600}, ...}.
    _windows = {}
    _windows_lock = threading.Lock()
    # One pool for the process: every loop has its own ModelClient and SDK, but they share the networks.
    shared_pool = _IndexPool(NET_INDICES)

    def __init__(self, provider, runner=None, sleep=time.sleep, now=None, env_path=None, reports_dir=None):
        self.provider = provider or {}
        self.timeout_s = float(self.provider.get("timeout_s", DEFAULT_TIMEOUT_S))
        self.usage_limit_wait_s = float(self.provider.get("usage_limit_wait_s", DEFAULT_USAGE_LIMIT_WAIT_S))
        self.usage_ceiling = self.provider.get("usage_ceiling")
        self.env_path = env_path or os.environ.get("BLLM_ENV") or DEFAULT_ENV
        self.runner = runner or self._run
        self.sleep = sleep
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self.reports_dir = reports_dir or agent_audit.REPORTS_DIR
        self.pool = ClaudeCodeSDK.shared_pool
        self._context = threading.local()
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(stream=self.stream))

    # -- ModelClient's hand-over ------------------------------------------------------

    def bind(self, role, loop, iteration, experiment_dir):
        """Called by ``ModelClient.call`` before ``stream``: this thread's next call's identity."""
        self._context.value = {"role": role, "loop": loop, "iteration": iteration, "experiment_dir": experiment_dir}

    @contextlib.contextmanager
    def stream(self, **request):
        context = getattr(self._context, "value", None) or {"role": "unknown", "loop": "none", "iteration": None,
                                                            "experiment_dir": None}
        yield types.SimpleNamespace(get_final_message=lambda: self._call(request, context))

    # -- one call ---------------------------------------------------------------------

    def _call(self, request, context):
        thinking = (request.get("thinking") or {}).get("type")
        if thinking == "disabled":
            raise _client_error("thinking 'disabled' isn't supported: Sonnet 5.5 rejects it; use 'adaptive'")
        if (request.get("output_config") or {}).get("format"):
            raise _client_error("structured output isn't supported by the claude-code transport yet")
        if len(request.get("messages") or []) != 1 or request["messages"][0].get("role") != "user":
            raise _client_error("the claude-code transport takes exactly one user message")
        if not os.path.exists(self.env_path):
            raise _client_error("no sandbox run: run `bash scripts/claude-sandbox/up.sh` (missing {})".format(self.env_path))
        env = read_env(self.env_path)
        waited = 0.0
        while True:
            hold = self._usage_hold()
            if hold is not None:
                until, why = hold
                wait = max(60.0, until - time.time() + 30)
                if waited + wait > self.usage_limit_wait_s:
                    raise _transient("plan usage: {}; {:.0f} min to wait, past usage_limit_wait_s".format(why, wait / 60),
                                     429, "rate_limit_error")
                print("{} plan usage: {}; {} waits {:.0f} min".format(
                    dt.datetime.now(dt.timezone.utc).strftime("%H:%MZ"), why, context["role"], wait / 60), flush=True)
                self.sleep(wait)
                waited += wait
                continue
            outcome = self._attempt(request, context, env)
            if outcome["usage_limit_reset"] is None:
                return outcome["message"]
            wait = max(60.0, outcome["usage_limit_reset"] - time.time() + 60)
            if waited + wait > self.usage_limit_wait_s:
                raise _transient("plan usage limit; reset is {:.0f} min away, past usage_limit_wait_s".format(wait / 60),
                                 429, "rate_limit_error")
            self.sleep(wait)
            waited += wait

    def _attempt(self, request, context, env):
        role = context["role"]
        profile = "builder" if role in BUILDER_ROLES else "critic"
        loop = context["loop"] or "none"
        loop_hash = hashlib.sha256(loop.encode()).hexdigest()[:8]
        iteration = context["iteration"]
        # The counter restarts with each process, and two experiments can share loop names, so skip
        # any call directory an earlier process already used.
        while True:
            agent_id = "{}-{}-i{}-{}".format(re.sub(r"[^a-z0-9]", "", role.lower()) or "call", loop_hash,
                                              "x" if iteration is None else "{:02d}".format(iteration),
                                              next(self._counter))
            call_dir = os.path.join(env["SANDBOX"], "runs", env["RUN_ID"], agent_id)
            if not os.path.exists(call_dir):
                break
        in_dir, out_dir = os.path.join(call_dir, "in"), os.path.join(call_dir, "out")
        os.makedirs(in_dir)
        os.makedirs(out_dir)
        self._write_inputs(request, in_dir)

        effort = (request.get("output_config") or {}).get("effort") or "high"
        experiment = os.path.basename(os.path.normpath(context["experiment_dir"])) if context["experiment_dir"] else "none"
        call_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.path.expanduser("~"),
                    "BLLM_ENV": self.env_path, "MODEL": request["model"], "EFFORT": effort,
                    "MAX_TOKENS": str(request.get("max_tokens") or 24000), "EXPERIMENT": experiment,
                    "TIMEOUT_S": str(int(self.timeout_s))}
        started = self.now()
        with self.pool.lease() as index:
            code, output = self.runner(["bash", RUN_CALL, agent_id, str(index), call_dir, profile], call_env,
                                       self.timeout_s + 120)
        finished = self.now()
        stream_path = os.path.join(out_dir, "_stream.jsonl")
        if code == 2 and not os.path.exists(stream_path):
            raise _client_error("run-call.sh refused: {}".format(output.strip()[-500:]))
        events = self._read_events(stream_path)
        if not events:
            raise _transient("the agent wrote no stream (exit {}): {}".format(code, output.strip()[-300:]))

        self._note_windows(events)
        rejected = [e for e in events if e.get("type") == "rate_limit_event"
                    and (e.get("rate_limit_info") or {}).get("status") == "rejected"]
        result = next((e for e in reversed(events) if e.get("type") == "result"), None)
        branch = agent_audit.branch_name(experiment, loop.replace("/", "--"),
                                         "i{:02d}".format(iteration) if iteration is not None else "post", role,
                                         str(agent_id.rsplit("-", 1)[-1]))
        notes = ["Sandbox run `{}`, call directory `{}`, profile `{}`.".format(env["RUN_ID"], call_dir, profile)]
        if rejected and (result is None or result.get("is_error")):
            reset = (rejected[-1]["rate_limit_info"] or {}).get("resetsAt")
            self._audit(stream_path, branch, role, agent_id, loop, iteration, effort, started, finished,
                        notes + ["Stopped by the plan's usage limit; waiting for the reset."])
            return {"message": None, "usage_limit_reset": float(reset) if reset else time.time() + 3600}
        problems = self._collect(out_dir, events, request["model"])
        if problems:
            self._audit(stream_path, branch, role, agent_id, loop, iteration, effort, started, finished,
                        notes + ["Output refused: " + "; ".join(problems)])
            raise _client_error("the agent's output failed the collection checks: " + "; ".join(problems))
        if result is None:
            raise _transient("the agent stopped without a result event (exit {}, timeout or killed)".format(code))
        if result.get("is_error") and result.get("subtype") not in ("error_max_turns", "error_max_budget_usd"):
            status = result.get("api_error_status")
            text = str(result.get("result") or result.get("subtype"))
            if isinstance(status, int) and (status in (408, 409, 429) or status >= 500):
                raise _transient("API error {} in the agent: {}".format(status, text[:300]), status)
            if isinstance(status, int):
                raise _client_error("API error {} in the agent: {}".format(status, text[:300]))
            raise _transient("the agent failed: {}".format(text[:300]))

        message = self._message(events, result, request, out_dir, notes)
        self._copy_wishlist(out_dir, context, role, notes)
        self._audit(stream_path, branch, role, agent_id, loop, iteration, effort, started, finished, notes)
        return {"message": message, "usage_limit_reset": None}

    # -- the usage policy: a ceiling, and a pace ---------------------------------------

    def _policy(self):
        """The usage policy for the next call.

        ``usage_ceiling`` from the config, overridden by ``~/bllm-sandbox/usage-policy.json``
        (``BLLM_USAGE_POLICY`` names another file), overridden by ``BLLM_USAGE_CEILING``. The file is
        read before every call, so a running experiment follows edits to it:
            {"ceiling": 0.9, "pace": {"five_hour": 1.0}}
        ``pace`` keeps a window's utilization at or under ``factor`` x the share of the window
        that has gone by: with 1.0 on five_hour, 20% after one hour, 40% after two, and so on.
        """
        policy = {"ceiling": self.usage_ceiling, "pace": {}}
        path = os.environ.get("BLLM_USAGE_POLICY") or os.path.expanduser("~/bllm-sandbox/usage-policy.json")
        try:
            with open(path, encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                if loaded.get("ceiling") is not None:
                    policy["ceiling"] = float(loaded["ceiling"])
                policy["pace"] = {k: float(v) for k, v in (loaded.get("pace") or {}).items() if k in WINDOW_SECONDS}
        except (OSError, ValueError, TypeError, AttributeError):
            pass                                  # no file, or a half-written one: the config's ceiling alone
        if os.environ.get("BLLM_USAGE_CEILING"):
            policy["ceiling"] = float(os.environ["BLLM_USAGE_CEILING"])
        return policy

    @classmethod
    def _note_windows(cls, events):
        for event in events:
            info = event.get("rate_limit_info") if event.get("type") == "rate_limit_event" else None
            for name, window in ((info or {}).get("unifiedWindows") or {}).items():
                if isinstance(window, dict) and "utilization" in window and "resetsAt" in window:
                    with cls._windows_lock:
                        cls._windows[name] = {"utilization": float(window["utilization"]),
                                              "resetsAt": float(window["resetsAt"])}

    def _usage_hold(self):
        """``(until, why)`` if the next call must wait for the plan's usage, else None.

        Uses the windows the last call reported. A window whose reset has passed is forgotten until
        a call reports it again.
        """
        policy = self._policy()
        now = time.time()
        holds = []
        with self._windows_lock:
            for name in [n for n, w in self._windows.items() if w["resetsAt"] <= now]:
                del self._windows[name]
            windows = dict(self._windows)
        for name, w in windows.items():
            used, reset = w["utilization"], w["resetsAt"]
            if policy["ceiling"] is not None and used >= policy["ceiling"]:
                holds.append((reset, "{} at {:.0f}%, over the {:.0f}% ceiling".format(name, 100 * used,
                                                                                 100 * policy["ceiling"])))
            factor = policy["pace"].get(name)
            if factor and name in WINDOW_SECONDS:
                length = WINDOW_SECONDS[name]
                start = reset - length
                allowed = factor * (now - start) / length
                if used > allowed:
                    holds.append((min(reset, start + used * length / factor),
                                  "{} at {:.0f}%, ahead of the {:.0f}% pace allows now".format(name, 100 * used,
                                                                                            100 * allowed)))
        return max(holds) if holds else None

    # -- pieces -----------------------------------------------------------------------

    @staticmethod
    def _write_inputs(request, in_dir):
        system = request.get("system") or ""
        if isinstance(system, list):
            system = "\n\n".join(block.get("text", "") for block in system if block.get("type") == "text")
        with open(os.path.join(in_dir, "system.md"), "w", encoding="utf-8") as handle:
            handle.write(system)
        content = request["messages"][0]["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        blocks, caption, renders = [], "", 0
        for block in content:
            block = {k: v for k, v in block.items() if k != "cache_control"}
            if block.get("type") == "text":
                caption = block.get("text", "")
            elif block.get("type") == "image" and (block.get("source") or {}).get("type") == "base64":
                renders += 1
                slug = re.sub(r"[^a-z0-9]+", "-", caption.lower()).strip("-")[:60] or "image"
                os.makedirs(os.path.join(in_dir, "renders"), exist_ok=True)
                with open(os.path.join(in_dir, "renders", "{:02d}-{}.png".format(renders, slug)), "wb") as handle:
                    handle.write(base64.b64decode(block["source"]["data"]))
            blocks.append(block)
        with open(os.path.join(in_dir, "request.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"type": "user", "message": {"role": "user", "content": blocks}}) + "\n")

    @staticmethod
    def _run(argv, env, timeout):
        try:
            done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            return 124, str(exc)
        return done.returncode, (done.stdout or "") + (done.stderr or "")

    @staticmethod
    def _read_events(path):
        if not os.path.exists(path):
            return []
        events = []
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
        return events

    @staticmethod
    def _collect(out_dir, events, model):
        """Spec §9's checks on one call's ``/out``; the problems found (empty: it passed)."""
        problems = []
        for root, dirs, files in os.walk(out_dir):
            for name in dirs + files:
                path = os.path.join(root, name)
                rel = os.path.relpath(path, out_dir)
                if os.path.islink(path):
                    problems.append("a link: {}".format(rel))
                elif os.path.isdir(path) or rel not in ALLOWED_OUT:
                    problems.append("an unexpected file: {}".format(rel))
                elif os.path.getsize(path) > ALLOWED_OUT[rel]:
                    problems.append("{} is too big".format(rel))
                else:
                    with open(path, "rb") as handle:
                        if CREDENTIAL_MARKER in handle.read():
                            problems.append("a credential-like string in {}".format(rel))
        init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
        if init is None:
            problems.append("no init event")
        else:
            if init.get("apiKeySource") != "none":
                problems.append("apiKeySource is {!r}, not the plan token".format(init.get("apiKeySource")))
            if init.get("model") != model:
                problems.append("the model is {!r}, not {!r}".format(init.get("model"), model))
        return problems

    @staticmethod
    def _message(events, result, request, out_dir, notes):
        """A message-like object for ``ModelClient``: content, usage, model, stop_reason."""
        thinking, texts, served = [], [], None
        for event in events:
            if event.get("type") != "assistant":
                continue
            message = event.get("message") or {}
            served = message.get("model") or served
            for block in message.get("content") or []:
                if block.get("type") == "thinking" and block.get("thinking"):
                    thinking.append(block["thinking"])
        final = str(result.get("result") or "")
        asset_path = os.path.join(out_dir, "asset.py")
        if os.path.exists(asset_path):
            with open(asset_path, encoding="utf-8") as handle:
                asset = handle.read()
            plan = _FENCE.sub("", final).strip() or "PLAN: (no plan given)"
            if not plan.startswith("PLAN:"):
                plan = "PLAN: " + plan
            texts.append("{}\n\n```python\n{}\n```".format(plan, asset.rstrip("\n")))
            notes.append("Builder wrote `/out/asset.py` ({} bytes).".format(len(asset.encode())))
        else:
            texts.append(final)
            if (request.get("messages") or [{}])[0].get("role") == "user" and result.get("num_turns", 1) > 1:
                notes.append("No `/out/asset.py`: the final message was passed through.")
        if result.get("subtype") in ("error_max_turns", "error_max_budget_usd"):
            notes.append("Stopped at the profile's limit: `{}`.".format(result.get("subtype")))
        usage = result.get("usage") or {}
        content = [types.SimpleNamespace(type="thinking", thinking=text) for text in thinking]
        content += [types.SimpleNamespace(type="text", text=text) for text in texts]
        stop = result.get("stop_reason") or "end_turn"
        return types.SimpleNamespace(
            content=content,
            usage=types.SimpleNamespace(**{key: usage.get(key) or 0 for key in (
                "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}),
            model=served or request["model"],
            stop_reason="end_turn" if stop in ("tool_use", "max_turns") else stop,
        )

    @staticmethod
    def _copy_wishlist(out_dir, context, role, notes):
        if role not in BUILDER_ROLES:
            return
        source = os.path.join(out_dir, "assetkit-wishlist.md")
        if not os.path.exists(source):
            notes.append("No assetkit wishlist was written.")
            return
        if not context["experiment_dir"]:
            return
        target_dir = os.path.join(context["experiment_dir"], "assetkit-wishlist", *(context["loop"] or "none").split("/"))
        os.makedirs(target_dir, exist_ok=True)
        stem = "{}-{}".format("post" if context["iteration"] is None else "{:02d}".format(context["iteration"]), role)
        target = os.path.join(target_dir, stem + ".md")
        counter = 2
        while os.path.exists(target):
            target = os.path.join(target_dir, "{}-{}.md".format(stem, counter))
            counter += 1
        shutil.copyfile(source, target)   # a copy of a regular file, already checked; never run
        notes.append("Assetkit wishlist: `{}`.".format(os.path.relpath(target, REPO_ROOT)))

    def _audit(self, stream_path, branch, role, agent_id, loop, iteration, effort, started, finished, notes):
        description = "{} iteration {}".format(loop, iteration if iteration is not None else "(post)")
        try:
            agent_audit.write_report(stream_path, branch, role, agent_id, description, effort, started, finished,
                                     notes, reports_dir=self.reports_dir)
        except Exception as exc:   # the report is for people; never fail a call over it
            notes.append("audit report failed: {}".format(exc))
