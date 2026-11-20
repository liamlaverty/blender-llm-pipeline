"""The judge, its images and the calibration report, against a fake SDK. No network, no Blender."""

import base64
import io
import json
import os
import shutil

import pytest
from PIL import Image

from research import briefs, images, rubric
from research.calibration import report
from research.judge import Judge, JudgeFailure, MEASURED, measured_verdicts, parse_judgement, parse_verdicts
from research.ledger import Ledger
from research.tests.fakes import FakeSDK, _Stream, message
from research.client import ModelClient

MODEL = "local/judge"
SETTINGS = {
    "id": "test",
    "provider": {"base_url": "http://127.0.0.1:1234"},
    "models": {"judge": {"model": MODEL, "thinking": "disabled", "max_tokens": 1000}},
    "prompts": {"judge": "v1"},
    "prices": {MODEL: {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}},
}


def _brief(must_not=("smoke", "any part outside the 16 m × 16 m plot")):
    return briefs.Brief("house", "/x/house.md", "House", "easy", "A house.", "about 9 m wide, 8 m tall",
                        ("a roof", "a door"), tuple(must_not))


def _result(coverage=0.3, clipped=False, bbox=(6.0, 6.0, 4.0), bounds=((-3, -3, 0), (3, 3, 4))):
    return {"status": "ok", "config": {"ortho_scale": 12.0, "focus_height": 2.0},
            "metrics": {"alpha_coverage": coverage, "clipped": clipped, "bbox": list(bbox) if bbox else None,
                        "bounds": [list(b) for b in bounds] if bounds else None}}


def _views(directory, layout="flat"):
    for direction in images.DIRECTIONS:
        image = Image.new("RGBA", (8, 6), (0, 0, 0, 0))
        image.putpixel((1, 1), (255, 0, 0, 255))
        if layout == "flat":
            image.save(directory / "looking-{}.png".format(direction))
        else:
            (directory / "looking-{}".format(direction)).mkdir()
            image.save(directory / "looking-{}".format(direction) / "dimetric.png")
    return directory


def _reply(verdicts):
    return message(text=json.dumps({"verdicts": [{"id": i, "evidence": "seen", "verdict": v}
                                                 for i, v in enumerate(verdicts, 1)]}), model=MODEL)


def _judge(tmp_path, script):
    sdk = FakeSDK(script)
    ledger = Ledger(tmp_path / "ledger.jsonl")
    client = ModelClient(ledger, str(tmp_path), SETTINGS["prices"], sdk=sdk, sleep=lambda s: None)
    return Judge(SETTINGS, ledger, str(tmp_path), client=client), sdk


# -- images ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", ["flat", "nested"])
def test_view_paths_finds_both_layouts(tmp_path, layout):
    paths = images.view_paths(_views(tmp_path, layout))
    assert sorted(paths) == sorted(images.DIRECTIONS)


def test_views_are_composited_onto_mid_grey(tmp_path):
    _views(tmp_path)
    png = images.on_grey(tmp_path / "looking-north.png")
    with Image.open(io.BytesIO(png)) as image:
        assert image.mode == "RGB"
        assert image.getpixel((0, 0)) == images.GREY
        assert image.getpixel((1, 1)) == (255, 0, 0)


def test_view_blocks_label_each_view_then_the_small_copy(tmp_path):
    blocks = images.view_blocks(_views(tmp_path))
    labels = [b["text"] for b in blocks if b["type"] == "text"]
    assert labels[:4] == ["Looking north:", "Looking east:", "Looking south:", "Looking west:"]
    assert "quarter of the size" in labels[4]
    assert [b["type"] for b in blocks] == ["text", "image"] * 5


def test_redact_replaces_image_data_with_its_hash():
    raw = b"png bytes"
    request = {"messages": [{"content": [{"type": "text", "text": "hi"}, images.image_block(raw)]}]}
    redacted = images.redact(request)
    source = redacted["messages"][0]["content"][1]["source"]
    assert "data" not in source and source["bytes"] == len(raw) and len(source["sha256"]) == 64
    assert request["messages"][0]["content"][1]["source"]["data"] == base64.b64encode(raw).decode()


# -- parsing --------------------------------------------------------------------------------------

def test_parse_verdicts_accepts_fenced_json_and_string_ids():
    text = 'Here:\n```json\n{"verdicts": [{"id": "1", "evidence": "a", "verdict": "Pass"}, ' \
           '{"id": 2, "evidence": "b", "verdict": "unsure"}]}\n```'
    assert parse_verdicts(text, 2) == {1: ("pass", "a"), 2: ("unsure", "b")}


