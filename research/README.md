# research/

Part 2 of the autoresearch pipeline: measuring how well a language model writes asset files, and how
well a vision model judges the renders. The harness in `scripts/harness/` is driven from here as a
library. **Nothing under `scripts/` imports this package**, so the harness stays model-free.

## Layout

| Path | What it is |
| --- | --- |
| `briefs/<brief_id>.md` | The tasks: one object per file, with a checklist the judge grades |
| `briefs/<set>/<brief_id>.md` | A separate set, such as `edinburgh-briefs/`: run only through a config's `brief_dir` |
| `briefs/_template.md` | The blank template, with the rule and examples for every field |
| `briefs/split.json` | Which briefs are held out from prompt tuning. Made once, by `split_briefs` |
| `seeds/stub.py` | The seed file every loop starts from: one 1 m box, default `CONFIG` |
| `briefs.py` | The brief parser and `check` command |
| `split_briefs.py` | Makes the training and held-out split |
| `config.py` | Loads and validates `experiments/<id>/config.json` |
| `layout.py` | Each loop's own asset file and run tree |
| `attempts.py` | Which runs count as attempts (not the seed, not a `NO_CHANGE` re-render) |
| `ledger.py` | The append-only `ledger.jsonl`: every model call, its cost, and loop events |
| `experiment.py` | Runs the matrix of loops, with a budget cap; resumable |
| `rewriter.py` | The Claude rewriter: `make(config)` returns `rewrite(source, previous)` for variants A-prime, B, C and D |
| `client.py` | The only module that calls the API: streaming, retries, the ledger and transcripts |
| `feedback.py` | What variant B is told about a run: result, framing hints, plot check, attempt log |
| `checks.py` | Programmatic checks: `plot_check` and `size_check` |
| `rubric.py` | The criteria a render is judged on, per brief: the one definition |
| `scale.py` | The scale paragraph: the measured size, in words, for judges and labellers |
| `images.py` | The views on mid-grey, labelled, plus the quarter-size copy, as image blocks |
| `judge.py` | The judge: absolute (per criterion) and pairwise, from the images alone |
| `critic.py` | Variant D's critic: up to 5 notes on the previous render, for the rewriter only; `check` runs its sanity check |
| `export/` | The export render at the game's spec, and its preview (see `export/README.md`) |
| `select.py` | The selector: picks one run per loop, with its own model and prompt |
| `score.py` | Selects and scores an experiment's finished loops after the fact |
| `rerender.py` | Re-renders runs cut by the old fixed-distance camera, for scoring; originals untouched |
| `calibration/` | The human-labelled calibration set, its labelling page, and the agreement report |
| `prompts/` | Versioned prompt templates (`<name>.<version>.md`) |
| `configs/` | Versioned experiment configs, such as the staged smoke tests |
| `configs/judging/` | Judging configs: which model judges and selects, with which prompts |
| `tests/` | Research tests. No network calls |

Outputs are git-ignored:

```
experiments/<id>/config.json        frozen once the first loop starts (only budget_usd may change)
experiments/<id>/ledger.jsonl
experiments/<id>/workspace/<variant>/<slot>/<brief_id>.py
runs/<id>/<variant>/<slot>/<brief-name>/<UTC>-<nnn>/
```

`<slot>` is `rep-<n>`, or `rep-<n>-retry-<k>` for a loop restarted after an interruption.

## Writing briefs

1. Copy `briefs/_template.md` to `briefs/<brief_id>.md`, with a snake_case name such as
   `water_well.md`. `market_crate.md` and `water_well.md` are worked samples.
2. Describe the object, never the code. Each "Must include" item must be one thing, visible in the
   renders on its own: the judge grades each one pass or fail.
3. Check as you go:

   ```sh
   python -m research.briefs check            # every brief
   python -m research.briefs check research/briefs/water_well.md
   ```

   Errors name the file, line and field. Warnings about tier balance are expected until the set
   is complete: aim for at least 4 briefs per tier, and no tier over 40% of the set.
4. **A set of briefs** in its own subdirectory (such as `small-town-briefs/`) can carry a
   `_set.json` of rules for every brief in it: square plots in whole tiles, a height cap,
   height-only size checks, no tier-balance warnings. The template's last section, "Brief sets",
   documents the rules, and the conventions for briefs made for the game (a ground tile per
   asset, the front facing south, 2–4 storeys).

## Splitting

Once all 20–30 briefs are written and `check` passes:

```sh
python -m research.split_briefs
```

