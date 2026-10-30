# Calibration set

About 40 renders, each labelled by a person on the judge's rubric. Phase 11 measures the judge
against these labels, and the judge may only rank variants once it agrees with them. Labels must
come from a person, **never from a model**, and must be made without seeing any judge output.

## Files

| File | Versioned | What it is |
| --- | --- | --- |
| `sources.json` | yes | Every render: its id, category, the brief it's judged against, and its source (an `asset` file to render, or an existing `run` directory). Edit this to change the set |
| `variants/*.py` | yes | Hand-made broken, text-trap and size-wrong assets |
| `build_set.py` | yes | Renders the assets, copies the runs, writes the manifest |
| `manifest.json` | yes | Written by `build_set.py`: per render, the image SHA-256s, the run it came from, the brief text, the rubric criteria and the scale paragraph |
| `set/<render-id>/` | **no** | The four views, `asset.py` and `result.json`. Rebuilt from the run directories the manifest names |
| `label.html`, `label.js` | yes | The labelling page |
| `labels.jsonl` | yes | Your labels, exported from the page |
| `labels.template.jsonl` | yes | One blank label, showing every field |
| `labels.example.jsonl` | yes | Two filled-in sample labels, marked `"example": true`. They never count |
| `labels.py` | yes | Checks `labels.jsonl` against the manifest and shows progress |

## Building the set

```sh
BLENDER=scripts/blender-docker python -m research.calibration.build_set
```

It renders each new `asset` entry into `runs/calibration/`, copies the four views into `set/`, and
checks each hand-made variant does what it's for (its `expect` in `sources.json`, e.g. the empty
one covers under 1% of the image). It's idempotent: an entry already in the manifest is never
re-rendered, and if `set/` loses its images they're re-copied from the run directory and their
hashes must still match. To replace a render, give it a **new id**; the builder refuses to change
what an existing id points at, so no label ends up describing a different image.

**Keep the run directories** the manifest names (`runs/…`), and once labelling starts, back up
`set/` somewhere outside the repo. The images aren't in git.

## Labelling

```sh
python -m http.server 8000   # from the repo root
```

Then open <http://localhost:8000/research/calibration/label.html>.

- Each render shows its four views on mid-grey, a copy at a quarter of the size (as it would
  appear in a game), the brief, and a Scale box: the brief's stated size beside the measured one. Click a view to enlarge it; use ← and → to
  move between renders.
- Renders appear in a fixed shuffled order, without their ids or categories, so you judge what
  you see rather than what a render was made to test.
- For each criterion, choose **pass**, **fail** or **unsure**. Untick **clear-cut** for a
  borderline case. Add a note when it helps.
- Progress is saved in the browser as you go. **Export labels.jsonl** downloads every render whose
  criteria all have a verdict; copy that file to `research/calibration/labels.jsonl`. **Import**
  loads a `labels.jsonl` back in, e.g. on another browser.
- To measure your own consistency, relabel a sample a week later under a second labeller name such
  as `owner-retest`. Both labels are kept and exported.

Check the file, and see how far you've got:

```sh
python -m research.calibration.labels
```

## What each verdict means

Every criterion is a yes/no question, and **pass means yes**. That includes the "must not include"
criteria: they ask whether the thing is *absent*, so a pass means it isn't there, **even when the
render is empty, all black or the wrong object**. Judge each criterion on its own: a render being
bad overall isn't a reason to fail one that is met.

| Verdict | When | Example |
| --- | --- | --- |
| **pass** | You can see that the criterion is met | "Must include: a bucket". A bucket hangs below the crank in at least one view |
| **fail** | You can see that it isn't met | "Must include: a bucket". There's no bucket in any view, or only a black blob you can't read as one |
| **unsure** | You can't tell from the images, or reasonable people would disagree | "Must include: a crank or winch". There's a bar between the posts, but nothing shows it turns |

"Unsure" is a valid answer; don't force a choice. Phase 11 leaves unsure labels out of the
agreement figure and reports how many there were.

**Clear-cut** (on by default) says the verdict is obvious. Untick it when you chose pass or fail
but could see someone choosing the other. Phase 11 reports agreement on clear-cut cases
separately, and that's where the 90% target applies.

The fixed criteria, asked of every render. All but "recognisable" are **judged as drawn**, even
when it's the wrong object: a well-made house submitted as a wind turbine fails "recognisable"
(and the turbine's "Must include" items), and can pass everything else.

| Criterion | Pass when |
| --- | --- |
| recognisable | It reads as the kind of thing the brief describes, in keeping with its description, without being told. A specialised subject passes when it looks like what the description says, even if a player wouldn't know its name (a tolbooth that reads as an old civic hall with a tower and spire). **Ignore text**: the word "WELL" spelled out in blocks doesn't make it a well. The only fixed criterion about whether it's the right object |
| structurally plausible | Nothing floats, and nothing passes through anything else in a way that looks wrong |
| proportions | Parts are sized plausibly against each other: a door against its wall, a lamp head against its post. **Not** the overall size, which is measured (below). A well-proportioned house 39 m tall passes |
| style | Cel-shaded and outlined as intended: outlines visible, colour bands readable, no parts turned solid black by being too thin |
| framing | The whole asset is in frame in every view, and big enough to see clearly |
| sprite readability | It's still clear what it is (as drawn) in the quarter-size copy |

Two things aren't labelled, because they're measured (`research/checks.py`):

- **within plot**: every part inside the brief's `Plot:`;
- **overall size**: the widest and tallest measurements within 2× of the brief's `Size:` line.
  Every asset frames itself, so size can't be judged from the images: a 40 m lamp and a 6 m lamp
  look the same. The result is in `manifest.json` as `size_check`, and variant B's rewriter gets it
  as feedback.

Parts the brief gives a size for ("a chimney about 1 m wide") are still labelled: judge them
against the measured whole in the Scale box. **Don't fail a part because the whole asset is the
wrong size**: a 40 m lamp's post still passes "a tall post at least 0.2 m thick". Overall size is
counted once, by the measured check. When you can't tell, choose **unsure** or untick clear-cut.

## Label format

One JSON object per line, one line per render and labeller:

```json
{"render_id": "text_trap-well_text_only", "labeller": "owner", "time": "2026-10-30T09:12:00Z",
 "criteria": [{"criterion": "must_include: a bucket", "verdict": "fail", "clear_cut": true, "note": "no bucket visible"}],
 "example": false}
```

`criteria` has exactly one entry per criterion in that render's `manifest.json` entry, keyed by
its `key`. The criteria come from the brief's text, so **finish editing a brief before labelling
its renders**. The builder warns when a brief changes after its renders were added.
