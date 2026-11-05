"""The Claude rewriter: modes, the search policy, failures, the pre-check and the prompt. Fake SDK."""

import hashlib
import json
import shutil
import sys
import types
from pathlib import Path

import pytest
from PIL import Image

from harness import loop as harness_loop
from harness.loop import NO_CHANGE, Iteration, StopLoop

from research import REPO_ROOT, SEED_PATH, config as config_module, experiment, images, rewriter
from research.client import ClientError, ModelClient
from research.ledger import Ledger, failed_iterations
from research.tests.fakes import APIStatusError, FakeSDK, message

BRIEF = str(Path(REPO_ROOT) / "research" / "briefs" / "water_well.md")
SEED = Path(SEED_PATH).read_text()
GOOD = '''"""A well."""

from assetkit import add_box

PALETTE = {"Stone": (0.5, 0.5, 0.5, 1.0)}


def build(palette):
    add_box("Wall", (0.0, 0.0, 0.5), (2.0, 2.0, 1.0), palette["Stone"])
'''
GUARD_BREAKER = "import os\n" + GOOD
PRICES = {"claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write": 5.0}}
NO_BLENDER = shutil.which("false")


def _config(tmp_path, variant="B", **changes):
    raw = {"id": "unit", "variants": [variant], "repetitions": 1, "briefs": ["water_well"],
           "iterations": 8, "budget_usd": 10.0, "prices": PRICES,
           "models": {"rewriter": {"model": "claude-opus-5-5", "effort": "high"}}}
    raw.update(changes)
    config = config_module.validate(raw)
    return dict(config, loop={
        "variant": variant, "rep": 1, "slot": "rep-1", "key": "{}/rep-1/water_well".format(variant),
        "brief_id": "water_well", "brief_path": BRIEF, "seed_path": SEED_PATH,
        "ledger_path": str(tmp_path / "ledger.jsonl"), "experiment_dir": str(tmp_path),
    })


def _rewriter(tmp_path, script, variant="B", **changes):
    config = _config(tmp_path, variant, **changes)
    sdk = FakeSDK(script)
    client = ModelClient(Ledger(config["loop"]["ledger_path"]), str(tmp_path), PRICES, sdk=sdk,
                         sleep=lambda seconds: None)
    return rewriter.make(config, client=client), sdk


def _run(tmp_path, index, source, status="ok", coverage=0.4, traceback=None):
    """A fake finished run directory holding ``source``, a result and, if it rendered, four views."""
    run_dir = tmp_path / "runs" / "run-{}".format(index)
    run_dir.mkdir(parents=True)
    (run_dir / "asset.py").write_text(source)
    metrics = None if status != "ok" else {
        "alpha_coverage": coverage, "clipped": False, "object_count": 1, "polygon_count": 6,
        "bbox": [2.0, 2.0, 1.0], "bounds": [[-1.0, -1.0, 0.0], [1.0, 1.0, 1.0]]}
    if status == "ok":
        for direction in images.DIRECTIONS:
            (run_dir / "looking-{}".format(direction)).mkdir()
            Image.new("RGBA", (8, 8), (200, 40 * index, 0, 255)).save(run_dir / "looking-{}".format(direction) / "dimetric.png")
    return Iteration(index, str(run_dir), {"status": status, "metrics": metrics, "traceback": traceback,
                                           "config": {"ortho_scale": 3.3}})


def _turn(request):
    """The turn's text: the whole content for A-prime and B, the first block for C and D."""
    content = request["messages"][0]["content"]
    return content if isinstance(content, str) else content[0]["text"]


def _images(request):
    content = request["messages"][0]["content"]
    return [] if isinstance(content, str) else [block for block in content if block["type"] == "image"]


# ---------------------------------------------------------------------------
# The request.
# ---------------------------------------------------------------------------

def test_request_shape(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)])
    assert rewrite(SEED, None) == GOOD
    (request,) = sdk.requests
    assert request["model"] == "claude-opus-5-5"
    assert request["max_tokens"] == 64000
    assert request["output_config"]["effort"] == "high"
    assert request["output_config"]["format"]["schema"]["required"] == ["plan", "source"]
    assert request["betas"] == ["server-side-fallback-2026-07-01"] and request["fallbacks"] == "default"
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert not {"temperature", "top_p", "top_k"} & set(request)


