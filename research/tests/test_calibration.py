"""Phase 10: the rubric, the scale paragraph, the calibration set builder, and the label format."""

import dataclasses
import json
import os
import shutil
import subprocess

import pytest

from research import RESEARCH_DIR, rubric, scale
from research import briefs as briefs_module
from research.calibration import build_set, labels

CALIBRATION_DIR = os.path.join(RESEARCH_DIR, "calibration")
DIRECTIONS = ("looking-north", "looking-east", "looking-south", "looking-west")


def market_crate():
    return briefs_module.parse(os.path.join(briefs_module.BRIEFS_DIR, "market_crate.md"))


# ---------------------------------------------------------------------------
# Rubric and scale
# ---------------------------------------------------------------------------

def test_criteria_cover_the_brief_then_the_fixed_ones():
    brief = market_crate()
    keys = rubric.keys(brief)
    assert keys[:len(brief.must_include)] == ["must_include: " + item for item in brief.must_include]
    assert keys[len(brief.must_include):-len(rubric.FIXED)] == ["must_not_include: " + item for item in brief.must_not_include]
    assert keys[-len(rubric.FIXED):] == ["recognisable", "structurally plausible", "proportions", "style",
                                        "framing", "sprite readability"]
    absent = rubric.criteria(brief)[len(brief.must_include)]
    assert absent.question.startswith("Is this absent")


def test_every_brief_has_a_valid_rubric():
    for brief in briefs_module.load_all():
        assert len(set(rubric.keys(brief))) == len(rubric.keys(brief))


def test_a_repeated_item_is_rejected():
    brief = market_crate()
    brief = dataclasses.replace(brief, must_include=brief.must_include + brief.must_include[:1])
    with pytest.raises(ValueError, match="repeats"):
        rubric.criteria(brief)


def ok_result(bbox=(24.0, 24.0, 110.0), ortho=167.0, coverage=0.3, clipped=False):
    return {"status": "ok", "config": {"ortho_scale": ortho},
            "metrics": {"bbox": list(bbox) if bbox else None, "alpha_coverage": coverage, "clipped": clipped},
            "outputs": {"views": ["{}/dimetric.png".format(d) for d in DIRECTIONS]}}


def test_scale_paragraph_states_size_and_view_width():
    text = scale.describe_scale(ok_result())
    assert "24 m (east–west) × 24 m (north–south) × 110 m (tall)" in text
    assert "Each view is 167 m across" in text
    small = scale.describe_scale(ok_result(bbox=(0.8, 0.6, 0.997), ortho=2.2))
    assert "0.8 m (east–west) × 0.6 m (north–south) × 1 m (tall)" in small and "2.2 m across" in small


def test_scale_paragraph_for_empty_and_failed_runs():
    assert scale.describe_scale(ok_result(bbox=None)).startswith("Nothing was built")
    assert scale.describe_scale({"status": "build_error"}) is None


# ---------------------------------------------------------------------------
# build_set, with a fake renderer
# ---------------------------------------------------------------------------