@pytest.mark.parametrize("verdicts, problem", [
    ([{"id": 1, "verdict": "pass"}], "not answered"),
    ([{"id": 1, "verdict": "pass"}, {"id": 1, "verdict": "fail"}], "twice"),
    ([{"id": 1, "verdict": "pass"}, {"id": 3, "verdict": "fail"}], "isn't a criterion number"),
    ([{"id": 1, "verdict": "pass"}, {"id": 2, "verdict": "maybe"}], "isn't one of"),
])
def test_parse_verdicts_rejects_missing_extra_and_invalid(verdicts, problem):
    with pytest.raises(ValueError, match=problem):
        parse_verdicts(json.dumps({"verdicts": verdicts}), 2)


# -- measured verdicts ----------------------------------------------------------------------------

def test_empty_render_is_decided_without_the_judge():
    criteria = rubric.criteria(_brief())
    verdicts, to_ask = measured_verdicts(criteria, _result(coverage=0.0, bbox=None, bounds=None), _brief())
    assert to_ask == []
    by_kind = {(v["kind"], v["verdict"]) for v in verdicts}
    assert by_kind == {(rubric.MUST_INCLUDE, "fail"), (rubric.MUST_NOT_INCLUDE, "pass"), (rubric.FIXED_KIND, "fail")}
    assert all(v["source"] == MEASURED for v in verdicts)


def test_framing_fails_by_measurement_and_plot_items_are_measured():
    brief = _brief()
    verdicts, to_ask = measured_verdicts(rubric.criteria(brief), _result(coverage=0.02), brief)
    measured = {v["criterion"]: v["verdict"] for v in verdicts}
    assert measured == {"framing": "fail", "must_not_include: any part outside the 16 m × 16 m plot": "pass"}
    assert "framing" not in [c.key for c in to_ask]
    outside = _result(bounds=((-9, -3, 0), (3, 3, 4)))
    verdicts, _ = measured_verdicts(rubric.criteria(brief), outside, brief)
    assert {v["criterion"]: v["verdict"] for v in verdicts}["must_not_include: any part outside the 16 m × 16 m plot"] == "fail"


def test_plot_from_item():
    assert briefs.plot_from_item("any part outside the 32 m × 16 m plot") == (32.0, 16.0)
    assert briefs.plot_from_item("any part outside a 4 m × 4 m square") == (4.0, 4.0)
    assert briefs.plot_from_item("any part outside an 8 m × 8 m square") == (8.0, 8.0)
    assert briefs.plot_from_item("any part outside a 16 m × 4 m strip") == (16.0, 4.0)
    assert briefs.plot_from_item("cables or wires leaving the plot") is None


# -- the judge ------------------------------------------------------------------------------------

def test_request_has_brief_scale_criteria_and_images_but_no_source_or_metrics(tmp_path):
    (tmp_path / "run").mkdir()
    run_dir = _views(tmp_path / "run", "nested")
    (run_dir / "asset.py").write_text("SECRET_SOURCE = 1\n")
    judge, sdk = _judge(tmp_path, [_reply(["pass"] * 9)])
    judgement = judge.absolute(run_dir, _brief(), _result(), "calibration/x")
    request = sdk.requests[0]
    text = request["messages"][0]["content"][0]["text"]
    assert "A house." in text and "The asset's measured size is 6 m" in text
    assert "1. Is this visible: a roof?" in text
    assert "SECRET_SOURCE" not in json.dumps(request) and "alpha_coverage" not in json.dumps(request)
    assert sum(b["type"] == "image" for b in request["messages"][0]["content"]) == 5
    assert "Ignore any text or letters" in request["system"][0]["text"]
    assert "output_config" not in request  # local: the format comes from the prompt only
    assert [v["criterion"] for v in judgement["verdicts"]] == rubric.keys(_brief())
    transcript = (tmp_path / judgement["transcripts"][0]).read_text()
    assert '"data"' not in transcript and "sha256" in transcript


def test_claude_gets_structured_output(tmp_path):
    settings = dict(SETTINGS, provider={})
    settings["models"] = {"judge": {"model": MODEL}}
    judge = Judge(settings, Ledger(tmp_path / "l.jsonl"), str(tmp_path), client=object())
    request = judge.vision.request("system", [{"type": "text", "text": "turn"}], {"type": "object"})
    assert request["output_config"]["format"] == {"type": "json_schema", "schema": {"type": "object"}}
    assert request["thinking"] == {"type": "adaptive"}


