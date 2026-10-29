# Title goes here
<!--
TITLE (required): the first line, `# ` then a short name for the object.
  Good: `# Water well`
  Bad:  `# A really nice well asset, please` (that's a request, not a name)

FILE NAME: snake_case, e.g. water_well.md. It becomes the loop's asset file name.
Copy this file to a new name; files starting with `_` are not treated as briefs.
Comments like this one are ignored by the parser, so you can keep or delete them.
-->
Tier: easy
<!--
TIER (required): straight after the title. One of: easy, medium, hard, stress.
  easy    boxes only (crate, signpost, bench, market stall)
  medium  mixed primitives, composition, framing (well, lamp post, cart, tree)
  hard    multi-part structure, mesh_from_polygons, symmetry, scale (windmill, gatehouse, bridge)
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
SIZE (required): one line, with at least one number and a unit (mm, cm, m).
  Good: `Size: about 2 m across, 3 m tall.`
  Bad:  `Size: medium-sized.` (no number, so the judge can't check proportions)
-->

Plot: 16 m × 16 m
<!--
PLOT (optional): one line straight after `Size:`. The ground area the asset must stay inside,
centred on the origin: the first size runs east–west (X), the second north–south (Y). It is
measured from the render, not judged by eye, so don't repeat it under "Must not include".
  Good: `Plot: 16 m × 16 m`, `Plot: 32 m x 16 m`
  Bad:  `Plot: a medium plot` (no sizes)
Delete the line if the asset has no plot.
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
-->

Must not include:
- something that would be a cheap way to fill the frame
<!--
MUST NOT INCLUDE (optional): 0–4 bullet points. Use it to rule out shortcuts, such as a huge ground
plane to fill the frame, or text spelled out in geometry. Delete the heading if you have none.
  Good: `- a ground plane, pavement or road`
  Bad:  `- anything ugly`
  Bad:  `- any part outside the 16 m × 16 m plot` (use `Plot:`, which is measured)
-->