A third of each tier is held out by a seeded random draw. Run it **once**, before any prompt is
tuned: held-out briefs are never used for tuning, and re-splitting later would leak them. It
refuses to replace `split.json` without `--force`. Briefs added after the split count as training.

## Running an experiment

```sh
python -m research.experiment run experiments/<id>/config.json --rewriter module:factory
python -m research.experiment run research/tests/fixtures/dry.json --dry-run   # no model, no cost
python -m research.experiment status experiments/<id>/config.json
```

Config keys: `id`, `variants` (`A-prime`, `B`, `C`, `D`), `repetitions`, `briefs` (a list of ids,
or `all`, `training`, `held_out`), `iterations`, `budget_usd`, and optionally `brief_dir`,
`search_policy`, `seed`, `models`, `prompts`, `prices`, `samples`, `timeout`. Unknown keys are
rejected.

`brief_dir` (relative to the repo) takes the briefs from one directory instead of
`research/briefs/`, and only from that directory: `"brief_dir": "research/briefs/edinburgh-briefs"`
with `"briefs": "all"` runs the Edinburgh set without re-running the top-level briefs, and the
top level never picks up a subdirectory's briefs. `score` reads it from the experiment's saved
config. Check a set with `python -m research.briefs check research/briefs/edinburgh-briefs`.

Research renders are **framed automatically** from the asset's measured size (`--auto-frame`), not
from the `ortho_scale` and `focus_height` the model writes: before this, the model's own frame was
the main cause of rejected runs. The v2 prompts tell the model so.

A run is **accepted** when it renders, is framed (coverage 5–90%, nothing clipped) and, if the brief
has a plot, stays inside it (`checks.accepted`). An asset outside its plot is a rejected run,
however good it looks: the search policy reverts from it, the selector never picks it, and the
attempt log says so.

Every loop uses all its iterations: it never stops early on an accepted run or on failures.
Loops run in the order repetition → brief → variant, so a budget cap leaves the matrix even. Run
the same command again to resume: finished loops are skipped, and interrupted or budget-capped
ones restart from the seed in a new slot.

## Live runs: staged smoke tests

Live runs need the `anthropic` SDK (`research/requirements.txt`, installed in the
`paint-by-language-model` conda environment) and `ANTHROPIC_API_KEY` in the environment. The key
stays on the host: the container never sees it.

Spend in small steps, and look at each result before the next:

| Config | What it checks | Calls | Cap |
| --- | --- | --- | --- |
| `research/configs/smoke-1-call.json` | One B iteration on `market_crate`: the request is accepted, the response parses, the pre-check runs, the file renders, the ledger and transcript are written | 1 (2 with a repair) | $1 |
| `research/configs/smoke-2-feedback.json` | Three B iterations: feedback reaches the model, the cache is read from the second call | 3 | $3 |
| `research/configs/smoke-3-full-loop.json` | A full 8-iteration loop each for A-prime and B | 16 | $8 |

```sh
conda activate paint-by-language-model
export ANTHROPIC_API_KEY=…   # however you normally provide it
BLENDER=scripts/blender-docker python -m research.experiment run research/configs/smoke-1-call.json --rewriter research.rewriter:make
python -m research.experiment status research/configs/smoke-1-call.json
```

Then look at `experiments/smoke-1-call/`: `ledger.jsonl` (cost, stop reason, cache tokens),
`transcripts/` (the exact prompt and response), and the run under `runs/smoke-1-call/`. Each cap
is checked before every call and after every iteration, so the most a cap can be overshot by is one
call (at most about $1.30 at `max_tokens` 64k).

## Local models

An experiment or judging config can point at an Anthropic-compatible local server (LM Studio)
instead of the Claude API, at no cost:

- `provider`: `{"base_url": "http://127.0.0.1:1234", "api_key": "lm-studio", "timeout_s": 3600}`;
- prices of zero for the local model;
- for the rewriter: `max_tokens` (e.g. 8000), `"thinking": "disabled"` in `models.rewriter`, and
  prompt `local-v2`, which asks for a plan line and one python block instead of JSON.

Rewriter prompts `v1` and `local-v1` were retired with the assetkit additions (30 Oct 2026): they
describe the old API, so the rewriter refuses them. Use `v3` or `local-v3` under a new experiment
id (`v2` and `local-v2` still run, for comparison with the runs made with them).