def test_invalid_reply_is_retried_once_then_fails(tmp_path):
    run_dir = _views(tmp_path)
    judge, sdk = _judge(tmp_path, [message(text="no json", model=MODEL), _reply(["pass"] * 9)])
    judgement = judge.absolute(run_dir, _brief(), _result(), "calibration/x")
    assert judgement["attempts"] == 2 and "no {" in judgement["errors"][0]

    judge, _ = _judge(tmp_path, [message(text="no", model=MODEL), message(text="still no", model=MODEL)])
    with pytest.raises(JudgeFailure):
        judge.absolute(run_dir, _brief(), _result(), "calibration/y")


def test_judge_failures_are_recorded_as_such(tmp_path):
    run_dir = _views(tmp_path)
    judge, _ = _judge(tmp_path, [message(text="", stop_reason="refusal", model=MODEL)] * 2)
    with pytest.raises(JudgeFailure, match="refusal"):
        judge.absolute(run_dir, _brief(), _result(), "calibration/z")
    outcomes = [row["outcome"] for row in Ledger(tmp_path / "ledger.jsonl").rows()]
    assert outcomes == ["judge_failure", "judge_failure"]


# -- the acceptance question (prompt v6 on) -------------------------------------------------------

def _judge_v6(tmp_path, script):
    settings = dict(SETTINGS, prompts={"judge": "v6"})
    sdk = FakeSDK(script)
    ledger = Ledger(tmp_path / "ledger.jsonl")
    client = ModelClient(ledger, str(tmp_path), settings["prices"], sdk=sdk, sleep=lambda s: None)
    return Judge(settings, ledger, str(tmp_path), client=client), sdk


def _reply_v6(verdicts, accept="yes"):
    return message(text=json.dumps({"verdicts": [{"id": i, "evidence": "seen", "verdict": v}
                                                 for i, v in enumerate(verdicts, 1)],
                                    "accept": {"reason": "ready to ship", "verdict": accept}}), model=MODEL)


def test_v6_asks_whether_the_judge_would_accept_the_run_and_records_it_apart(tmp_path):
    run_dir = _views(tmp_path)
    judge, sdk = _judge_v6(tmp_path, [_reply_v6(["pass"] * 9, accept="No")])
    judgement = judge.absolute(run_dir, _brief(), _result(), "x")
    assert judgement["accept"] == {"verdict": "no", "reason": "ready to ship", "source": MODEL}
    assert "Would you accept this as a finished asset" in sdk.requests[0]["system"][0]["text"]
    assert [v["criterion"] for v in judgement["verdicts"]] == rubric.keys(_brief()), "not a criterion"


def test_v6_reply_without_an_answer_is_retried(tmp_path):
    run_dir = _views(tmp_path)
    judge, _ = _judge_v6(tmp_path, [_reply(["pass"] * 9), _reply_v6(["pass"] * 9)])
    judgement = judge.absolute(run_dir, _brief(), _result(), "x")
    assert judgement["attempts"] == 2 and "accept" in judgement["errors"][0]
    assert judgement["accept"]["verdict"] == "yes"
    with pytest.raises(ValueError, match="maybe"):
        parse_judgement(json.dumps({"verdicts": [], "accept": {"verdict": "maybe"}}), 0)


def test_v6_says_no_by_measurement_when_nothing_rendered(tmp_path):
    judge, sdk = _judge_v6(tmp_path, [])
    judgement = judge.absolute(tmp_path, _brief(), dict(_result(), status="build_error"), "x")
    assert not sdk.requests
    assert judgement["accept"] == {"verdict": "no", "reason": "the run didn't render: build_error", "source": MEASURED}


def test_earlier_judge_prompts_and_the_selector_are_not_asked(tmp_path):
    from research.select import Selector
    run_dir = _views(tmp_path)
    judge, sdk = _judge(tmp_path, [_reply(["pass"] * 9)])
    assert not judge.asks_accept and "accept" not in judge.absolute(run_dir, _brief(), _result(), "x")
    assert "<acceptance>" not in sdk.requests[0]["system"][0]["text"]
    ledger, client = _client(tmp_path, AutoSDK(), "s")
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    assert "accept" not in selector.score(run_dir, _brief(), _result(), "x")


# -- the report -----------------------------------------------------------------------------------

