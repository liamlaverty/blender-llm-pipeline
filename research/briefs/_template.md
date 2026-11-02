<!--
READ THIS FIRST. This file is the whole guide to writing a brief: the fields below, each with its
rules and examples, then "How a brief is used", then "Brief sets". Nothing else is needed.

A brief describes one object for a game: a building, a prop, a structure. A language model reads
it and writes a Blender script to build the object, from simple shapes in flat colours. The
object is rendered from four sides as a cel-shaded, outlined sprite. Another model, the judge,
grades the renders against the brief, item by item, and some things are measured instead of
judged. The model gets a few tries; the best try is kept, and a person approves what ships.

So write the brief as a clear, checkable description of what the object looks like: what it is,
how big it is, and the parts someone would look for in a picture of it.
-->
# Title goes here
<!--
TITLE (required): the first line, `# ` then a short name for the object.
  Good: `# Water well`
  Bad:  `# A really nice well asset, please` (that's a request, not a name)

FILE NAME: snake_case, e.g. water_well.md. It becomes the loop's asset file name.
Copy this file to a new name; files starting with `_` are not treated as briefs.
Comments like this one are ignored by the parser, so you can keep or delete them.
Check a brief, or a whole directory of them, with `python -m research.briefs check <path>`.
-->
Tier: easy
<!--
TIER (required): straight after the title. One of: easy, medium, hard, stress.
  easy    boxes and simple named shapes (crate, signpost, bench, a plain two-storey house)
  medium  mixed shapes, composition, framing (well, lamp post, cart, tree)
  hard    multi-part structure, custom outlines or polygons, symmetry, scale (windmill, gatehouse, bridge)
  stress  organic shapes assetkit handles badly (rock outcrop, dragon statue)
The tier is never shown to the model or the judge.
-->

One or two sentences describing the object and where it would be used.
<!--
DESCRIPTION (required): one or more paragraphs, before `Size:`. Describe the object, never the code.
  Good: "A stone well with a wooden roof frame, a crank and a bucket, for a village scene."
  Bad:  "Use add_cylinder for the wall and rotate the beam 90 degrees." (that's code)
-->

Size: about 1 m across, 1 m tall.
<!--
SIZE (required): one line, with at least one number and a unit (mm, cm, m). Give a width ("across",
"wide", "long" or "deep") and a height ("tall", or "to the top of …"): the overall size is measured
from each run and checked against them, within 2× either way. A set can measure the height only
(see BRIEF SETS below), for briefs whose asset includes its own ground tile.
  Good: `Size: about 2 m across, 3 m tall.`
  Good: `Size: a 16 m × 16 m ground tile, 0.2 m thick with its base at ground level; the house about 11 m wide, 9 m deep, 7 m tall.`
  Bad:  `Size: medium-sized.` (no number, so nothing can be measured)
-->

Plot: 16 m × 16 m
<!--
PLOT (optional): one line straight after `Size:`. The ground area the asset must stay inside,
centred on the origin: the first size runs east–west (X), the second north–south (Y). It is
measured from every run, not judged by eye, and **a run with any part outside its plot, or below
the ground, is rejected**: it can't be selected, and the search policy goes back to the last run
that fitted. The rewriter is told so, and is told which edge it overflowed.
  Good: `Plot: 16 m × 16 m`, `Plot: 32 m x 16 m`
  Bad:  `Plot: a medium plot` (no sizes)
Delete the line if the asset has no plot. An item under "Must not include" that says
`any part outside the 16 m × 16 m plot` (or `square`, `strip` or `tile`) is measured the same way;
repeating the `Plot:` line there is harmless, but the `Plot:` line is what the rewriter sees first.
-->

Must include:
- first visible part
- second visible part
<!--
MUST INCLUDE (required): 2–8 bullet points, each starting `- `.
Each item becomes one pass/fail criterion for the judge, so it must be atomic and visible in the
renders on its own.
  Good: `- a bucket`, `- two upright posts and a pitched roof`
  Bad:  `- looks rustic and well built` (vague: two judges would disagree)
  Bad:  `- a bucket, a rope, a crank and a roof` (four criteria in one: split it)
A long item may continue on an indented next line.
Make each part big enough to see. A part thinner than about two outline widths renders as a solid
black line: in research renders that's about 0.05 m on a 3 m asset and 1 m on a 100 m one (the
frame follows the asset's size); in the game it's about 0.5 m at the middle zoom. Give sizes
("at least 1.5 m across") for parts that must stay visible.
-->

Must not include:
- something that would be a cheap way to fill the frame
<!--
MUST NOT INCLUDE (optional): 0–4 bullet points. Use it to rule out shortcuts, or parts that don't
belong, such as text spelled out in geometry. Delete the heading if you have none.
  Good: `- text, letters or logos made from geometry`
  Good: `- a ground plane, pavement or road` (for a free-standing object; a game set's briefs build
        their own ground tile, so they ask for it under "Must include" instead)
  Bad:  `- anything ugly`
-->

<!--
HOW A BRIEF IS USED

What gets judged. Every brief is graded on:
  - each "Must include" item: is it clearly visible?
  - each "Must not include" item: is it absent? (Nothing built at all counts as absent.)
  - six criteria that every brief gets automatically, so don't repeat them as items:
      recognisable           does it read as the kind of thing described, without being told?
                             A specialised subject passes if it looks like its description (a
                             tolbooth that reads as an old civic hall with a tower and spire),
                             even if a player wouldn't know the name. This is the only check on
                             whether it's the right object.
      structurally plausible nothing floating, nothing passing through anything else
      proportions            parts sized sensibly against each other (a door against its wall)
      style                  cel-shaded with visible outlines; no parts so thin they turn black
      framing                the whole object in view and big enough to see
      sprite readability     still clear what it is at the size it appears in the game
  Everything except "recognisable" is judged on the object as drawn, even if it's the wrong
  object, so make the "Must include" items about this object's own parts.

What's measured, not judged. The overall size (against `Size:`, within 2× either way) and the
plot (any part outside it is a rejected run) are measured from the model's output. Framing is
set automatically from the object's size. Don't ask the judge to check sizes by eye: give sizes
in `Size:` and `Plot:`, and use sizes in items only to keep parts big enough to see.

What can and can't be built. The model builds from boxes, cylinders, cones, spheres, rings,
beams, pitched roofs, arches, extruded outlines (flat shapes such as signs, gables and pickets),
turned profiles (barrels, columns) and lumpy rocks, each in one flat colour, and it can copy,
mirror and arrange parts in rows and circles. So a brief can't usefully ask for:
  - textures or surface patterns: visible brickwork, masonry joints, wood grain, roof tiles
    (ask for a colour, or for bands, sills and lintels as separate parts);
  - see-through glass, reflections, glowing lights or smoke;
  - anything that moves (turning blades, opening doors): the sprite is a still picture;
  - wires, ropes, railings or detail thinner than the size limits above;
  - text, letters, numbers or logos: they're ruled out, and the judge ignores them anyway
    (ask for "a blank sign panel", "a clock face with hands", never the words or numerals).

How the judge reads the images. It sees the four views on mid-grey and the small game-size copy.
  - Two parts count as different colours only if a player would see the difference at a glance,
    so when a brief asks for a contrast, name colours that really contrast (red brick and grey
    slate, not two greys).
  - A part shown only as a black outline with no colour inside is too thin to count.
  - It judges what is visible: a part hidden in every view, or inside the object, fails.

Checklist before you finish:
  - the description says what the object is and where it's used, with no code;
  - `Size:` gives a width and a height; `Plot:` (if any) leaves room around the object;
  - each "Must include" item is one visible thing, big enough to see, and none of them repeats
    a fixed criterion or asks for something that can't be built;
  - each "Must not include" item is something the model might plausibly add, stated plainly;
  - `python -m research.briefs check <file or directory>` passes.
-->

<!--
BRIEF SETS

A subdirectory of research/briefs/, such as edinburgh-briefs/ or small-town-briefs/, is a set of
its own. An experiment runs one set through its config's `brief_dir`, and only that set's briefs.

A set may have a `_set.json` of rules that apply to every brief in it. A brief that breaks one is
an error in `check`, and can't be run:

  tile_m         the plot must be square and a whole number of tiles of this size;
                 `check` reports each brief's footprint as n × n tiles
  max_height_m   the height in `Size:` must not exceed it. It's also measured from every run, like
                 the plot: a run with any part higher is rejected, and the brief shows the model
                 a "Height limit:" line
  measured_size  ["width", "height"] (the default) or ["height"]: what the overall-size check
                 compares. Use ["height"] when the asset includes its own ground tile, which
                 is always the widest thing; the plot check covers the width
  tier_balance   false skips the tier-balance warnings, for a set that's unbalanced on purpose

A GAME SET (for the MonoGame city builder; see _notes/autoresearch-impl-plan.data-export.md)
uses these rules, and these conventions for every brief:

  _set.json      {"tile_m": 8, "max_height_m": 20, "measured_size": ["height"], "tier_balance": false}
  Plot           square, n × 8 m: 8, 16, 24 or 32 m, so the footprint is 1 × 1 to 4 × 4 tiles
  Ground tile    the asset builds its own tile, exactly the plot's size, 0.2 m thick with its
                 base at ground level, given in `Size:` and as the first "Must include" item
  Centred        the building centred on the tile, with at least 1 m of tile showing on every side
  Front          the main front, with the main entrance, facing south: rotation 0 in the game
                 looks north, so it shows the front
  Height         2–3 storeys, the odd 4-storey building; nothing over 20 m
  Detail         parts at least 0.5 m across, so they read at the middle zoom
  Tier           mostly easy: the local models do best on simple briefs

research/briefs/small-town-briefs/ is the worked example.
-->