def test_local_prompt_asks_for_a_python_block_not_json(tmp_path):
    reply = "PLAN: Built a stone well.\n\n```python\n" + GOOD + "```\n"
    rewrite, sdk = _rewriter(tmp_path, [message(text=reply)], prompts={"rewriter": "local-v2"},
                             models={"rewriter": {"model": "claude-opus-5-5", "thinking": "disabled"}})
    assert rewrite(SEED, None) == GOOD
    (request,) = sdk.requests
    assert "output_config" not in request, "no JSON schema, and no effort with thinking off"
    system = request["system"][0]["text"]
    assert "PLAN:" in system and "JSON matching the schema" not in system
    assert "Rules for asset files" in system and "${" not in system
    assert rewrite.plans[1] == "Built a stone well."
    events = [row for row in Ledger(str(tmp_path / "ledger.jsonl")).rows() if row.get("event") == "lenient_parse"]
    assert [row["detail"] for row in events] == [{"method": "python_block"}]


def test_system_prompt_is_identical_across_calls_and_modes(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD), message(source=GOOD)])
    rewrite(SEED, None)
    rewrite(GOOD, _run(tmp_path, 1, GOOD))
    other, other_sdk = _rewriter(tmp_path / "a", [message(source=GOOD)], variant="A-prime")
    other(SEED, None)
    systems = [request["system"][0]["text"] for request in sdk.requests + other_sdk.requests]
    assert len({hashlib.sha256(text.encode()).hexdigest() for text in systems}) == 1
    system = systems[0]
    assert "Rules for asset files" in system and "mesh_from_polygons" in system
    assert "PICKETS_PER_SIDE" in system and "ToonCube" in system, "both worked examples are included"
    assert "Example: a hay cart" in system and "is rejected, however good it looks" in system
    assert "${" not in system


def test_brief_goes_in_the_turn_without_its_tier(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)])
    rewrite(SEED, None)
    turn = _turn(sdk.requests[0])
    assert "# Water well" in turn and "- a bucket" in turn
    assert "Tier" not in turn
    assert SEED.rstrip() in turn, "the first attempt edits the seed"


# ---------------------------------------------------------------------------
# Modes and the search policy.
# ---------------------------------------------------------------------------

def test_a_prime_never_sees_an_earlier_attempt(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)] * 3, variant="A-prime")
    rewrite(SEED, None)
    rewrite(GOOD, _run(tmp_path, 1, GOOD + "# first attempt\n", traceback=None))
    rewrite(GOOD, _run(tmp_path, 2, GOOD + "# second attempt\n", status="build_error", traceback="Boom"))
    for request in sdk.requests:
        turn = _turn(request)
        assert SEED.rstrip() in turn
        assert "# first attempt" not in turn and "# second attempt" not in turn
        assert "Boom" not in turn and "<result" not in turn and "<attempt_log>" not in turn


def test_b_shows_the_last_result_and_the_attempt_log(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD, plan="Built a stone wall."), message(source=GOOD)])
    rewrite(SEED, None)
    rewrite(GOOD, _run(tmp_path, 1, GOOD, status="build_error", traceback="Traceback\nAttributeError: no roof"))
    turn = _turn(sdk.requests[1])
    assert '<result iteration="1">' in turn and "AttributeError: no roof" in turn
    assert "1: build_error — AttributeError: no roof | plan: Built a stone wall." in turn
    assert "The file as it was rendered in iteration 1." in turn


def test_b_framing_hint_and_plot_check(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)] * 2)
    rewrite(SEED, None)
    rewrite(GOOD, _run(tmp_path, 1, GOOD, coverage=0.01))
    turn = _turn(sdk.requests[1])
    assert "too small in the frame" in turn
    assert "about ortho_scale 3.3 and focus_height 0.5" in turn, "the framing rule for a 2 × 2 × 1 m asset"


def test_revert_on_regression_edits_the_last_accepted_source(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)] * 3)
    accepted = GOOD + "# accepted version\n"
    broken = GOOD + "# broken version\n"
    rewrite(SEED, None)
    rewrite(accepted, _run(tmp_path, 1, accepted))
    rewrite(broken, _run(tmp_path, 2, broken, status="build_error", traceback="KeyError: 'Roof'"))
    turn = _turn(sdk.requests[2])
    assert "# accepted version" in turn and "# broken version" not in turn
    assert "The last good version, from iteration 1." in turn
    assert '<rejected_attempt iteration="2">' in turn and "KeyError: 'Roof'" in turn