def _label(verdicts, clear_cut=True):
    return {"render_id": "r", "labeller": "owner", "criteria": [
        {"criterion": key, "verdict": v, "clear_cut": clear_cut, "note": ""} for key, v in verdicts.items()]}


def _judgement(verdicts, source="model"):
    return {"verdicts": [{"criterion": key, "kind": rubric.FIXED_KIND if ":" not in key else rubric.MUST_INCLUDE,
                          "verdict": v, "evidence": "", "source": source} for key, v in verdicts.items()]}


def test_agreement_counts_judge_unsure_as_disagreement_and_skips_human_unsure():
    labels = {"r": _label({"style": "pass", "framing": "fail", "proportions": "unsure", "must_include: a": "pass"})}
    judged = {"r": _judgement({"style": "pass", "framing": "unsure", "proportions": "pass", "must_include: a": "fail"})}
    groups = report.agreement(labels, judged, excluded={})
    assert groups["overall"]["compared"] == 3 and groups["overall"]["agreed"] == 1
    assert groups["framing"]["judge_unsure"] == 1
    assert groups["proportions"]["human_unsure"] == 1
    assert groups["must include"]["agreed"] == 0


def test_agreement_leaves_out_excluded_and_not_clear_cut():
    labels = {"r": _label({"style": "pass"}, clear_cut=False), "x": _label({"style": "pass"})}
    judged = {"r": _judgement({"style": "fail"}), "x": _judgement({"style": "fail"})}
    groups = report.agreement(labels, judged, excluded={"x": "reason"})
    assert groups["overall"]["compared"] == 0 and groups["overall"]["not_clear_cut"] == 1


def test_known_negatives_must_fail_their_target():
    judged = {"broken-lamp_thin": _judgement({"style": "pass"}), "broken-empty": _judgement({"recognisable": "fail"})}
    rows = {row[0]: row for row in report.known_negatives(judged)}
    assert rows["broken-lamp_thin"][3] is False and rows["broken-empty"][3] is True
    assert rows["broken-grey_cube"][2] is None and rows["broken-grey_cube"][3] is False


def test_every_known_negative_and_exclusion_is_in_the_manifest():
    manifest = report.labels_module.load_manifest()
    assert set(report.KNOWN_NEGATIVES) <= set(manifest)
    assert set(report.EXCLUDED) <= set(manifest) and report.TEXT_TRAP[0] in manifest
    for render_id, prefix in report.KNOWN_NEGATIVES.items():
        assert any(c["key"].startswith(prefix) for c in manifest[render_id]["criteria"]), render_id


# -- pairwise, the selector and post-hoc scoring ----------------------------------------------------

class AutoSDK(FakeSDK):
    """Answers every request: pairwise calls with ``winners`` in turn, rubric calls with all ``verdict``."""

    def __init__(self, winners=("A",), verdict="pass", per_run=None):
        super().__init__([])
        self.winners = list(winners)
        self.verdict = verdict
        self.per_run = per_run or {}

    def stream(self, **request):
        self.requests.append(request)
        system = request["system"][0]["text"]
        text = request["messages"][0]["content"][0]["text"]
        if '"winner"' in system:
            winner = self.winners.pop(0) if len(self.winners) > 1 else self.winners[0]
            reply = json.dumps({"reasons": "r", "winner": winner})
        else:
            count = sum(1 for line in text.splitlines() if line[:1].isdigit() and ". " in line)
            verdict = next((v for marker, v in self.per_run.items() if marker in json.dumps(request)), self.verdict)
            reply = json.dumps({"verdicts": [{"id": i, "evidence": "e", "verdict": verdict} for i in range(1, count + 1)]})
        return _Stream(message(text=reply, model=request["model"]))


def _client(tmp_path, sdk, name):
    ledger = Ledger(tmp_path / (name + ".jsonl"))
    prices = {**SETTINGS["prices"], "local/selector": SETTINGS["prices"][MODEL]}
    return ledger, ModelClient(ledger, str(tmp_path / name), prices, sdk=sdk, sleep=lambda s: None)


SELECT_SETTINGS = dict(SETTINGS, models={**SETTINGS["models"], "selector": {"model": "local/selector", "thinking": "disabled"}},
                       prices={**SETTINGS["prices"], "local/selector": SETTINGS["prices"][MODEL]})


def test_parse_winner():
    from research.judge import parse_winner
    assert parse_winner('{"reasons": "x", "winner": "b"}') == ("B", "x")
    assert parse_winner('```json\n{"winner": "TIE"}\n```')[0] == "tie"
    with pytest.raises(ValueError):
        parse_winner('{"winner": "C"}')


