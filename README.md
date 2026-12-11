# Blender LLM Autoresearch Pipeline

An [autoresearch](https://github.com/karpathy/autoresearch)-inspired pipeline to produce 3d and 2d assets for videogames, using Blender and Local LLMs via LMStudio (or anything that conforms to the Anthropic API). The application currently produceds 2D-from-3D cel-shaded dimetric sprites for a City Builder type game (think a cartoon SimCity 2000). Though it'll do cel-shaded/dimetric just now, it can be adapted without too much effort to produce styles and themes for other games if you need.

Here's a petrol station produced from the pipeline:

![A cel-shaded petrol station rendered by Qwen/Gemma](README-sample-images/petrol-station.png "A petrol station, cel-shaded, rendered by the pipeline")

And here's a full dimetric city render of assets produced in the pipeline:

![A cel-shaded city rendered in monogame](README-sample-images/full-city-render.png "A full city rendered with the assets from the pipelin")

The pipeline is adaptable, and can do more than just buildings. Here's a dimetric Rook, themed after Scottish Baronial architecture.

![A cel-shaded city rendered in monogame](README-sample-images/baronial-rook-all-directions.png "A full city rendered with the assets from the pipelin")

And here's a city built entirely with chess pieces:

![Cel-shaded dimetric chess-piece city](README-sample-images/chess-city.png "A city rendered entirely with chess pieces")


AI was used in the production of the code and assets in this repository. This readme intro was human written, but you can reasonably assume that if you're looking at a code file, it was produced by a language model (a mix of varying tiers of Claude, GLM, and Kimi).

## Why'd I want this?

I'm building a small economy simulator in monogame. I wanted some cel-shaded dimetric sprites to represent buildings in the simulator, and I wanted those buildings to change over time, in the way a city like Edinburgh or Glasgow has, where economic wealth had a meaningful & visible impact on the city's architecture. I searched for some open-art that fits these requirements, but couldn't find any. I'm bad at designing in Blender, but I'm OK at programming Blender through the `bpy` python features.


## What's autoresearch?

[Autoresearch](https://github.com/karpathy/autoresearch) is the process by which an AI agent is given a realistic Machine Learning training setup, and is asked to make some code change to it. It runs the model training process for five minutes; checks if the model's loss has improved; and if so, incorporates the change into the code. This process is done in a loop over and over again. The idea is that you kick this off in the evening, go to bed, and wake up with a meaninfully improved model, alongside a nice log of all the improvements made by the machine.

Autoresearch works *really* well for machine learning tasks, where you've got narrowly defined measurable outcomes (like how closely your model predicts the validation data). You pull some lever in your code, and your model either improves or regresses on that metric, and you can usually see that phenomenon very early in the training run. 

Karpathy's concept is that you do not touch the python code implementing the training run. You adjust the prompts you pass to the language model, and have the language model pull the levers for you & make edits to a constrained python file; and then your system auto-incorporates objectively good outcomes.

## Challenges of autoresearch in 3d/2d asset generation

So, aesthetics are not as objective as loss functions in machine learning. That seems self-evident. But there's still a bunch of stuff that sits in a grey area between "absolutely objective" and "entirely subjective" metrics. And we can aim to improve on those things.

I've got some experience coding in Blender for 3d environments, and I know that you can pass Blender a python file describing a scene, and it'll faithfully reproduce the objects for you. See the gif below showing a python script building a couple of coloured blocks.

![Demo](README-sample-images/output.gif)

I know that language models, can write python files, and can do some reasoning in three dimensions (these traits are available even in smaller quantised models running on consumer hardware via LMStudio); and I know vision language models can inspect pictures, then provide feedback based on what they see. So all the components are there for me to do some research into "does autoresearch work for 3d-to-2d design tasks?".

I'm interested in how autoresearch can be applied to domains with less objectively measurable outcomes than ML. There are some parts of 3d modelling which can be objectively measured. For exmaple, in the image below, it's clear that some blocks have been generated out-of-bounds. This is a yes/no result which can be measured in Blender, or in this case, we can just see the misconfigured blocks by eye.

![out of bounds objects](README-sample-images/outside-bounds.png)

However there's lots of the 3d asset-generation pipeline which is less objectively measurable, for exmaple, "do the windows look like they're in the right place?" is a statement that can be partly measured in Blender, but needs a visual review to confirm. See below, Blender is able to describe "yes there are windows, and they're attached where the `bpy` script described them to be", but it can't trivially determine that the windows are attached to the building in sensible places (you can write scrits to do this to some extent, but they've been brittle whenever I've seen them). A visual inspection reveals that the windows are above the roof. Sub-optimal for interior lighting conditions, to say the least!

![bad windows](README-sample-images/bad-windows-preview.png)

Then we start getting into some really objective stuff like "does this building suit a Scottish high-victorian era town-center office?". That's strictly outside of Blender's capabilities, but it's within the capabilities of a contemporary Vision Language Model (VLM). So we might be able to give a Blender pipeline some superpowers with a little help from a VLM. Below is a high-victorian era baronial style office block produced through the pipeline.

![high victorian era office building](README-sample-images/high-victorian-era-office-building.png)

It looks... I guess not bad, if you squint? I could imagine it in the distant background of a cartoon about Edinburgh.

It's important to note that, I'm not looking to test the very subjective "does this brutalist building look pretty or ugly?" type questions. I don't have much faith in the aesthetic taste of a Vision Language Model, particualrly one running locally on my Mac.  In this research, I'm wanting to fill the gap at "subjectively objective" questions. 

![brutalist block of flats](README-sample-images/brutalist-block.png)

I also don't really need these models to be extremely high quality. I'm willing to take something that's usable as a proof-of-concept in my simulator. Then if that software ever becomes something worth paying for, I can pay some artists to do a better job. So "recognisably a building" is really my bar for success here, and that's probably low enough that a mid-tier VLM running on my Mac can achieve.

## Benchmark

Before doing this research, I tried the apporach of asking a local model in LMStudio for a python script to meet a defined requirement. The model was passed a short-but-detailed brief for a semi-detatched council house building in the UK, rendered in a cel-shaded "toon" style. I copy/pasted the output into Blender's scripting engine, and the result wasn't great.

![alt text](README-sample-images/local-model-test.png)

Turns out the model made a python error near the start of the script, meaning it whirred for a while, and created a lot of code that didn't generate a very good model. I corrected its syntax and `bpy` errors (which in fairness to the model, are very easy to make), and the rest of the script produced a model that looked like this:

![alt text](README-sample-images/local-model-corrected-test.png)

To be honest, much better than I'd expected (even if the windows are a bit low down). But I onlt got to this point after a fair bit of debugging & editing. So, that process returns some "okay" looking assets, but it's cumbersome, and error-prone. 

As another benchmark to see where the frontier models are at, I gave `Claude Opus 5.5/Extra effort` the same brief. It took close to thirty minutes, and cost $2.50 in API usage, but it did produce this quite good asset. It does look a bit uncanny-valley, but Opus is clearly a competent model when it comes to building `bpy` scripts and 3d reasoning. 

![Claude Opus 5.5 attempt shows a well rendered council house](./README-sample-images/claude-opus-attempt.png)

There's obviously a cost trade-off here, I want a bunch of 2d renders from 3d models produced, and I'm not concerned about them looking quite so detailed, so I can probably produce some kind of pipeline that runs at a near-free marginal cost on my solar-powered laptop. 

And that pipeline is this repository.

## How does it work?

Someone (ideally a human) produces a research brief for an asset which conforms to `research/briefs/_template.md`. The file should contain a simple description of the asset, an outline of its size, colours, etc, and a set of requirements which should be evaluatable with yes/no responses.

Inside of `scripts/assetkit`, we've got a bunch of predefined blender functions to help the lanuage model do common tasks like rotation; placing one object on another; create primative shapes like boxes; and so on. Then there's also a few built-environment specific helpers to assist language models with awkward stuff like overhanging roofs too, which they really struggle to reason about & model in 3d space. 

That brief, and a subset of assetkit functions are sent to a language model running inside LMStudio (I've been using `Qwen3.8-27b` and `Gemma-4-26b`). The model is asked to produce a python script which will describe the 3d shape in a way that conforms to blender's `bpy` subset of python. 

There's a Blender container defined in `scripts/blender-docker`. An instance of this machine is instantiated in docker, and the python file is executed in that Blender container's `bpy` environment. Blender then takes four renders of the model from each cardinal direction (N/E/S/W). The model, assets, and renders are exported back to the host machine, and the container is deleted. The pipeline does some housekeeping at this point, making sure the container closed as expected, and recording everything that happened into the experiment ledger.

The assets are then parsed using `research/check.py`, which is a set of checks to confirm the objective stuff was done. This includes verifying the model is within the plot outlined in the brief, and checking if the model is shorter than the simulation's expected maximum height. 

The results of the check are passed back into the language model, and it's asked to modify the python file accordingly, which is then re-rendered, re-checked and re-submitted to this loop. During research & development, I had this loop run three times, but that iteration count is now bumped up to fifteen (configurable per run).

Once all iterations are complete in a rep, the three most recent generated assets are passed into a judge model. The judge reads the original brief, and compares it to each of the rendered assets. The brief included a bunch of "yes/no" answerable statements like "must include three windows on each of the two floors". These "yes/no" statements help the model reduce its reasoning cost (they're running on my home machine, so I've not got massive reasoning budget here). The judge scores the asset, and selects a best result from the three. The full three iteration cycle is then re-run in a new repetition, so there's multiple groups to be chosen from.

All six asset sets are then staged for human approval. There's a review site (screenshot below) which allows me to look through all of the generated assets and see which is closest to the brief, and best suited to the simulation. 

![review site example showing the steel house](README-sample-images/review-site.png)

I've so far done batches of 20-30 assets, so there's a bunch of stuff to look through and approve here. Once the set of 30 approved images is chosen, there's an export step run, which produces a series of 2d dimetric sprites to be loaded into the simulation (which is a monogame in a private repo elsewhere). Generated assets and sizes are previewed below:

![The steel house ready for import into a monogame](README-sample-images/steel-house-preview.png)


**A note on security**

Having the models produce python code, and then executing it in blender is a bit risky, so the repository also contains a `scripts/harness/contract.py`, which attempts to block code that looks like it's trying to escape Blender (like filesystem walks). That code isn't perfect, it's just there to be a low-cost defense against a model anihalating the host by accident. I'm pretty sure something like Mythos/Astra would be able to craft an exploit for this harness if it were asked to. I also run this app in a containerised setup, so the parts that execute python are inside of a disposable host machine. Ideally will move it into `openshell` if I do any further research here.

**Running with Claude instead**

An experiment can send its model calls to Claude Sonnet instead of LM Studio. Each call runs as a `claude -p` agent in its own locked-down Docker container, which can reach only Anthropic's API and write only its own output folder. 

## Results

So, obviously they all look like they're gen-AI produced assets. Windows are all over the place, and 


---

## Running the pipeline end-to-end

- **[human] Write the briefs:** follow `research/briefs/_template.md`, putting one `.md` per object in a set folder under `research/briefs/<set>/`, with a `_set.json` holding the game rules.
- **Check the briefs:** `python -m research.briefs check research/briefs/<set>`.
- **[human] Queue:** add a config to `research/configs/` (copy a `local-gemma-scotcity-*` one and change `id` and `brief_dir`).
- **Build:** `research.experiment run <config> --rewriter research.rewriter:make`. LLM writes an asset file which is rendered by Blender in Docker. Runs two reps of three iterations for each brief. 
- **Select:** `research.score experiments/<id> --config
  research/configs/judging/local-gemma-select-qwen-judge.json --stage select`. LLM picks the best accepted run per loop.
- **Judge:** `research.score experiments/<id> --config
  research/configs/judging/local-gemma-select-qwen-judge.json --stage judge`. LLM gives pass/fail verdicts per brief item plus 6 fixed criteria.
- **Prepare the review:** `research.export.candidates experiments/<id> --set <name>` & `research.export.stage`. Prepares assets for review
- **[human] Review:** `python -m http.server 8000` to serve the review site, open
  `research/export/review.html?set=<name>`, approve or reject each brief with notes, then export `approvals-<name>.jsonl` into `export/staging/<name>/`.
- **Pack:** `research.export.pack --set <name> --approvals export/staging/<name>/approvals-<name>.jsonl --version <date-name>`. This writes `export/<version>/` (sprites, `model.glb`, `manifest.json`); the format is in [research/export/PACK.md](research/export/PACK.md).
- **[human] Copy to monogame:** copy `export/<version>/` into the MonoGame project.
- **[human] Improve:** turn review notes into brief fixes, re-runs of near misses, or prompt and assetkit changes, each as a new version.

---

## Requirements

- **Docker Desktop**, with the pinned **Blender 5.2.3** image built (see
  [Running in Docker](#running-in-docker)). Every render runs in it: the harness, the export, the
  tests. A Blender installed on the Mac isn't used.
- **Python 3.9+ on the host** with `pytest`, `numpy` and `Pillow` — only needed to run the tests.
  The harness and asset files use Blender's bundled Python and need nothing installed.

Check the version:

```sh
scripts/blender-docker --version
```

---

## Rendering an asset

Each asset is one Python file in [workspace/](workspace/) that describes only *what the thing is*
(see [Writing an asset](#writing-an-asset)). The harness does everything else: camera, lights,
render settings, outlines, the four views, the contact sheet and the `.blend`.

Render one with the launcher. It runs in your normal Python, starts a fresh headless Blender, and
writes everything into a new run directory under `runs/`:

```sh
python scripts/harness/runner.py --asset workspace/toon_house.py --quality fast
# ok  5.26s  coverage=0.2657 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/20261028T150149Z-000
```

It takes `--quality`, `--samples`, `--projection`, `--azimuth-offset` and `--auto-frame` (below), plus `--runs-root` to put runs
somewhere other than `runs/`. It renders in the container (`scripts/blender-docker`); `BLENDER`
overrides the binary, for experiments only. The exit code is 0 when the run's status is `ok`, otherwise 1, and the
traceback is printed.

The launcher applies Blender's flags itself and runs the harness entrypoint inside Blender. You can
also call that entrypoint directly, which is what the launcher does underneath. The `--` separator
is required: Blender consumes everything before it, and the harness parses everything after it.

```sh
scripts/blender-docker \
  --background --factory-startup \
  --python scripts/harness/run_asset.py -- --asset workspace/toon_house.py --out "$TMPDIR/try"
```

Flag-by-flag:

| Flag | Why |
| --- | --- |
| `--background` | Run headless, no window |
| `--factory-startup` | Ignore local preferences so renders are reproducible |
| `--python scripts/harness/run_asset.py` | The harness entrypoint, the same for every asset |
| `-- <args>` | Arguments for the harness |

Called directly, there is no `blender.log` (only the launcher can capture Blender's own output), and
`--out` must not already hold a `result.json`.

### The assets

| Asset file | Produces |
| --- | --- |
| [workspace/toon_cube.py](workspace/toon_cube.py) | Cube with a different colour per face |
| [workspace/toon_house.py](workspace/toon_house.py) | Cartoon house: gable roof, door, windows, chimney, grass, gravel path, picket fence |

### Harness arguments

| Argument | Default | Meaning |
| --- | --- | --- |
| `--asset` | *(required)* | Path to the asset file |
| `--out` | *(required, `run_asset.py` only)* | Run directory to write into. Refused if it already holds a `result.json` |
| `--projection` | `dimetric` | `dimetric` (2:1, ~26.57° elevation), `isometric` (true 35.26°), or `perspective` |
| `--quality` | `final` | `fast` (16 samples) for iterating, `final` (128) for results worth keeping. Only the sample count differs, with the same seed and resolution, so a fast render is a faithful preview |
| `--samples` | *(from `--quality`)* | Exact Cycles sample count, overriding `--quality` |
| `--azimuth-offset` | `45` | Degrees added to each cardinal angle. `0` looks straight down an axis and shows only two faces; `45` gives the three-quarter view |
| `--auto-frame` | off | Frame from the asset's measured size (the framing rule, `framing.frame_for_bounds`), not its `CONFIG` `ortho_scale` and `focus_height`. `result.json` records the frame used, and the asset's own under `config.requested`. Research experiments always use it |

Outline width and framing are not flags. They belong to the asset, in its `CONFIG`.

Examples:

```sh
# Fast preview
python scripts/harness/runner.py --asset workspace/toon_house.py --samples 16

# True isometric
python scripts/harness/runner.py --asset workspace/toon_cube.py --projection isometric

# Flat-on cardinal views instead of three-quarter
python scripts/harness/runner.py --asset workspace/toon_house.py --azimuth-offset 0
```

---

## Writing an asset

An asset file is one Python module: a docstring, `from assetkit import …`, an optional `CONFIG`,
a `PALETTE` and a `build(palette)` function. **The rules are in
[docs/asset-rules.md](docs/asset-rules.md)**, with the `assetkit` API and an example. Its
`assetkit` reference is generated from the docstrings: after changing `assetkit`, run
`python tools/gen_asset_rules.py --write docs/asset-rules.md`. They are
the whole contract, written so they can be pasted into a prompt as they are. The harness enforces
every one, and reports a violation in the run's `result.json` with its line number.

The source guard catches accidents, not determined misuse. Real isolation comes from running Blender
in the container (see [Running in Docker](#running-in-docker)): no network, a read-only filesystem,
and only the repo and temp directory visible.

---

## Output

Every render gets its own directory, and nothing changes it once `result.json` is written. `runs/`
is git-ignored and grows with every render; delete old runs whenever you like.

```
runs/toon-house/20261028T150149Z-000/      UTC start time, then a counter for same-second runs
  asset.py                       byte-exact copy of the source that was rendered
  looking-north/dimetric.png     camera south of the subject, pointing north
  looking-east/dimetric.png
  looking-south/dimetric.png
  looking-west/dimetric.png
  all-directions.png             2x2 contact sheet
  asset.blend                    the rendered scene
  asset.glb                      the asset's meshes and flat colours as glTF (+Y up, -Z north, metres)
  result.json                    what happened (below)
  blender.log                    Blender's full stdout and stderr
```

`result.json` is written even when the run fails. Every field is always present, and is `null` when
unknown. Paths are relative to the run directory.

`asset.glb` (`scripts/harness/glb.py`) holds only the objects `build()` made, each material a plain
colour named after its `PALETTE` key. It's written after the blend, and a failure to write it
leaves the run `ok`, with `model` null and the reason in `model_error`. Runs from before it existed
get one from their blend with `research.export.backfill_glb`.

```json
{
  "status": "ok",
  "asset": "toon-house",
  "iteration": null,
  "duration_s": 4.59,
  "traceback": null,
  "blender_version": "5.2.3 LTS",
  "render": { "quality": "fast", "projection": "dimetric", "samples": 16, "azimuth_offset": 45.0 },
  "config": { "ortho_scale": 11.8, "focus_height": 1.95, "line_thickness": 3.0 },
  "outputs": { "sheet": "all-directions.png", "views": ["looking-north/dimetric.png", "..."], "blend": "asset.blend",
               "model": "asset.glb", "model_exporter": "5.2.41", "model_error": null },
  "metrics": { "alpha_coverage": 0.2657, "object_count": 62, "polygon_count": 412, "bbox": [6.7, 6.7, 3.9],
               "bounds": [[-3.35, -3.35, 0.0], [3.35, 3.35, 3.9]], "clipped": false }
}
```

| `status` | Meaning |
| --- | --- |
| `ok` | Rendered |
| `contract_error` | The file failed to load or broke the contract. `config`, `outputs` and `metrics` are `null` |
| `build_error` | `build()` raised, tried to exit, or created more than 250,000 polygons |
| `render_error` | Anything after `build()` failed, or Blender died without reporting |
| `timeout` | Reserved for the loop driver (Phase 6) |

`traceback` is the verbatim Python traceback whenever the status isn't `ok`. The metrics are cheap
checks for degenerate results:
- `alpha_coverage` is the fraction of non-transparent pixels in the contact sheet. Near 0 means
  nothing is in frame; near 1 means the asset overflows it.
- `object_count` is the number of objects `build()` created, and `polygon_count` their total faces.
- `bbox` is their combined size in metres, and `bounds` the same box as `[min_xyz, max_xyz]` in
  world space, so you can see where the asset stands. Both are `null` if there are no objects.
- `clipped` is true when any view has a non-transparent pixel on its outermost row or column: the
  asset runs off the edge of the frame. Coverage alone misses this. `null` when nothing rendered.

Notes on conventions:

- **+Y is north.** Directory names describe where the camera *points*, not where it sits.
- PNGs are RGBA with a **transparent background** (`film_transparent`), ready to drop into a game.
- Blender's own `.blend1` backup is disabled; run directories already keep the history.

---

## Running the loop

[scripts/harness/loop.py](scripts/harness/loop.py) repeats *rewrite → render → read the result*. It
starts a fresh Blender process for every iteration:

```sh
python scripts/harness/loop.py --asset toon-house --iterations 10
# [1/10] ok  5.26s  coverage=0.2657 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/…-000
# [final] ok  17.1s  coverage=0.2666 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/…-001
# toon-house: 1 iteration(s), stopped on accepted (1 ok)
# accepted: iteration 1  runs/toon-house/…-000
# final: ok  runs/toon-house/…-001
# published: assets/toon-house
```

Each iteration hands the current `workspace/<asset>.py`, and the previous iteration, to a
**rewriter**. The rewriter returns new source, which is written back over the workspace file and
rendered into a new run directory. The loop stops at the first of:
- the first **accepted** run: status `ok`, `0.05 < alpha_coverage < 0.9`, and not `clipped`;
- **`--max-failures`** runs in a row that didn't render;
- the end of the **iteration budget**.

Iterations render at the `fast` preset. The accepted run's exact source is then re-rendered once
at the `final` preset into a run of its own. If that render is accepted too, it is **published**:
- it's copied into `assets/<asset>/`, minus `blender.log`;
- a `published.json` is added, naming the run it came from;
- republishing removes only the files the previous publish wrote, so anything else you keep in that
  folder is left alone.

The exit code is 0 when a run was accepted and published (or `--no-publish` was given), otherwise 1.

| Argument | Default | Meaning |
| --- | --- | --- |
| `--asset` | *(required)* | `toon-house`, `toon_house` or a path to the asset file |
| `--iterations` | *(required)* | Iteration budget |
| `--samples` | `16` (`fast`) | Cycles samples per iteration |
| `--timeout` | `300` | Seconds per iteration render before Blender is killed and the run recorded as `timeout` |
| `--final-samples` | `128` (`final`) | Samples for the final re-render |
| `--final-timeout` | `900` | Seconds allowed for the final re-render |
| `--no-final` | off | Publish the winning fast render as it is |
| `--max-failures` | `3` | Stop after this many failed renders in a row |
| `--keep-going` | off | Use the whole budget; the latest accepted run wins |
| `--rewriter` | `noop` | `noop`, or `package.module:callable` |
| `--rewriter-config` | — | A JSON file; `--rewriter` then names a factory, called with the parsed config, that returns the rewriter |
| `--runs-root`, `--assets-root` | `runs/`, `assets/` | Where run directories and published assets go |
| `--no-publish` | off | Don't copy the winner into `assets/` |

**The rewriter** is the one place a language model (or anything else) plugs in. It's any callable
`rewrite(source, previous) -> str`:
- `previous` is `None` on the first iteration. After that it's the last iteration's
  `(index, run_dir, result)`, so a rewriter can read the traceback, the metrics and the renders
  themselves.
- Returning `None` keeps the source unchanged.
- The built-in `noop` rewriter never changes anything, which is useful for re-rendering. Nothing in
  `scripts/harness/` imports a model client or touches the network, and a test enforces that.

Called as a library, `run_loop` takes two more hooks, used by the experiments in `research/`:
- `observe(iteration)` is called after each iteration's result is read. It, or the rewriter, may
  raise `StopLoop(reason)` to end the loop at once; `reason` becomes the stop reason, and nothing is
  published.
- `select_winner(history)` picks the run to publish. The default is the latest accepted run.
- `max_consecutive_failures=None` turns off the stop on failed renders.

Before rendering generated code, `contract.check_static(source)` runs the same checks as the
runtime contract (the source guard, `PALETTE`, `CONFIG`, `build`'s signature) from the syntax tree
alone, **without importing or executing the file**, so it's safe on the host. Values it can't know
without running the file are skipped and named in its return value; the container still checks
them.

> **The loop overwrites `workspace/<asset>.py`.** An interrupted loop leaves the last attempt
> there. Every attempt's exact source is still in its run directory as `asset.py`.

---

## Opening a result in the Blender GUI

Open the `.blend`, then:

1. <kbd>Numpad 0</kbd> — look through the saved dimetric camera.
2. <kbd>F12</kbd> — render. This is the **only** way to see the Freestyle outlines; they are a
   render-time pass and never appear in the viewport.

For viewport shading, press <kbd>Z</kbd> → **Rendered** (or the rightmost sphere icon, top-right of
the viewport). Do not use **Material Preview**: it runs EEVEE, and the Toon BSDF is Cycles-only, so
materials fall back to grey.

---

## Code layout

```
workspace/            asset files: CONFIG, PALETTE, build(palette). The only files meant to be rewritten
scripts/
  assetkit/           the only API an asset file may import (angles in degrees)
    __init__.py       the shapes, copies and layout helpers; bpy is imported inside functions only
    _meshgen.py       pure-Python mesh generators behind them, tested on the host
  harness/            loads, validates and renders any asset file
    loop.py           the rewrite → render → inspect loop, stop conditions, publishing
    runner.py         host-side launcher: allocates a run dir, runs Blender, captures blender.log
    run_asset.py      Blender entrypoint: --asset <file> --out <run dir>; always writes result.json
    contract.py       source guard (check_source), load_asset, validate, CONFIG_SCHEMA
    pipeline.py       clear → materials → build() → focus → camera → lights → render → sheet → blend → GLB
    glb.py            the asset as asset.glb: its built objects, materials as flat colours
    glb_backfill.py   Blender entrypoint: asset.glb for older runs, from their saved blends
    metrics.py        alpha_coverage, edge_contact (clipped), scene_extent (object count, bbox, bounds)
    framing.py        the framing rule: suggested ortho_scale and focus_height for a W × D × H asset; no bpy
    runs.py           run-dir naming and result.json; no bpy, so shared by host and Blender
    settings.py       quality presets, polygon ceiling and timeouts, with the timings behind them
  common/             render internals behind the harness and assetkit
    camera.py         PROJECTIONS, CARDINAL_VIEWS, add_camera, aim_camera
    cli.py            script_argv (handles the "--" split)
    imaging.py        load_pixels, stitch_grid (numpy, via Blender image datablocks)
    materials.py      make_toon_material
    paths.py          REPO_ROOT, ASSETS_DIR, RUNS_DIR
    render.py         configure_render, enable_outlines, render_cardinal_views, save_blend
    scene.py          clear_scene, add_lights, set_ambient
  blender-docker      runs Blender in the pinned container (see Running in Docker)
  claude-sandbox/     runs model calls as sandboxed `claude -p` agents (see SANDBOX.md)
docker/blender/       Dockerfile for that container
tools/
  gen_asset_rules.py  writes the assetkit reference in docs/asset-rules.md from the docstrings (--check)
tests/                pytest suite, fixtures and per-environment visual baselines
runs/                 one directory per render (git-ignored)
```

`runner.py` and `run_asset.py` put `scripts/` on `sys.path`, so `harness`, `common` and `assetkit`
resolve both in the host Python and via `blender --python`. Asset files are loaded by path and their directory is never added to
`sys.path`.

### How the rendering works

- **Engine is Cycles on CPU.** EEVEE cannot render the Toon BSDF.
- **Cel shading** comes from a Toon BSDF per material with `Smooth = 0`, giving a hard terminator
  between lit and shadow bands.
- **Outlines** come from Freestyle (silhouette + border + crease). The crease angle is `135°`
  because Freestyle treats an edge as a crease when the angle between its faces is *below* the
  threshold — a 90° cube corner needs a threshold above 90 to be detected.
- **Lights are parented to a pivot** that rotates with the camera, so all four directions are lit
  identically. A white world at low strength fills the unlit faces.
- Thin geometry disappears under thick outlines. If something renders solid black, it is narrower
  than roughly twice `CONFIG["line_thickness"]` in screen pixels; make it wider or reduce the thickness.

---

## Tests

```sh
python -m pytest
```

The suite renders every `workspace/` asset through the harness at `--samples 8` into temporary
directories, so `assets/` and `runs/` are never touched. It asserts each asset exits cleanly, writes
four cardinal PNGs plus its contact sheet and `.blend`, and leaves no `.blend1` behind. It also
covers:
- the contract and the `assetkit` surface: every `_meshgen` shape closed and outward-facing, the
  reference in `docs/asset-rules.md` current (`python tools/gen_asset_rules.py --check
  docs/asset-rules.md`), and every `assetkit` function run inside Blender
  (`tests/blender_smoke_assetkit.py`)
- run directories: naming, immutability, `result.json` and metrics
- how broken assets are recorded, using the fixtures in `tests/fixtures/`
- the loop: stop conditions, timeouts, the final re-render and publishing
- the guardrails: one test per source-guard rule, `CONFIG` checks, and the polygon ceiling

If Blender is not at the default macOS path, point the suite at it:

```sh
BLENDER=/path/to/blender python -m pytest
```

### Visual regression

[tests/test_visual_regression.py](tests/test_visual_regression.py) compares fresh renders against a
recorded baseline in `tests/references/<set>/`, failing if the mean per-channel difference exceeds
`1.0/255`. Cycles is near-deterministic for a fixed seed: identical runs differ by at most a
few pixels at 1/255, so anything above the threshold is a genuine change.

The baseline is **not** in version control (`.gitignore` excludes `*.png`) and is only valid for the
same Blender build on the same machine. Record it once before making changes:

```sh
python tests/capture_references.py              # all assets
python tests/capture_references.py toon-house   # just one
```

Without it the regression tests skip rather than fail. Re-run the capture whenever a visual change
is intentional.

There is one baseline set, `docker-linux-amd64`, because every render runs in the Docker image.
Override it with `BLENDER_REFERENCE_SET=<name>`.

---

## Running in Docker

The pinned Blender 5.2.3 (5.2 LTS) runs headless in a container, with no network access and as your
own user. It's the only Blender the pipeline uses (`scripts/harness/settings.py` `BLENDER_VERSION`).
Blender publishes no Linux arm64 build for 5.2.x, so on Apple Silicon the image is
`linux/amd64` and needs Docker Desktop's Rosetta emulation. QEMU is far too slow, and Blender hangs
under it.

One-off setup:

1. Docker Desktop → **Settings → General**: select the **Apple Virtualization framework** and turn
   on **Use Rosetta for x86_64/amd64 emulation on Apple Silicon**.
2. Build the image (about a minute; it downloads and checksum-verifies Blender):

   ```sh
   docker build --platform linux/amd64 -t blender-llm-pipeline/blender:5.2.3 docker/blender
   docker run --rm --platform linux/amd64 blender-llm-pipeline/blender:5.2.3 --version
   ```

   The 3.6.5 image is kept for finishing or reproducing older runs:
   `BLENDER_DOCKER_IMAGE=blender-llm-pipeline/blender:3.6.5 scripts/blender-docker …`. An experiment
   refuses to mix Blender versions across its runs (`--allow-mixed-blender` overrides).

[scripts/blender-docker](scripts/blender-docker) is a drop-in replacement for the Blender binary.
It takes the same arguments and returns the same exit code and output. It mounts the repo and your
temp directory at their host paths, so absolute paths need no translating:

```sh
# Tests, against tests/references/docker-linux-amd64/
python -m pytest
python tests/capture_references.py   # record that baseline

# A render into runs/
python scripts/harness/runner.py --asset workspace/toon_house.py
```

Only the repo and `$TMPDIR` are visible inside the container, and its root filesystem is read-only.
Run directories must be under one of them (`runs/` is); anything else fails with "Read-only file system" rather than
silently disappearing with the container.