def test_always_latest_edits_the_broken_file(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)] * 3, search_policy="always_latest")
    accepted = GOOD + "# accepted version\n"
    broken = GOOD + "# broken version\n"
    rewrite(SEED, None)
    rewrite(accepted, _run(tmp_path, 1, accepted))
    rewrite(broken, _run(tmp_path, 2, broken, status="build_error", traceback="KeyError: 'Roof'"))
    turn = _turn(sdk.requests[2])
    assert "# broken version" in turn and "<rejected_attempt" not in turn


NOTES = ["The roof is missing: add a pitched red roof.", "The bucket is too thin to see: make it chunkier."]
CRITIC_PRICES = dict(PRICES, **{"claude-sonnet-5-5": PRICES["claude-opus-5-5"]})


def _critic_reply(notes=NOTES):
    return message(text=json.dumps({"notes": notes}), model="claude-sonnet-5-5")


def _modes(tmp_path, previous_status="ok"):
    """``{mode: second request}`` for every mode, each after the same first run."""
    seen = {}
    for mode in ("A-prime", "B", "C", "D"):
        root = tmp_path / mode
        script = [message(source=GOOD)] + ([_critic_reply()] if mode == "D" and previous_status == "ok" else []) + [
            message(source=GOOD)]
        rewrite, sdk = _rewriter(root, script, variant=mode, prices=CRITIC_PRICES)
        rewrite(SEED, None)
        rewrite(GOOD, _run(root, 1, GOOD, status=previous_status, traceback=None if previous_status == "ok" else "Boom"))
        seen[mode] = sdk.requests
    return seen


def test_c_sees_the_render_and_d_also_gets_the_critics_notes(tmp_path):
    seen = _modes(tmp_path)
    second = {mode: requests[-1] for mode, requests in seen.items()}
    assert not _images(second["B"]) and isinstance(second["B"]["messages"][0]["content"], str)
    assert len(_images(second["C"])) == 5 and len(_images(second["D"])) == 5  # four views and the small copy
    assert '<render iteration="1">' in _turn(second["C"]) and "measured size is 2 m" in _turn(second["C"])
    assert "<render" not in _turn(second["B"])
    assert "<critic_notes" not in _turn(second["C"]) and "<critic_notes" not in _turn(second["B"])
    assert "1. The roof is missing: add a pitched red roof." in _turn(second["D"])
    first = {mode: requests[0] for mode, requests in seen.items()}
    assert not any(_images(request) or "<render" in _turn(request) for request in first.values())
    systems = {request["system"][0]["text"] for requests in seen.values() for request in requests
               if request["model"] == "claude-opus-5-5"}
    assert len(systems) == 1, "the rewriter's system prompt is byte-identical across all modes"


def test_d_calls_the_critic_on_the_previous_render_and_records_it(tmp_path):
    seen = _modes(tmp_path)
    critic_request = seen["D"][1]
    assert critic_request["model"] == "claude-sonnet-5-5" and len(_images(critic_request)) == 5
    assert "At most 5 notes" in critic_request["system"][0]["text"]
    rows = Ledger(tmp_path / "D" / "ledger.jsonl").rows()
    (critic_row,) = [row for row in rows if row["role"] == "critic"]
    assert critic_row["iteration"] == 2 and critic_row["outcome"] == "ok"
    assert (tmp_path / "D" / critic_row["transcript"]).exists()
    (event,) = [row for row in rows if row["event"] == "critic_notes"]
    assert event["detail"]["notes"] == NOTES


def test_c_and_d_say_when_the_previous_run_did_not_render(tmp_path):
    seen = _modes(tmp_path, previous_status="build_error")
    for mode in ("C", "D"):
        turn = _turn(seen[mode][-1])
        assert not _images(seen[mode][-1])
        assert "Iteration 1 didn't render (build_error), so there is no image this time." in turn
    assert len(seen["D"]) == 2, "no critic call without a render"
    assert "The reviewer had nothing to look at" in _turn(seen["D"][-1])