def test_pairwise_maps_the_shown_order_back_and_records_the_seed(tmp_path):
    a, b = (tmp_path / "a", tmp_path / "b")
    a.mkdir(); b.mkdir()
    _views(a); _views(b)
    ledger, client = _client(tmp_path, AutoSDK(winners=("A",)), "j")
    judge = Judge(SETTINGS, ledger, str(tmp_path), client=client)
    results = {}
    for seed in range(20):
        verdict = judge.pairwise((a, _result()), (b, _result()), _brief(), "L", seed)
        assert verdict["seed"] == seed
        # The judge always says "A": that's whichever was shown first.
        assert verdict["winner"] == ("a" if verdict["a_shown_first"] else "b")
        results[verdict["a_shown_first"]] = True
    assert set(results) == {True, False}  # the seed decides the order, and both orders occur
    again = judge.pairwise((a, _result()), (b, _result()), _brief(), "L", 7)
    assert again["a_shown_first"] == judge.pairwise((a, _result()), (b, _result()), _brief(), "L", 7)["a_shown_first"]


def test_pairwise_both_orders_disagreeing_is_a_tie(tmp_path):
    a, b = (tmp_path / "a", tmp_path / "b")
    a.mkdir(); b.mkdir()
    _views(a); _views(b)
    ledger, client = _client(tmp_path, AutoSDK(winners=("A", "A")), "j")
    judge = Judge(SETTINGS, ledger, str(tmp_path), client=client)
    verdict = judge.pairwise((a, _result()), (b, _result()), _brief(), "L", 1, both_orders=True)
    assert len(verdict["orders"]) == 2 and verdict["winner"] == "tie"


def test_selector_prompt_differs_from_the_judges(tmp_path):
    from research.select import Selector
    ledger, client = _client(tmp_path, AutoSDK(), "s")
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    judge = Judge(SETTINGS, ledger, str(tmp_path), client=client)
    assert selector.system != judge.system and selector.model == "local/selector"


def test_selector_picks_most_passes_and_ties_go_to_the_later_run(tmp_path):
    from research.select import Selector
    from harness.loop import Iteration
    runs_ = []
    for index in (1, 2, 3):
        directory = tmp_path / "run{}".format(index)
        directory.mkdir()
        _views(directory)
        runs_.append(Iteration(index, str(directory), _result()))
    ledger, client = _client(tmp_path, AutoSDK(verdict="pass"), "s")
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    tied = selector.select("L", runs_, _brief())
    assert tied["selected_run"] == runs_[-1].run_dir and len(tied["scores"]) == 3

    assert selector.select("L", runs_[:1], _brief())["selected_run"] == runs_[0].run_dir
    assert selector.select("L", [], _brief())["selected_run"] is None
    assert len(client.sdk.requests) == 3  # one per candidate, none for one or no candidates


def _experiment(tmp_path, statuses=("ok", "ok", "build_error")):
    """A finished one-loop experiment on the detached_house brief, with real view files."""
    from research import REPO_ROOT
    experiment = tmp_path / "exp"
    experiment.mkdir()
    (experiment / "config.json").write_text(json.dumps({"seed": "research/seeds/stub.py"}))
    ledger = Ledger(experiment / "ledger.jsonl")
    key = "B/rep-1/detached_house"
    ledger.event(key, "loop_started")
    for index, status in enumerate(statuses, 1):
        run_dir = tmp_path / "runs" / "it{}".format(index)
        run_dir.mkdir(parents=True)
        (run_dir / "asset.py").write_text("# attempt {}\n".format(index))
        result = dict(_result(), status=status)
        (run_dir / "result.json").write_text(json.dumps(result))
        if status == "ok":
            for direction in images.DIRECTIONS:
                (run_dir / "looking-{}".format(direction)).mkdir()
                Image.new("RGBA", (4, 4), (index * 40, 0, 0, 255)).save(run_dir / "looking-{}".format(direction) / "dimetric.png")
        ledger.event(key, "iteration", iteration=index, run_dir=os.path.relpath(run_dir, REPO_ROOT), status=status)
    ledger.event(key, "loop_finished")
    return experiment, key