def make_run(directory, result=None, pixels=b"png"):
    os.makedirs(directory, exist_ok=True)
    result = result or ok_result()
    for relative in (result.get("outputs") or {}).get("views", []):
        os.makedirs(os.path.join(directory, os.path.dirname(relative)), exist_ok=True)
        with open(os.path.join(directory, relative), "wb") as handle:
            handle.write(pixels + relative.encode())
    with open(os.path.join(directory, "result.json"), "w") as handle:
        json.dump(result, handle)
    with open(os.path.join(directory, "asset.py"), "w") as handle:
        handle.write('"""Fake."""\n')
    return str(directory)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A self-contained calibration directory: briefs, an asset, a run, and a fake renderer."""
    briefs_dir = tmp_path / "briefs"
    briefs_dir.mkdir()
    shutil.copy(os.path.join(briefs_module.BRIEFS_DIR, "market_crate.md"), briefs_dir)
    asset = tmp_path / "asset.py"
    asset.write_text('"""Fake."""\n')
    existing_run = make_run(tmp_path / "runs" / "existing")
    monkeypatch.setattr(build_set, "REPO_ROOT", str(tmp_path))
    rendered = []

    def render(asset_path, render_id):
        rendered.append(render_id)
        return make_run(tmp_path / "runs" / "calibration" / render_id, ok_result(coverage=0.004, bbox=None))

    def write_sources(entries):
        path = tmp_path / "sources.json"
        path.write_text(json.dumps({"renders": entries}))
        return str(path)

    def build(entries=None, **overrides):
        entries = entries if entries is not None else [
            {"id": "broken-empty", "category": "broken", "brief": "market_crate", "asset": "asset.py",
             "expect": {"status": "ok", "max_coverage": 0.01}},
            {"id": "model-crate", "category": "model", "brief": "market_crate", "run": "runs/existing"},
        ]
        options = dict(sources_path=write_sources(entries), manifest_path=str(tmp_path / "manifest.json"),
                       set_dir=str(tmp_path / "set"), briefs_dir=str(briefs_dir), render=render, out=open(os.devnull, "w"))
        options.update(overrides)
        return build_set.build(**options)

    def manifest():
        return {item["id"]: item for item in json.loads((tmp_path / "manifest.json").read_text())["renders"]}

    return type("Workspace", (), dict(root=tmp_path, build=staticmethod(build), manifest=staticmethod(manifest),
                                      rendered=rendered, existing_run=existing_run))


def test_build_renders_assets_and_copies_runs(workspace):
    assert workspace.build() == []
    manifest = workspace.manifest()
    assert workspace.rendered == ["broken-empty"]
    crate = manifest["model-crate"]
    assert sorted(crate["images"]) == sorted(DIRECTIONS)
    assert crate["run_dir"] == "runs/existing" and crate["source"] == {"run": "runs/existing"}
    assert [c["key"] for c in crate["criteria"]] == rubric.keys(market_crate())
    assert crate["brief_title"] == "Market crate" and "Must include:" in crate["brief_text"]
    assert "Tier" not in crate["brief_text"]
    assert crate["scale"].startswith("The asset's measured size")
    assert crate["brief_size"] == market_crate().size
    assert crate["size_check"]["criterion"] == "overall size"
    for direction, digest in crate["images"].items():
        assert build_set.sha256(str(workspace.root / "set" / "model-crate" / (direction + ".png"))) == digest
    assert (workspace.root / "set" / "model-crate" / "asset.py").exists()


def test_build_is_idempotent(workspace):
    workspace.build()
    first = (workspace.root / "manifest.json").read_text()
    assert workspace.build() == []
    assert (workspace.root / "manifest.json").read_text() == first
    assert workspace.rendered == ["broken-empty"]


def test_a_lost_set_is_recopied_from_its_run_and_checked(workspace):
    workspace.build()
    before = workspace.manifest()
    shutil.rmtree(workspace.root / "set")
    assert workspace.build() == []
    assert workspace.manifest() == before and workspace.rendered == ["broken-empty"]

    make_run(workspace.existing_run, pixels=b"changed")
    shutil.rmtree(workspace.root / "set" / "model-crate")
    problems = workspace.build()
    assert any("no longer match" in problem for problem in problems)
    assert workspace.manifest()["model-crate"]["images"] == before["model-crate"]["images"]


def test_changing_an_ids_source_is_refused(workspace):
    workspace.build()
    make_run(workspace.root / "runs" / "other")
    problems = workspace.build([{"id": "model-crate", "category": "model", "brief": "market_crate", "run": "runs/other"}])
    assert any("new id" in problem for problem in problems)
    assert workspace.manifest()["model-crate"]["source"] == {"run": "runs/existing"}


def test_editing_a_rendered_asset_is_reported_not_rerendered(workspace):
    workspace.build()
    before = workspace.manifest()["broken-empty"]
    (workspace.root / "asset.py").write_text('"""Fake, edited."""\n')
    problems = workspace.build()
    assert len(problems) == 1 and "changed since it was rendered" in problems[0]
    assert workspace.manifest()["broken-empty"] == before and workspace.rendered == ["broken-empty"]


def test_a_variant_that_misses_its_purpose_is_reported(workspace):
    problems = workspace.build([{"id": "broken-empty", "category": "broken", "brief": "market_crate",
                                 "asset": "asset.py", "expect": {"min_coverage": 0.9, "clipped": True}}])
    assert len(problems) == 1 and "below 0.9" in problems[0] and "clipped is False, expected True" in problems[0]


def test_removed_sources_are_dropped(workspace):
    workspace.build()
    workspace.build([{"id": "model-crate", "category": "model", "brief": "market_crate", "run": "runs/existing"}])
    assert list(workspace.manifest()) == ["model-crate"]


def test_an_unrendered_run_is_refused(workspace):
    make_run(workspace.root / "runs" / "broken", {"status": "build_error", "outputs": None})
    with pytest.raises(build_set.BuildError, match="only a rendered run"):
        workspace.build([{"id": "model-bad", "category": "model", "brief": "market_crate", "run": "runs/broken"}])


def test_sources_are_validated(workspace):
    entries = [
        {"id": "a", "category": "model", "brief": "market_crate", "run": "runs/existing"},
        {"id": "a", "category": "nonsense", "brief": "no_such_brief", "asset": "asset.py", "run": "runs/existing",
         "colour": "red"},
    ]
    with pytest.raises(build_set.BuildError) as error:
        workspace.build(entries)
    for expected in ("id repeated", "category must be", "no brief", "exactly one of", "unknown key"):
        assert expected in str(error.value)


def test_the_real_sources_file_is_valid():
    entries = build_set.load_sources()
    categories = {entry["category"] for entry in entries}
    assert {"existing", "broken", "text_trap", "size_wrong"} <= categories
    variants = {os.path.basename(entry["asset"]) for entry in entries if "variants/" in entry.get("asset", "")}
    assert variants == set(name for name in os.listdir(os.path.join(CALIBRATION_DIR, "variants")) if name.endswith(".py"))


@pytest.mark.skip(reason="the variants were written for the assetkit retired on 30 Oct 2026; the set's renders "
                         "and labels are fixed, so they're kept as a record and not rebuilt")
def test_variants_pass_the_static_check():
    from harness import contract

    directory = os.path.join(CALIBRATION_DIR, "variants")
    for name in sorted(os.listdir(directory)):
        if name.endswith(".py"):
            with open(os.path.join(directory, name)) as handle:
                contract.check_static(handle.read())


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------

def fake_manifest():
    brief = market_crate()
    return {"crate": {"id": "crate", "criteria": [c.as_dict() for c in rubric.criteria(brief)]}}


def label(render_id="crate", labeller="owner", **changes):
    record = {"render_id": render_id, "labeller": labeller, "time": "2026-10-30T09:00:00Z",
              "criteria": [{"criterion": key, "verdict": "pass", "clear_cut": True, "note": ""}
                           for key in rubric.keys(market_crate())],
              "example": False}
    record.update(changes)
    return record


def test_a_complete_label_is_valid():
    assert labels.problems(label(), fake_manifest()) == []


@pytest.mark.parametrize("change, expected", [
    (lambda r: r["criteria"][0].update(verdict="maybe"), "verdict must be one of"),
    (lambda r: r["criteria"].pop(), "missing criteria"),
    (lambda r: r["criteria"].append(dict(r["criteria"][0], criterion="made up")), "not in this render's rubric"),
    (lambda r: r["criteria"].append(dict(r["criteria"][0])), "more than once"),
    (lambda r: r["criteria"][0].update(clear_cut="yes"), "clear_cut must be"),
    (lambda r: r.update(render_id="nope"), "not in the manifest"),
    (lambda r: r.pop("example"), "fields must be exactly"),
])
def test_label_problems(change, expected):
    record = label()
    change(record)
    assert any(expected in problem for problem in labels.problems(record, fake_manifest()))


def test_check_counts_progress_and_rejects_duplicates():
    records = [(1, label()), (2, label(labeller="owner-retest")), (3, label(example=True)), (4, label())]
    found, progress = labels.check(records, fake_manifest())
    assert found == ["line 4: crate is labelled twice by owner; keep one"]
    assert progress == {"owner": {"crate"}, "owner-retest": {"crate"}}


def test_template_and_examples():
    with open(os.path.join(CALIBRATION_DIR, "labels.template.jsonl")) as handle:
        template = json.loads(handle.read())
    assert sorted(template) == sorted(labels.FIELDS)
    assert sorted(template["criteria"][0]) == sorted(labels.CRITERION_FIELDS)

    examples = labels.load(os.path.join(CALIBRATION_DIR, "labels.example.jsonl"))
    assert len(examples) == 2 and all(record["example"] for _, record in examples)
    found, progress = labels.check(examples, labels.load_manifest())
    assert found == [] and progress == {}


# ---------------------------------------------------------------------------
# The labelling page
# ---------------------------------------------------------------------------

def test_the_page_never_fetches_judge_output():
    for name in ("label.html", "label.js"):
        with open(os.path.join(CALIBRATION_DIR, name)) as handle:
            text = handle.read().lower()
        assert "judgement" not in text and "judgment" not in text


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run label.js")
def test_the_pages_export_passes_the_validator():
    brief = market_crate()
    criteria = [c.as_dict() for c in rubric.criteria(brief)]
    renders = [{"id": "render-{}".format(n), "criteria": criteria} for n in range(5)]
    output = subprocess.run(
        ["node", os.path.join(RESEARCH_DIR, "tests", "label_js_check.mjs"), json.dumps({"renders": renders})],
        capture_output=True, text=True, check=True).stdout
    result = json.loads(output)

    assert sorted(result["order"]) == sorted(r["id"] for r in renders)
    assert result["order"] == result["order_again"]
    assert result["partial_complete"] is False
    manifest = {r["id"]: r for r in renders}
    records = [(n, json.loads(line)) for n, line in enumerate(result["exported"].splitlines(), 1)]
    assert len(records) == 5 and {record["labeller"] for _, record in records} == {"owner"}
    found, progress = labels.check(records, manifest)
    assert found == [] and progress == {"owner": set(manifest)}
    assert records[0][1]["criteria"][0]["note"] == "a note"
    assert result["reexported"] == result["exported"]
    assert result["counts"] == {"imported": 5, "skipped": 2}