def test_d_shows_and_critiques_the_run_it_reverts_to(tmp_path):
    script = [message(source=GOOD), _critic_reply(), message(source=GOOD), _critic_reply(), message(source=GOOD)]
    rewrite, sdk = _rewriter(tmp_path, script, variant="D", prices=CRITIC_PRICES)
    accepted, rejected = GOOD + "# accepted version\n", GOOD + "# rejected version\n"
    rewrite(SEED, None)
    rewrite(accepted, _run(tmp_path, 1, accepted))
    rewrite(rejected, _run(tmp_path, 2, rejected, coverage=0.01))
    turn = _turn(sdk.requests[-1])
    assert "# accepted version" in turn and "# rejected version" not in turn
    assert '<render iteration="1">' in turn and '<critic_notes iteration="1">' in turn
    assert "reviewer looked at iteration 1's render" in turn


def test_a_failed_critic_leaves_the_rewriter_running(tmp_path):
    garbled = message(text="no notes here", model="claude-sonnet-5-5")
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD), garbled, garbled, message(source=GOOD)],
                             variant="D", prices=CRITIC_PRICES)
    rewrite(SEED, None)
    assert rewrite(GOOD, _run(tmp_path, 1, GOOD)) == GOOD
    assert "The reviewer's notes are unavailable this time." in _turn(sdk.requests[-1])
    assert [row["event"] for row in Ledger(tmp_path / "ledger.jsonl").rows() if row["event"] == "critic_failed"]


def test_critic_output_never_reaches_selection_or_scoring():
    import ast
    import os
    for name in ("select.py", "judge.py", "score.py", os.path.join("calibration", "report.py")):
        tree = ast.parse(open(os.path.join(REPO_ROOT, "research", name), encoding="utf-8").read())
        imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        imported |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        assert "research.critic" not in imported, name
        docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                      if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(node)}
        strings = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                   and isinstance(node.value, str) and id(node) not in docstrings]
        assert not [text for text in strings if "critic" in text], name  # no critic event, role or transcript read


@pytest.mark.parametrize("version, replacement", [("v1", "v2"), ("local-v1", "local-v2")])
def test_retired_prompts_are_refused(tmp_path, version, replacement):
    with pytest.raises(ValueError, match="retired.*{!r}".format(replacement)):
        _rewriter(tmp_path, [], prompts={"rewriter": version})


@pytest.mark.parametrize("version", ["v3", "local-v3"])
def test_v3_puts_the_front_on_the_south_face_and_states_the_height_limit(version):
    from research.rewriter import system_prompt
    text = system_prompt(version)
    assert "The front faces south, towards −Y" in text and "y = -WALL_HALF" in text
    height = " If the brief gives a height limit, no part may be higher: a taller\n  asset is rejected the same way."
    assert height in text
    v2 = text.replace(text[text.index("- **The front faces south"):text.index("- Centre the asset")], "").replace(height, "")
    assert v2 == system_prompt(version.replace("3", "2")), "v3 is v2 plus the front and height rules, nothing else"


def test_a_plot_overflow_is_said_plainly(tmp_path):
    from research import briefs, feedback
    brief = briefs.parse(str(Path(REPO_ROOT) / "research" / "briefs" / "small-town-briefs" / "art_deco_house.md"))
    result = {"status": "ok", "metrics": {"alpha_coverage": 0.4, "clipped": False, "bbox": [16.4, 16, 7.2],
                                          "bounds": [[-8.4, -8.0, 0.0], [8.0, 8.0, 7.2]]}}
    text = feedback.describe_result(result, brief)
    assert "outside its 16 m × 16 m plot (0.4 m past the west edge), so it would be rejected" in text
    inside = dict(result, metrics=dict(result["metrics"], bounds=[[-8.0, -8.0, 0.0], [8.0, 8.0, 7.2]]))
    assert "would be rejected" not in feedback.describe_result(inside, brief)


def test_unimplemented_variants_are_refused(tmp_path):
    config = _config(tmp_path)
    config["loop"]["variant"] = "E"
    with pytest.raises(ValueError, match="not implemented yet"):
        rewriter.make(config, client=object())