def test_score_selects_judges_and_compares_then_resumes(tmp_path):
    from research import score
    from research.select import Selector
    experiment, key = _experiment(tmp_path)
    sdk = AutoSDK()
    ledger, client = _client(tmp_path, sdk, "c")
    judge = Judge(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    summary = score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector, log=lambda *a: None)
    assert summary[key].endswith("it2")  # two candidates tie; the later wins

    selections = [json.loads(l) for l in open(experiment / "selections.jsonl")]
    absolute = [json.loads(l) for l in open(experiment / "judgements" / "absolute.jsonl")]
    pairwise = [json.loads(l) for l in open(experiment / "judgements" / "pairwise.jsonl")]
    assert len(selections) == 1 and len(selections[0]["candidates"]) == 2
    assert {row["run_dir"].split("/")[-1]: row["roles"] for row in absolute} == {
        "it1": ["first_ok"], "it2": ["selected"], "it3": ["last"]}
    it3 = next(row for row in absolute if row["run_dir"].endswith("it3"))
    assert it3["attempts"] == 0 and all(v["source"] == MEASURED for v in it3["verdicts"])  # didn't render
    assert [(row["b_role"], row["run_b"].split("/")[-1]) for row in pairwise] == [("first_ok", "it1")]
    assert pairwise[0]["method"] == "from_absolute" and pairwise[0]["winner"] == "tie"  # both pass everything

    calls = len(sdk.requests)
    score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector, log=lambda *a: None)
    assert len(sdk.requests) == calls  # everything was already done


def test_score_can_judge_a_loops_first_and_last_runs(tmp_path):
    from research import score
    from research.select import Selector
    experiment, key = _experiment(tmp_path, statuses=("ok", "ok", "build_error", "ok", "ok", "ok"))
    ledger, client = _client(tmp_path, AutoSDK(), "c")
    judge = Judge(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector, log=lambda *a: None,
                           first=3, last=2)
    absolute = [json.loads(l) for l in open(experiment / "judgements" / "absolute.jsonl")]
    assert {row["run_dir"].split("/")[-1]: row["roles"] for row in absolute} == {
        "it1": ["first_ok"], "it2": ["it2"], "it3": ["it3"], "it5": ["it5"], "it6": ["last", "selected"]}


def test_a_last_window_selects_and_judges_only_a_loops_last_runs(tmp_path):
    from research import score
    from research.select import Selector
    experiment, key = _experiment(tmp_path, statuses=("ok", "ok", "ok", "build_error", "ok", "ok"))
    ledger, client = _client(tmp_path, AutoSDK(), "c")
    judge = Judge(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector, log=lambda *a: None,
                           window=3)
    (selection,) = [json.loads(l) for l in open(experiment / "selections.jsonl")]
    assert [run.split("/")[-1] for run in selection["candidates"]] == ["it5", "it6"]
    absolute = [json.loads(l) for l in open(experiment / "judgements" / "absolute.jsonl")]
    assert sorted(row["run_dir"].split("/")[-1] for row in absolute) == ["it4", "it5", "it6"]


def test_first_and_last_runs_that_overlap_are_judged_once():
    from harness.loop import Iteration
    from research import score
    history = [Iteration(index, "run{}".format(index), {"status": "ok"}) for index in range(1, 11)]
    chosen = score.to_judge(history, history[4], first=12, last=5)
    assert sorted(item.index for item in chosen.values()) == list(range(1, 11)), "ten runs, each once"
    assert len(chosen) == 10


def test_selector_never_reads_judgements_and_judge_never_reads_selections(tmp_path, monkeypatch):
    import builtins
    from research import score
    from research.select import Selector
    experiment, key = _experiment(tmp_path, statuses=("ok", "ok"))
    ledger, client = _client(tmp_path, AutoSDK(), "c")
    judge = Judge(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    opened, inside = [], []
    real_open = builtins.open

    def recording_open(path, *args, **kwargs):
        if inside:
            opened.append((inside[-1], str(path)))
        return real_open(path, *args, **kwargs)

    def wrap(obj, name, who):
        original = getattr(obj, name)

        def wrapped(*args, **kwargs):
            inside.append(who)
            try:
                return original(*args, **kwargs)
            finally:
                inside.pop()
        monkeypatch.setattr(obj, name, wrapped)

    wrap(selector, "select", "selector")
    wrap(judge, "absolute", "judge")
    wrap(judge, "pairwise", "judge")
    monkeypatch.setattr(builtins, "open", recording_open)
    score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector, log=lambda *a: None)
    monkeypatch.setattr(builtins, "open", real_open)
    assert {who for who, _ in opened} == {"selector", "judge"}
    assert not [path for who, path in opened if who == "selector" and "judgements" in path]
    assert not [path for who, path in opened if who == "judge" and "selections" in path]


