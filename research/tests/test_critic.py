"""The critic: its reply parser, its request, and the calibration sanity check. Fake SDK."""

import json
import os

import pytest

from research import critic as critic_module
from research.client import ModelClient
from research.critic import Critic, parse_notes
from research.judge import Judge, JudgeFailure
from research.ledger import Ledger
from research.tests.fakes import FakeSDK, _Stream, message
from research.tests.test_judge import SETTINGS, _brief, _result, _views

CONFIG = {"models": {"critic": {"model": "claude-sonnet-5-5", "thinking": "disabled"}}, "prompts": {},
          "prices": {"claude-sonnet-5-5": {"input": 3.0, "output": 15.0, "cache_read": 0.3, "cache_write": 3.75}}}


class NotesSDK(FakeSDK):
    """Answers every critic request with the same notes."""

    def __init__(self, notes):
        super().__init__([])
        self.notes = notes

    def stream(self, **request):
        self.requests.append(request)
        return _Stream(message(text=json.dumps({"notes": self.notes}), model=request["model"]))


def _critic(tmp_path, sdk, config=CONFIG):
    ledger = Ledger(tmp_path / "ledger.jsonl")
    client = ModelClient(ledger, str(tmp_path), config["prices"], sdk=sdk, sleep=lambda seconds: None)
    return Critic(config, ledger, str(tmp_path), client=client)


@pytest.mark.parametrize("text, notes", [
    ('{"notes": ["Add a roof.", "Make the door bigger."]}', ["Add a roof.", "Make the door bigger."]),
    ('<think>hmm {"notes": 1}</think>```json\n{"notes": []}\n```', []),
    ('Here: {"notes": ["  Add\\n a roof. ", ""]}', ["Add a roof."]),
])
def test_parse_notes(text, notes):
    assert parse_notes(text) == notes


def test_parse_notes_rejects_too_many_and_prose():
    with pytest.raises(ValueError, match="at most 5"):
        parse_notes(json.dumps({"notes": ["n"] * 6}))
    with pytest.raises(ValueError):
        parse_notes("The roof is missing.")


def test_critique_sees_the_brief_scale_and_images_only(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _views(run_dir)
    sdk = NotesSDK(["Add a roof."])
    critic = _critic(tmp_path, sdk)
    critique = critic.critique(run_dir, _result(), _brief(), "L", iteration=3)
    assert critique["notes"] == ["Add a roof."] and critique["model"] == "claude-sonnet-5-5"
    (request,) = sdk.requests
    content = request["messages"][0]["content"]
    text = content[0]["text"]
    assert "# House" in text and "- a roof" in text and "measured size" in text
    assert sum(block["type"] == "image" for block in content) == 5
    assert "asset.py" not in json.dumps(request) and "coverage" not in text
    (row,) = Ledger(tmp_path / "ledger.jsonl").rows()
    assert row["role"] == "critic" and row["iteration"] == 3


def test_critic_prompt_is_not_the_judges(tmp_path):
    critic = _critic(tmp_path, NotesSDK([]))
    judge = Judge(SETTINGS, Ledger(tmp_path / "j.jsonl"), str(tmp_path), client=object())
    assert critic.system != judge.system
    assert '"verdicts"' not in critic.system and "unsure" not in critic.system and "criteria" not in critic.system
    assert critic_module.OUTPUT_SCHEMA["required"] == ["notes"]  # notes only: no score or verdict


def test_critic_defaults_to_sonnet_and_needs_its_price(tmp_path):
    assert critic_module.DEFAULT_MODEL == "claude-sonnet-5-5"
    with pytest.raises(ValueError, match="prices"):
        _critic(tmp_path, NotesSDK([]), config=dict(CONFIG, models={}, prices={}))


def test_an_unusable_reply_twice_is_a_failure(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _views(run_dir)
    sdk = FakeSDK([message(text="no notes"), message(text="still none")])
    with pytest.raises(JudgeFailure):
        _critic(tmp_path, sdk).critique(run_dir, _result(), _brief(), "L")


def test_check_lists_every_failing_calibration_render(tmp_path):
    sdk = NotesSDK(["Make the roof a different colour from the walls."])
    path = critic_module.check(CONFIG, str(tmp_path), critic=_critic(tmp_path, sdk), log=lambda *a: None)
    report = open(path, encoding="utf-8").read()
    assert "| broken-house_wrong_colours |" in report and "size_wrong-house_x10" not in report
    calls = len(sdk.requests)
    assert calls > 5 and "\n{} render(s).".format(calls) in report  # one call per row
    critic_module.check(CONFIG, str(tmp_path), critic=_critic(tmp_path, sdk), log=lambda *a: None)
    assert len(sdk.requests) == calls, "saved notes are reused"
    assert os.path.exists(tmp_path / "notes.jsonl")