def test_missing_price_is_refused(tmp_path):
    with pytest.raises(ValueError, match="prices"):
        _rewriter(tmp_path, [], prices={})


# ---------------------------------------------------------------------------
# Failures.
# ---------------------------------------------------------------------------

def test_refusal_returns_no_change_and_two_in_a_row_stop_the_loop(tmp_path):
    rewrite, _ = _rewriter(tmp_path, [message(stop_reason="refusal", text=""), message(source=GOOD),
                                      message(stop_reason="max_tokens", text="{"),
                                      message(stop_reason="refusal", text="")])
    assert rewrite(SEED, None) is NO_CHANGE
    assert rewrite(SEED, _run(tmp_path, 1, SEED)) == GOOD, "a success resets the count"
    assert rewrite(GOOD, _run(tmp_path, 2, GOOD)) is NO_CHANGE
    with pytest.raises(StopLoop) as excinfo:
        rewrite(GOOD, _run(tmp_path, 3, GOOD))
    assert excinfo.value.reason == "rewriter_failures"
    assert failed_iterations(Ledger(tmp_path / "ledger.jsonl").rows(), "B/rep-1/water_well") == {1, 3, 4}


def test_unparseable_output_is_a_failure(tmp_path):
    rewrite, _ = _rewriter(tmp_path, [message(text="not json")])
    assert rewrite(SEED, None) is NO_CHANGE
    events = [row["event"] for row in Ledger(tmp_path / "ledger.jsonl").rows()]
    assert "unparseable_output" in events


def test_a_client_error_propagates(tmp_path):
    rewrite, _ = _rewriter(tmp_path, [APIStatusError(401)])
    with pytest.raises(ClientError):
        rewrite(SEED, None)


def test_budget_is_checked_before_each_call(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)], budget_usd=1.0)
    Ledger(tmp_path / "ledger.jsonl").record(role="rewriter", loop="other", cost_usd=1.0, outcome="ok")
    with pytest.raises(StopLoop) as excinfo:
        rewrite(SEED, None)
    assert excinfo.value.reason == "budget_cap"
    assert sdk.requests == [], "no call is made once the budget is spent"


# ---------------------------------------------------------------------------
# The pre-check.
# ---------------------------------------------------------------------------

def _precheck_events(tmp_path):
    return [row["detail"] for row in Ledger(tmp_path / "ledger.jsonl").rows() if row["event"] == "precheck"]


def test_precheck_failure_is_repaired_once_and_recorded(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GUARD_BREAKER), message(source=GOOD)])
    assert rewrite(SEED, None) == GOOD
    repair_turn = _turn(sdk.requests[1])
    assert "Line 1: `import os` is not permitted" in repair_turn
    roles = [row["role"] for row in Ledger(tmp_path / "ledger.jsonl").rows() if row["role"] != "event"]
    assert roles == ["rewriter", "repair"]
    (event,) = _precheck_events(tmp_path)
    assert event["passed_first"] is False and event["repaired"] is True


def test_a_failed_repair_still_returns_source_for_the_container(tmp_path):
    rewrite, _ = _rewriter(tmp_path, [message(source=GUARD_BREAKER), message(source=GUARD_BREAKER)])
    assert rewrite(SEED, None) == GUARD_BREAKER
    (event,) = _precheck_events(tmp_path)
    assert event["passed_first"] is False and event["repaired"] is False


def test_passing_source_needs_no_repair(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)])
    rewrite(SEED, None)
    assert len(sdk.requests) == 1
    assert _precheck_events(tmp_path) == [{"passed_first": True, "repaired": False, "first_problem": None}]


def test_generated_code_never_runs_on_the_host(tmp_path, monkeypatch):
    marker = tmp_path / "ran"
    fake_assetkit = types.ModuleType("assetkit")
    fake_assetkit.group = lambda: marker.write_text("x")
    monkeypatch.setitem(sys.modules, "assetkit", fake_assetkit)
    side_effect = "from assetkit import group\ngroup()\n" + GOOD.split('"""A well."""', 1)[1]
    rewrite, _ = _rewriter(tmp_path, [message(source=side_effect)])
    assert rewrite(SEED, None) == side_effect
    assert not marker.exists()


# ---------------------------------------------------------------------------
# In the experiment runner.
# ---------------------------------------------------------------------------