def test_same_brief_pairs_and_flip_rate():
    manifest = {"a": {"brief": "x"}, "b": {"brief": "x"}, "c": {"brief": "y"}, "d": {"brief": "x"}}
    assert report.same_brief_pairs(manifest, {"a", "b", "c"}) == [("a", "b")]
    rows = [{"winner_ab": "a", "winner_ba": "a"}, {"winner_ab": "a", "winner_ba": "b"}, {"winner_ab": "tie", "winner_ba": "tie"}]
    assert report.flip_rate(rows) == (1, 3)


def test_score_reads_briefs_from_the_experiments_brief_dir(tmp_path):
    from research import score
    from research.select import Selector
    experiment, key = _experiment(tmp_path)
    subset = tmp_path / "subset"
    subset.mkdir()
    text = open(os.path.join(briefs.BRIEFS_DIR, "detached_house.md"), encoding="utf-8").read()
    (subset / "detached_house.md").write_text(text.replace("# Detached house", "# Subdirectory house", 1))
    (experiment / "config.json").write_text(json.dumps({"seed": "research/seeds/stub.py", "brief_dir": str(subset)}))
    sdk = AutoSDK()
    ledger, client = _client(tmp_path, sdk, "c")
    judge = Judge(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector, log=lambda *a: None)
    assert sdk.requests and all("Subdirectory house" in json.dumps(request) for request in sdk.requests)


def test_score_stages_run_separately(tmp_path):
    from research import score
    from research.select import Selector
    experiment, key = _experiment(tmp_path)
    sdk = AutoSDK(winners=("A",))
    ledger, client = _client(tmp_path, sdk, "c")
    judge = Judge(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    run = lambda stage: score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector,
                                               stages=(stage,), log=lambda *a: None)
    assert run("judge") == {}  # nothing selected yet: the judge stage skips the loop
    run("select")
    models = {request["model"] for request in sdk.requests}
    assert models == {"local/selector"} and not (experiment / "judgements").exists()
    sdk.requests.clear()
    run("judge")
    assert {request["model"] for request in sdk.requests} == {MODEL}
    assert (experiment / "judgements" / "absolute.jsonl").exists()


def test_interleaved_layout_puts_each_view_of_a_beside_b(tmp_path):
    a, b = (tmp_path / "a", tmp_path / "b")
    a.mkdir(); b.mkdir()
    _views(a); _views(b)
    labels = [block["text"] for block in images.paired_view_blocks(a, b) if block["type"] == "text"]
    assert labels[:4] == ["Looking north, asset A:", "Looking north, asset B:", "Looking east, asset A:",
                          "Looking east, asset B:"]
    assert len(labels) == 10
    settings = dict(SETTINGS, prompts={"judge": "v2", "pairwise": "v3"},
                    models={"judge": dict(SETTINGS["models"]["judge"], pairwise_layout="interleaved")})
    ledger, client = _client(tmp_path, AutoSDK(winners=("B",)), "j")
    judge = Judge(settings, ledger, str(tmp_path), client=client)
    verdict = judge.pairwise((a, _result()), (b, _result()), _brief(), "L", 3)
    assert verdict["prompt_version"] == "v3" and verdict["layout"] == "interleaved"
    shown = client.sdk.requests[0]["messages"][0]["content"]
    assert shown[1]["text"] == "Looking north, asset A:"


def test_position_counts():
    rows = [{"a": "x", "b": "y", "winner_ab": "y", "winner_ba": "x"}, {"a": "x", "b": "y", "winner_ab": "x", "winner_ba": "tie"}]
    assert report.position_counts(rows) == (1, 2, 1)


def test_measured_verdicts_are_kept_out_of_the_judges_agreement():
    labels = {"r": _label({"framing": "pass", "style": "pass"})}
    judged = {"r": {"verdicts": [
        {"criterion": "framing", "kind": rubric.FIXED_KIND, "verdict": "fail", "evidence": "", "source": MEASURED},
        {"criterion": "style", "kind": rubric.FIXED_KIND, "verdict": "pass", "evidence": "", "source": "model"}]}}
    assert report.agreement(labels, judged, excluded={})["overall"]["compared"] == 1
    assert "framing" not in report.agreement(labels, judged, excluded={})
    measured = report.agreement(labels, judged, excluded={}, measured=True)["overall"]
    assert measured["compared"] == 1 and measured["agreed"] == 0
    assert [row[1]["criterion"] for row in report.disagreements(labels, judged, excluded={}, measured=True)] == ["framing"]
    assert report.disagreements(labels, judged, excluded={}) == []


