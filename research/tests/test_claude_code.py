"""The claude-code transport, the sub-agent audit and the wishlist merge. A fake run-call.sh; no Docker, no network."""

import base64
import json
import os
import threading
import time

import pytest

from research import agent_audit, assetkit_wishlist, config as config_module, rewriter
from research.claude_code import ClaudeCodeSDK, SandboxError
from research.client import ClientError, ModelClient, classify, default_sdk
from research.ledger import Ledger
from research.tests.fakes import FakeSDK, message

MODEL = "claude-sonnet-5-5"
PRICES = {MODEL: {"input": 2.0, "output": 10.0, "cache_read": 0.1, "cache_write": 2.5}}
PNG = base64.b64encode(b"\x89PNG fake").decode()
ASSET = 'from assetkit import add_box\n\nCONFIG = {}\n\n\ndef build():\n    add_box("x", size=(1, 1, 1))\n'
FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def _events(text="PLAN: built it.", model=MODEL, key_source="none", is_error=False, subtype="success",
            api_error_status=None, rate_limit="allowed", tools=True):
    t0 = "2026-11-20T10:00:0{}.000Z"
    events = [{"type": "system", "subtype": "init", "model": model, "apiKeySource": key_source,
               "claude_code_version": "2.1.323", "tools": ["Read", "Write"] if tools else []},
              {"type": "system", "subtype": "thinking_tokens", "estimated_tokens_delta": 40}]
    if tools:
        events += [
            {"type": "assistant", "timestamp": t0.format(1), "message": {"id": "m1", "model": model, "content": [
                {"type": "thinking", "thinking": ""},
                {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/in/assetkit/__init__.py"}},
                {"type": "tool_use", "id": "t2", "name": "Write", "input": {"file_path": "/out/asset.py", "content": ASSET}}],
                "usage": {"input_tokens": 5, "cache_creation_input_tokens": 3000, "cache_read_input_tokens": 0, "output_tokens": 2}}},
            {"type": "user", "timestamp": t0.format(2), "message": {"content": [{"type": "tool_result", "tool_use_id": "t1"}]}},
            {"type": "user", "timestamp": t0.format(3), "message": {"content": [{"type": "tool_result", "tool_use_id": "t2"}]}},
        ]
    events += [
        {"type": "assistant", "timestamp": t0.format(5), "message": {"id": "m2", "model": model, "content": [
            {"type": "text", "text": text}],
            "usage": {"input_tokens": 1, "cache_creation_input_tokens": 400, "cache_read_input_tokens": 3000, "output_tokens": 1}}},
        {"type": "rate_limit_event", "rate_limit_info": {"status": rate_limit, "resetsAt": time.time() + 120,
                                                          "unifiedWindows": {"five_hour": {"utilization": 0.2}}}},
        {"type": "result", "subtype": subtype, "is_error": is_error, "result": text, "num_turns": 3,
         "duration_ms": 5000, "total_cost_usd": 0.02, "stop_reason": "end_turn", "api_error_status": api_error_status,
         "permission_denials": [], "usage": {"input_tokens": 6, "cache_creation_input_tokens": 3400,
                                             "cache_read_input_tokens": 3000, "output_tokens": 300,
                                             "output_tokens_details": {"thinking_tokens": 40}}},
    ]
    return events


class FakeRunner:
    """Stands in for ``bash run-call.sh``: records argv and env, writes the scripted /out files."""

    def __init__(self, *scripts, hold=None):
        self.scripts = list(scripts)
        self.calls = []
        self.hold = hold

    def __call__(self, argv, env, timeout):
        self.calls.append((argv, env))
        if self.hold:
            self.hold()
        script = self.scripts.pop(0) if len(self.scripts) > 1 else self.scripts[0]
        out = os.path.join(argv[4], "out")
        files = dict(script.get("files") or {})
        with open(os.path.join(out, "_stream.jsonl"), "w") as handle:
            for event in script.get("events", _events()):
                handle.write(json.dumps(event) + "\n")
        for name, body in files.items():
            with open(os.path.join(out, name), "w") as handle:
                handle.write(body)
        return script.get("code", 0), ""


@pytest.fixture
def sandbox(tmp_path):
    env = tmp_path / "current.env"
    env.write_text("RUN_ID='20261120-000000'\nSANDBOX='{}'\n".format(tmp_path / "sbx"))
    return {"env": str(env), "reports": str(tmp_path / "reports"), "experiment": str(tmp_path / "experiments" / "exp-1")}


def _sdk(sandbox, runner, sleeps=None):
    return ClaudeCodeSDK({"transport": "claude-code", "timeout_s": 60}, runner=runner, env_path=sandbox["env"],
                         reports_dir=sandbox["reports"], sleep=(sleeps.append if sleeps is not None else lambda s: None))


def _client(sandbox, sdk):
    os.makedirs(sandbox["experiment"], exist_ok=True)
    return ModelClient(Ledger(os.path.join(sandbox["experiment"], "ledger.jsonl")), sandbox["experiment"], PRICES,
                       sdk=sdk, sleep=lambda s: None)


def _request(content=None, **extra):
    request = {"model": MODEL, "max_tokens": 1000, "system": [{"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}],
               "messages": [{"role": "user", "content": content or [
                   {"type": "text", "text": "Iteration 2. Looking north:"},
                   {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}]}],
               "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}}
    request.update(extra)
    return request


def test_builder_call_turns_the_asset_into_text_the_rewriter_parses(sandbox):
    runner = FakeRunner({"files": {"asset.py": ASSET, "assetkit-wishlist.md": "- `add_turret(radius)`: towers"}})
    call = _client(sandbox, _sdk(sandbox, runner)).call(_request(), role="rewriter", loop="D/rep-1/villa", iteration=2)
    argv, env = runner.calls[0]
    assert argv[-1] == "builder" and argv[0] == "bash" and argv[1].endswith("run-call.sh")
    assert env["MODEL"] == MODEL and env["EFFORT"] == "high" and "ANTHROPIC_API_KEY" not in env
    plan, source, method = rewriter.parse_response(call.text)
    assert source == ASSET and plan.startswith("built it") and method == "python_block"   # byte for byte
    in_dir = os.path.join(argv[4], "in")
    assert open(os.path.join(in_dir, "system.md")).read() == "SYS"
    assert os.listdir(os.path.join(in_dir, "renders")) == ["01-iteration-2-looking-north.png"]
    sent = json.loads(open(os.path.join(in_dir, "request.jsonl")).read())["message"]["content"]
    assert [b["type"] for b in sent] == ["text", "image"] and all("cache_control" not in b for b in sent)
    wish = os.path.join(sandbox["experiment"], "assetkit-wishlist", "D", "rep-1", "villa", "02-rewriter.md")
    assert "add_turret" in open(wish).read()
    reports = os.listdir(sandbox["reports"])
    assert len(reports) == 1 and reports[0].startswith("token-report-exp-1--d--rep-1--villa--i02--rewriter")
    assert call.usage["output_tokens"] == 300 and call.usage["cache_read_input_tokens"] == 3000


def test_critic_role_has_no_tools_and_passes_text_through(sandbox):
    runner = FakeRunner({"events": _events(text="1. Make the turret round.", tools=False)})
    call = _client(sandbox, _sdk(sandbox, runner)).call(_request(), role="critic", loop="D/rep-1/villa", iteration=2)
    assert runner.calls[0][0][-1] == "critic"
    assert call.text == "1. Make the turret round."


def test_concurrent_calls_lease_different_networks(sandbox):
    barrier = threading.Barrier(2)
    runner = FakeRunner({"files": {"asset.py": ASSET}}, hold=lambda: barrier.wait(timeout=5))
    sdks = [_sdk(sandbox, runner), _sdk(sandbox, runner)]   # one per loop, as in research.experiment
    threads = [threading.Thread(target=lambda s=s, n=n: _client(sandbox, s).call(_request(), role="rewriter",
                                                                                   loop="D/rep-1/b{}".format(n), iteration=1))
               for n, s in enumerate(sdks)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    indices = {argv[2] for argv, _ in runner.calls}
    assert len(indices) == 2


@pytest.mark.parametrize("script, why", [
    ({"events": _events(key_source="ANTHROPIC_API_KEY")}, "apiKeySource"),
    ({"events": _events(model="claude-opus-5-5")}, "the model is"),
    ({"files": {"asset.py": ASSET, "notes.txt": "x"}}, "unexpected file"),
    ({"files": {"asset.py": ASSET + "# sk-ant-oat01-xyz\n"}}, "credential"),
])
def test_collection_checks_refuse_the_output(sandbox, script, why):
    client = _client(sandbox, _sdk(sandbox, FakeRunner(script)))
    with pytest.raises(ClientError, match=why):
        client.call(_request(), role="rewriter", loop="D/rep-1/villa", iteration=1)


def test_usage_limit_waits_for_the_reset_then_retries(sandbox):
    sleeps = []
    runner = FakeRunner({"events": _events(is_error=True, subtype="error_during_execution", rate_limit="rejected")},
                        {"files": {"asset.py": ASSET}})
    call = _client(sandbox, _sdk(sandbox, runner, sleeps)).call(_request(), role="rewriter", loop="D/rep-1/v", iteration=1)
    assert len(runner.calls) == 2 and len(sleeps) == 1 and 60 <= sleeps[0] <= 400
    assert "```python" in call.text


def test_api_errors_are_classified_like_the_api():
    assert classify(SandboxError("overloaded", 529)) == "transient"
    assert classify(SandboxError("rate", 429, "rate_limit_error")) == "transient"
    assert classify(SandboxError("bad", 400, "invalid_request_error")) == "client"


def test_server_error_in_the_agent_is_transient(sandbox):
    runner = FakeRunner({"events": _events(is_error=True, subtype="error_during_execution", api_error_status=529)})
    sdk = _sdk(sandbox, runner)
    with pytest.raises(SandboxError) as info:
        with sdk.beta.messages.stream(**_request()) as stream:
            stream.get_final_message()
    assert classify(info.value) == "transient"


def test_unsupported_requests_are_refused(sandbox):
    client = _client(sandbox, _sdk(sandbox, FakeRunner({})))
    with pytest.raises(ClientError, match="disabled"):
        client.call(_request(thinking={"type": "disabled"}), role="critic", loop="x", iteration=1)
    with pytest.raises(ClientError, match="structured"):
        client.call(_request(output_config={"format": {"type": "json_schema", "schema": {}}}), role="critic", loop="x")


def test_the_anthropic_sdk_path_is_unchanged():
    pytest.importorskip("anthropic")
    sdk = default_sdk({"base_url": "http://127.0.0.1:1234", "api_key": "lm-studio", "timeout_s": 3600})
    assert type(sdk).__name__ == "Anthropic" and not hasattr(type(sdk), "bind")
    assert isinstance(default_sdk({"transport": "claude-code"}), ClaudeCodeSDK)


def test_a_fake_sdk_without_bind_still_works(tmp_path):
    client = ModelClient(Ledger(tmp_path / "l.jsonl"), str(tmp_path), PRICES, sdk=FakeSDK([message(text="hi", model=MODEL)]))
    assert client.call({"model": MODEL, "max_tokens": 10, "messages": []}, role="critic", loop="x").text == "hi"


def test_gemma_frozen_config_resumes_unchanged():
    with open(os.path.join(FIXTURES, "gemma-combined-frozen-config.json")) as handle:
        saved = json.load(handle)
    current = config_module.load(os.path.join(os.path.dirname(FIXTURES), "..", "configs",
                                              "local-gemma-small-town-combined-d-think-15it.json"))
    assert config_module.frozen_difference(saved, current) == []
    assert config_module.validate(saved)["provider"] == saved["provider"]


@pytest.mark.parametrize("provider, ok", [
    ({"transport": "claude-code", "timeout_s": 1800, "usage_limit_wait_s": 3600}, True),
    ({"transport": "claude-code", "base_url": "http://x"}, False),
    ({"transport": "other"}, False),
    ({"base_url": "http://x", "usage_limit_wait_s": 10}, False),
    ({"transport": "claude-code", "usage_ceiling": 0.9}, True),
    ({"transport": "claude-code", "usage_ceiling": 1.5}, False),
    ({"base_url": "http://x", "usage_ceiling": 0.9}, False),
])
def test_provider_validation(provider, ok):
    raw = {"id": "t", "variants": ["D"], "repetitions": 1, "briefs": "all", "iterations": 1, "budget_usd": 1,
           "provider": provider}
    if ok:
        assert config_module.validate(raw)["provider"] == provider
    else:
        with pytest.raises(config_module.ConfigError):
            config_module.validate(raw)


def test_agent_prompt_is_local_v3_plus_the_tools_section():
    prompts = os.path.join(os.path.dirname(FIXTURES), "..", "prompts")
    v3 = open(os.path.join(prompts, "rewriter-system.local-v3.md")).read()
    agent = open(os.path.join(prompts, "rewriter-system.local-v3-agent.md")).read()
    assert agent.startswith(v3.partition("<output>")[0] + "<tools>")
    assert open(os.path.join(prompts, "rewriter-turn.local-v3.md")).read() == \
        open(os.path.join(prompts, "rewriter-turn.local-v3-agent.md")).read()


def test_audit_measures_a_stream():
    data = agent_audit.analyse(_events())
    assert data["api_calls"] == 2 and data["tool_calls"] == 2
    assert data["output_tokens"] == 300 and data["thinking_tokens"] == 40
    assert data["new_context_tokens"] == 3406 and data["cache_read_tokens"] == 3000
    assert data["tool_s"] == pytest.approx(2.0)          # union of 1-2 s and 1-3 s
    assert data["tokens_by_activity"][agent_audit.PROMPT_ACTIVITY]["new_context"] == 3005
    assert set(data["time_by_activity"]) == {"Read assetkit source", "Write asset.py"}


def test_audit_report_fills_every_placeholder(tmp_path):
    stream = tmp_path / "_stream.jsonl"
    stream.write_text("\n".join(json.dumps(e) for e in _events()))
    path = agent_audit.write_report(str(stream), "exp--villa--i01--rewriter", "rewriter", "rw-1", "villa iteration 1",
                                    "high", reports_dir=str(tmp_path))
    text = open(path).read()
    assert path.endswith("token-report-exp--villa--i01--rewriter.md")
    assert "{{" not in text and "| API calls | 2 |" in text
    data = json.loads(text.rsplit("<!-- audit-data: ", 1)[1].rsplit(" -->", 1)[0])
    assert data["tool_calls"] == 2


def test_wishlist_merge(tmp_path):
    for loop, n, text in (("D/rep-1/villa", 1, "- `add_turret(r)`"), ("D/rep-1/villa", 2, "- `add_turret(r)` again"),
                          ("D/rep-1/library", 1, "Nothing new")):
        directory = tmp_path / "assetkit-wishlist" / loop
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "{:02d}-rewriter.md".format(n)).write_text(text)
    merged = open(assetkit_wishlist.merge(str(tmp_path))).read()
    assert "| `add_turret` | 2 |" in merged and "## D/rep-1/library" in merged and "Nothing new" in merged


def test_prompts_from_before_the_assetkit_additions_keep_their_rules():
    """A paused experiment resumes with the prompt it started with (assetkit additions, 20 Nov 2026)."""
    from research import rewriter
    old = rewriter.system_prompt("local-v3")
    assert "add_crow_gable" not in old and "add_gable_roof" in old
    assert old == rewriter.system_prompt("local-v3")
    new = rewriter.system_prompt("local-v4-agent")
    assert "add_crow_gable" in new and "surface_height" in new


def _windows(utilization, resets_in):
    return {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "unifiedWindows": {
        "five_hour": {"utilization": 0.1, "resetsAt": time.time() + 3600, "status": "allowed"},
        "seven_day": {"utilization": utilization, "resetsAt": time.time() + resets_in, "status": "allowed"}}}}


def test_usage_ceiling_pauses_before_the_next_call_until_the_window_resets(sandbox, monkeypatch, tmp_path):
    monkeypatch.delenv("BLLM_USAGE_CEILING", raising=False)
    monkeypatch.setenv("BLLM_USAGE_POLICY", str(tmp_path / "none.json"))
    ClaudeCodeSDK._windows.clear()
    sleeps = []
    runner = FakeRunner({"events": _events() + [_windows(0.93, 900)], "files": {"asset.py": ASSET}},
                        {"files": {"asset.py": ASSET}})
    sdk = ClaudeCodeSDK({"transport": "claude-code", "usage_ceiling": 0.9}, runner=runner, env_path=sandbox["env"],
                        reports_dir=sandbox["reports"],
                        sleep=lambda s: (sleeps.append(s), ClaudeCodeSDK._windows.clear()))
    client = _client(sandbox, sdk)
    client.call(_request(), role="rewriter", loop="D/rep-1/v", iteration=1)
    assert sleeps == [] and ClaudeCodeSDK._windows["seven_day"]["utilization"] == 0.93
    client.call(_request(), role="rewriter", loop="D/rep-1/v", iteration=2)
    assert len(sleeps) == 1 and 900 <= sleeps[0] <= 1000 and len(runner.calls) == 2


def test_usage_ceiling_off_and_environment_override(sandbox, monkeypatch, tmp_path):
    monkeypatch.setenv("BLLM_USAGE_POLICY", str(tmp_path / "none.json"))
    ClaudeCodeSDK._windows.clear()
    ClaudeCodeSDK._note_windows([_windows(0.95, 600)])
    sdk = _sdk(sandbox, FakeRunner({}))
    monkeypatch.delenv("BLLM_USAGE_CEILING", raising=False)
    assert sdk._usage_hold() is None                       # no ceiling configured
    monkeypatch.setenv("BLLM_USAGE_CEILING", "0.97")
    assert sdk._usage_hold() is None
    monkeypatch.setenv("BLLM_USAGE_CEILING", "0.9")
    assert sdk._usage_hold()[0] == pytest.approx(time.time() + 600, abs=5)
    ClaudeCodeSDK._windows.clear()


def test_pace_holds_a_window_to_its_elapsed_share(sandbox, monkeypatch, tmp_path):
    """Owner's rule (20 Nov 2026): the five-hour window at no more than 20 points an hour."""
    policy = tmp_path / "usage-policy.json"
    policy.write_text('{"ceiling": 0.9, "pace": {"five_hour": 1.0}}')
    monkeypatch.setenv("BLLM_USAGE_POLICY", str(policy))
    monkeypatch.delenv("BLLM_USAGE_CEILING", raising=False)
    sdk = _sdk(sandbox, FakeRunner({}))
    now = time.time()

    def five_hour(used, hours_left):
        ClaudeCodeSDK._windows.clear()
        ClaudeCodeSDK._windows["five_hour"] = {"utilization": used, "resetsAt": now + hours_left * 3600}
        return sdk._usage_hold()

    assert five_hour(0.35, 3) is None                       # 2 h gone: 40% allowed
    until, why = five_hour(0.45, 3)                          # 45% is due at 2.25 h: wait 15 min
    assert until == pytest.approx(now + 900, abs=5) and "pace" in why
    assert five_hour(0.19, 4) is None and five_hour(0.21, 4) is not None
    policy.write_text('{"ceiling": 0.9}')                   # edits apply to the next call
    assert five_hour(0.45, 3) is None
    ClaudeCodeSDK._windows.clear()


def test_network_leases_are_exclusive_across_processes(tmp_path):
    """Two experiments run side by side: an index another process holds is skipped."""
    import fcntl
    from research.claude_code import _IndexPool
    held = open(tmp_path / "net-4.lock", "a")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)      # as if another process were using net 4
    pool = _IndexPool(range(4, 7), lock_dir=str(tmp_path))
    with pool.lease() as first, pool.lease() as second:
        assert {first, second} == {5, 6}
    fcntl.flock(held, fcntl.LOCK_UN)
    held.close()
    with pool.lease() as again:
        assert again in (4, 5, 6)


def test_a_restarted_process_skips_call_directories_already_used(sandbox, monkeypatch):
    import itertools
    from research import claude_code
    # A second experiment with the same loop names, or the same one after a restart, starts its
    # counter at 1 again: it must not trip over the earlier process's call directories.
    dirs = []
    for _ in range(2):
        monkeypatch.setattr(claude_code.ClaudeCodeSDK, "_counter", itertools.count(1))
        runner = FakeRunner({"files": {"asset.py": ASSET}})
        _client(sandbox, _sdk(sandbox, runner)).call(_request(), role="rewriter", loop="D/rep-1/villa", iteration=1)
        dirs.append(runner.calls[0][0][4])
    assert dirs[0] != dirs[1] and dirs[1].endswith("-2")