def test_a_529_uses_no_iteration(tmp_path):
    raw = {"id": "unit", "variants": ["B"], "repetitions": 1, "briefs": ["water_well"], "iterations": 2,
           "budget_usd": 10.0, "prices": PRICES}
    sdk = FakeSDK([APIStatusError(529), message(source=GOOD), message(source=GOOD)])

    def factory(loop_config):
        client = ModelClient(Ledger(loop_config["loop"]["ledger_path"]), loop_config["loop"]["experiment_dir"],
                             PRICES, sdk=sdk, sleep=lambda seconds: None)
        return rewriter.make(loop_config, client=client)

    outcomes = experiment.run_experiment(config_module.validate(raw), factory, experiments_root=str(tmp_path / "e"),
                                         runs_root=str(tmp_path / "r"), blender=NO_BLENDER, log=lambda line: None)
    assert outcomes == {"B/rep-1/water_well": "budget"}
    rows = Ledger(tmp_path / "e" / "unit" / "ledger.jsonl").rows()
    calls = [row for row in rows if row["role"] == "rewriter"]
    assert [(row["iteration"], row["retries"]) for row in calls] == [(1, 1), (2, 0)]
    assert len([row for row in rows if row["event"] == "iteration"]) == 2


def test_the_api_key_never_reaches_the_container(blender_path, monkeypatch):
    if Path(blender_path).name != "blender-docker":
        pytest.skip("only meaningful when Blender runs in the container")
    import subprocess

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-secret-value")
    completed = subprocess.run(
        [blender_path, "--background", "--factory-startup", "--python-expr",
         "import os; print('KEY-PRESENT', 'ANTHROPIC_API_KEY' in os.environ)"],
        capture_output=True, text=True, timeout=300)
    assert "KEY-PRESENT False" in completed.stdout, completed.stdout[-2000:]


# ---------------------------------------------------------------------------
# Parsing replies from models without structured output (local servers).
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, method", [
    (json.dumps({"plan": "p", "source": "x = 1"}), "json"),
    ("Here you go:\n```json\n" + json.dumps({"plan": "p", "source": "x = 1"}) + "\n```\n", "fenced_json"),
    ("<think>hmm</think>" + json.dumps({"plan": "p", "source": "x = 1"}), "json"),
    ("I made a box.\n\n```python\nx = 1\n```\n", "python_block"),
    # Seen from Qwen: tags instead of a fence, and a fence nested inside the JSON string.
    ("<plan>p</plan>\n<output>\n" + json.dumps({"plan": "p", "source": "x = 1"}) + "\n</output>", "embedded_json"),
    ("```json\n" + json.dumps({"plan": "p", "source": "```python\nx = 1\n```"}) + "\n```",
     "embedded_json+unfenced"),
    (json.dumps({"plan": "p", "source": "```python\nx = 1\n```"}), "json+unfenced"),
])
def test_parse_response(text, method):
    plan, source, used = rewriter.parse_response(text)
    assert source.strip() == "x = 1" and used == method


def test_parse_response_rejects_prose():
    with pytest.raises(ValueError):
        rewriter.parse_response("I can't help with that.")


def test_a_lenient_parse_is_recorded(tmp_path):
    reply = "```json\n" + json.dumps({"plan": "p", "source": GOOD}) + "\n```"
    rewrite, _ = _rewriter(tmp_path, [message(text=reply)])
    assert rewrite(SEED, None) == GOOD
    events = [row["detail"] for row in Ledger(tmp_path / "ledger.jsonl").rows() if row["event"] == "lenient_parse"]
    assert events == [{"method": "fenced_json"}]


def test_max_tokens_comes_from_the_config(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)], max_tokens=6000)
    rewrite(SEED, None)
    assert sdk.requests[0]["max_tokens"] == 6000


def test_thinking_can_be_disabled_for_local_models(tmp_path):
    models = {"rewriter": {"model": "claude-opus-5-5", "thinking": "disabled"}}
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD)], models=models)
    rewrite(SEED, None)
    assert sdk.requests[0]["thinking"] == {"type": "disabled"}
    assert "effort" not in sdk.requests[0]["output_config"], "LM Studio maps any effort to reasoning on"
    assert "format" in sdk.requests[0]["output_config"]
    with pytest.raises(ValueError, match="thinking"):
        _rewriter(tmp_path / "x", [], models={"rewriter": {"model": "claude-opus-5-5", "thinking": "on"}})


