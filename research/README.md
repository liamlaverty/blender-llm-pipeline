# research/

Part 2 of the autoresearch pipeline: measuring how well a language model writes asset files, and how
well a vision model judges the renders. The harness in `scripts/harness/` is driven from here as a
library. **Nothing under `scripts/` imports this package**, so the harness stays model-free.

## Layout

| Path | What it is |
| --- | --- |
| `briefs/<brief_id>.md` | The tasks: one object per file, with a checklist the judge grades |
| `briefs/_template.md` | The blank template, with the rule and examples for every field |
| `briefs/split.json` | Which briefs are held out from prompt tuning. Made once, by `split_briefs` |
| `seeds/stub.py` | The seed file every loop starts from: one 1 m box, default `CONFIG` |
| `briefs.py` | The brief parser and `check` command |
| `split_briefs.py` | Makes the training and held-out split |
| `tests/` | Research tests. No network calls |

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

## Splitting

Once all 20–30 briefs are written and `check` passes:

```sh
python -m research.split_briefs
```

A third of each tier is held out by a seeded random draw. Run it **once**, before any prompt is
tuned: held-out briefs are never used for tuning, and re-splitting later would leak them. It
refuses to replace `split.json` without `--force`. Briefs added after the split count as training.

## Running the tests

```sh
pip install -r research/requirements.txt   # only needed from Phase 9b on
python -m pytest -q research/tests
BLENDER=scripts/blender-docker python -m pytest -q research/tests
```

Part 1's `python -m pytest` only collects `tests/`, so it needs none of this.