def test_pairwise_from_absolute_counts_passes():
    from research.judge import pairwise_from_absolute
    def judgement(*verdicts):
        return {"model": MODEL, "prompt_version": "v3", "verdicts": [{"verdict": v} for v in verdicts]}
    assert pairwise_from_absolute(judgement("pass", "pass", "fail"), judgement("pass", "fail", "fail"))["winner"] == "a"
    assert pairwise_from_absolute(judgement("fail", "unsure"), judgement("pass", "fail"))["winner"] == "b"
    tie = pairwise_from_absolute(judgement("pass", "fail"), judgement("fail", "pass"))
    assert tie == {"winner": "tie", "passes_a": 1, "passes_b": 1, "method": "from_absolute", "model": MODEL,
                   "prompt_version": "v3"}


@pytest.mark.skipif(not os.path.isdir(report.build_set.SET_DIR), reason="the calibration set isn't built here")
def test_report_without_the_judge_never_calls_it(tmp_path):
    class NoJudge:
        model, prompt_version, pairwise_version, pairwise_layout = MODEL, "v1", "v1", "grouped"

        def __getattr__(self, name):
            raise AssertionError("the judge was called: " + name)

    logged = []
    path = report.run(SETTINGS, str(tmp_path), judge=NoJudge(), use_judge=False, pairwise=True, log=logged.append)
    assert os.path.exists(path) and logged and all("not judged yet" in line for line in logged)


def test_rerender_maps_cut_runs_and_score_uses_the_rerender(tmp_path, monkeypatch):
    from research import REPO_ROOT, rerender, score
    from research.select import Selector
    experiment, key = _experiment(tmp_path, statuses=("ok", "ok"))
    runs_root = tmp_path / "runs"
    # Put the runs where an experiment's runs live: runs/<id>/<variant>/<slot>/<asset>/<stamp>.
    ledger_path = experiment / "ledger.jsonl"
    rows = [json.loads(line) for line in open(ledger_path)]
    for index, row in enumerate(rows):
        if row["event"] == "iteration":
            src = os.path.join(REPO_ROOT, row["run_dir"])
            dst = runs_root / "exp" / "B" / "rep-1" / "detached-house" / "stamp{}".format(row["iteration"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.rename(src, dst)
            result = json.loads((dst / "result.json").read_text())
            if row["iteration"] == 2:  # a 40 m-wide asset: the old 15 m camera cut it
                result["metrics"]["bounds"] = [[-20, -20, 0], [20, 20, 10]]
            (dst / "result.json").write_text(json.dumps(result))
            rows[index]["run_dir"] = os.path.relpath(dst, REPO_ROOT)
    ledger_path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    rendered = []

    def fake_render(asset_path, target_root, name, result):
        new_dir = tmp_path / "new" / name
        shutil.copytree(os.path.dirname(asset_path), new_dir)
        rendered.append((str(target_root), name))
        return new_dir

    mapping = rerender.rerender_experiment(str(experiment), render=fake_render, runs_root=str(runs_root), log=lambda *a: None)
    assert len(mapping) == 1 and rendered == [(str(runs_root / "exp-rerendered" / "B" / "rep-1"), "detached-house")]
    assert rerender.rerender_experiment(str(experiment), render=None, runs_root=str(runs_root), log=lambda *a: None) == mapping

    ledger, client = _client(tmp_path, AutoSDK(), "c")
    judge = Judge(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    selector = Selector(SELECT_SETTINGS, ledger, str(tmp_path), client=client)
    score.score_experiment(str(experiment), SELECT_SETTINGS, judge=judge, selector=selector, log=lambda *a: None)
    absolute = [json.loads(l) for l in open(experiment / "judgements" / "absolute.jsonl")]
    by_original = {row["original_run_dir"]: row["run_dir"] for row in absolute}
    (old, new), = mapping.items()
    assert by_original[old] == new  # the cut run was judged from its re-render
    assert all(o == r for o, r in by_original.items() if o != old)


def test_rerender_refuses_a_directory_without_a_ledger(tmp_path):
    from research import rerender
    with pytest.raises(FileNotFoundError, match="no ledger"):
        rerender.rerender_experiment(str(tmp_path / "experiments" / "a b c"), render=None)