def test_feedback_reports_overall_size_against_the_brief(tmp_path):
    rewrite, sdk = _rewriter(tmp_path, [message(source=GOOD), message(source=GOOD)])
    rewrite(SEED, None)
    rewrite(GOOD, _run(tmp_path, 1, GOOD))
    turn = _turn(sdk.requests[1])
    # The fake run measures 2 × 2 × 1 m; the water well brief says about 2 m across, 3 m tall.
    assert "- overall size against the brief: fail (widest 2 m against about 2 m (1×); " \
           "height 1 m against about 3 m (0.33×)" in turn


# ---------------------------------------------------------------------------
# An asset outside its plot is a rejected run (owner, 30 Oct 2026).
# ---------------------------------------------------------------------------

TILED_BRIEF = str(Path(REPO_ROOT) / "research" / "briefs" / "small-town-briefs" / "art_deco_house.md")


def _outside_plot(iteration):
    """``iteration`` with its asset reaching 0.5 m past the east edge of a 16 m plot, framing still fine."""
    metrics = dict(iteration.result["metrics"], bounds=[[-8.0, -8.0, 0.0], [8.5, 8.0, 7.0]], bbox=[16.5, 16.0, 7.0])
    return Iteration(iteration.index, iteration.run_dir, dict(iteration.result, metrics=metrics))


def test_accepted_needs_the_plot_as_well_as_framing(tmp_path):
    from research import briefs, checks
    tiled = briefs.parse(TILED_BRIEF)
    inside = _run(tmp_path, 1, GOOD)
    assert checks.accepted(inside.result, tiled)
    assert not checks.accepted(_outside_plot(inside).result, tiled)
    assert not checks.accepted(_run(tmp_path, 2, GOOD, coverage=0.01).result, tiled)
    no_plot = briefs.parse(BRIEF)
    assert checks.accepted(_outside_plot(inside).result, no_plot), "without a plot, framing alone decides"


def test_selector_candidates_leave_out_runs_outside_the_plot(tmp_path):
    from research import briefs
    from research.select import candidates
    tiled = briefs.parse(TILED_BRIEF)
    inside, outside = _run(tmp_path, 1, GOOD + "# one\n"), _outside_plot(_run(tmp_path, 2, GOOD + "# two\n"))
    assert candidates([inside, outside], SEED.encode(), tiled) == [inside]


def test_a_run_outside_its_plot_is_reverted_and_logged_as_rejected(tmp_path):
    config = _config(tmp_path)
    config["loop"]["brief_path"] = TILED_BRIEF
    sdk = FakeSDK([message(source=GOOD)] * 3)
    client = ModelClient(Ledger(config["loop"]["ledger_path"]), str(tmp_path), PRICES, sdk=sdk, sleep=lambda s: None)
    rewrite = rewriter.make(config, client=client)
    inside, outside = GOOD + "# inside version\n", GOOD + "# outside version\n"
    rewrite(SEED, None)
    rewrite(inside, _run(tmp_path, 1, inside))
    rewrite(outside, _outside_plot(_run(tmp_path, 2, outside)))
    turn = _turn(sdk.requests[2])
    assert "# inside version" in turn and "# outside version" not in turn, "reverted to the run inside its plot"
    assert "2: ok — rendered, not accepted: outside the plot" in turn
    assert "0.5 m past the east edge" in turn


def test_framing_hint_with_an_automatic_frame_is_about_the_shape():
    from research import feedback
    result = {"status": "ok", "render": {"auto_frame": True},
              "metrics": {"alpha_coverage": 0.02, "clipped": False, "bounds": [[-30, -3, 0], [30, 3, 90]]}}
    hint = feedback.framing_hint(result)
    assert "mostly empty space" in hint and "ortho_scale" not in hint
    fine = dict(result, metrics=dict(result["metrics"], alpha_coverage=0.3))
    assert feedback.framing_hint(fine).startswith("Framing is automatic and fine")
    assert "ortho_scale" in feedback.framing_hint(dict(result, render={})), "without it, the advice is unchanged"