Rewriter prompts `v3` and `local-v3` (2 Nov 2026) are v2 plus two rules: the main front and entrance
go on the −Y (south) face, the one the game's first rotation shows; and nothing may be higher than
the brief's height limit (added the same day, before v3's first run). Built with v2, fronts often
faced north. `v3` is the default when a config names no rewriter prompt. Runs made before then may not re-render (`research.rerender`), because their `asset.py` uses
names or arguments that `assetkit` no longer has; their saved images still score as before.

**Concurrency.** LM Studio runs several requests to one loaded model at once (its `parallel`
setting, 4 by default; load with `{"context_length": 65536, "parallel": 4}`), batching them. Two
settings use it, and both default to 1 (one call at a time):

- an experiment config's `"concurrency": 3` runs that many loops at once, so one loop's Blender
  render overlaps another's model call. It only changes speed, so it may change when an
  experiment resumes;
- a judging config's `"concurrency": {"select": 4, "judge": 4}` sends that many selector or judge
  calls at once. Results are written in the order they finish.

Batched answers aren't bit-identical to one-at-a-time answers, which is far below the judges' own
noise. Set the values back to 1 to undo it.

See `configs/local-qwen-*.json` and `configs/judging/local-gemma.json`. Load **one model at a
time**: two 27B models at once crashed a 48 GB Mac. So the calibration report's `--selector` pass
and `research.score --stage select` run with the selector's model loaded, and everything else with
the judge's.

## Variants C and D

- **C** is B plus the previous run's render: the four views and the small copy on mid-grey,
  sent after the turn's text, with the scale paragraph. Only the latest run's images are sent.
  When the previous run didn't render, the turn says so and sends no image.
- **D** is C plus a critic call at the start of each iteration, on that render: the brief, the
  images and the scale paragraph only, answered with at most 5 notes on what to change, most
  important first, and no score. The notes go into the rewriter's turn, a `critic_notes` ledger
  event and the transcripts. **They never reach selection or scoring** (a test checks that
  `select.py`, `judge.py`, `score.py` and the calibration report never read them).

The system prompt is byte-identical across all four variants. A-prime and B still send their turn
as plain text. The critic is `models.critic` (default `claude-sonnet-5-5`), with `prompts.critic`
(default `v1`) and an optional `max_tokens` and `image_scale`; locally, use the rewriter's own
model, so only one model is loaded. Its sanity check on the calibration set:

```sh
python -m research.critic check research/configs/local-qwen-smoke-12.json
```

It writes `experiments/critic-check-<id>-<version>/report.md`: every render a person labelled as
failing something, with the critic's notes, for a spot-check that the top note names one of the
failures on at least 70% of them.

## Judging

The judge sees the brief, the images and the scale paragraph, never the source or the metrics.
Measured checks decide what they can first: a run that built nothing, framing when the harness
rejects the render, and plot limits.

```sh
# Agreement with the human labels (research/calibration/README.md), reusing saved judgements
python -m research.calibration.report --config research/configs/judging/local-gemma.json
# … plus the position-bias test and the selector's agreement
python -m research.calibration.report --config research/configs/judging/local-gemma.json --pairwise --selector
# Select and score an experiment's finished loops; resumable. One stage per loaded model:
python -m research.score experiments/<id> --config research/configs/judging/local-gemma.json --stage select
python -m research.score experiments/<id> --config research/configs/judging/local-gemma.json --stage judge
```

Runs rendered before the camera near-clip fix (29 Oct 2026) show large assets with their front cut
off. Re-render them first; scoring then uses the re-renders (`experiments/<id>/rerendered.json`):

```sh
BLENDER=scripts/blender-docker python -m research.rerender experiments/<id>
```

Pairwise verdicts in scoring come from the absolute ones (more criteria passed wins): the local
judge's own pairwise calls changed winner on about half the pairs when the order was swapped.
`--no-judge` on the calibration report never calls the judge, for a pass with only the
selector's model loaded.

The report goes to `experiments/calibration-<config id>-<prompt version>/report.md`. Scoring writes
`experiments/<id>/selections.jsonl` (with the selector's calls under `selection/`) and
`experiments/<id>/judgements/` (`absolute.jsonl`, `pairwise.jsonl`, the judge's ledger and
transcripts). Transcripts keep each image's SHA-256, not the image.

## Running the tests

```sh
conda activate paint-by-language-model
python -m pytest -q research/tests
BLENDER=scripts/blender-docker python -m pytest -q research/tests
```

The tests use a fake SDK and make no network calls.

Part 1's `python -m pytest` only collects `tests/`, so it needs none of this.
