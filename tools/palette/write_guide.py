"""Write scripts/assetkit/palette-guide.md from a sampled swatch run (tools/palette/sample.py).

    python tools/palette/write_guide.py <run>/samples.json

The guide sits next to assetkit so a sandboxed agent, which can't render, can read it at
/in/assetkit/palette-guide.md. Re-run the three steps if the lights, materials or view transform change:

    python scripts/harness/runner.py --asset tools/palette/swatches.py --runs-root runs/_palette --auto-frame
    scripts/blender-docker --background --factory-startup <run>/asset.blend --python tools/palette/sample.py -- <run> <run>/samples.json
    python tools/palette/write_guide.py <run>/samples.json
"""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("swatches", ROOT / "tools" / "palette" / "swatches.py")
sys.path.insert(0, str(ROOT / "scripts"))
swatches = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swatches)


def fmt(rgb):
    return "({:.2f}, {:.2f}, {:.2f})".format(*rgb)


def main(path):
    data = json.loads(Path(path).read_text())
    fx, fy, _ = data["forward"]
    right = (fx, -fy)                         # screen right, as an (x, y) direction on the ground
    rows = []
    for i, (label, rgb) in enumerate(swatches.SWATCHES):
        faces = data["swatches"]["S%02d" % i]["faces"]
        sides = [k for k in faces if k != "top"]
        normal = {"+X": (1, 0), "-X": (-1, 0), "+Y": (0, 1), "-Y": (0, -1)}
        sides.sort(key=lambda k: normal[k][0] * right[0] + normal[k][1] * right[1])
        rows.append("| {} | {} | {} | {} | {} |".format(label, fmt(rgb), fmt(faces["top"]), fmt(faces[sides[0]]),
                                                        fmt(faces[sides[1]])))
    text = """# Palette guide: what a PALETTE colour looks like once rendered

You can't render in the sandbox, so this table shows what the harness does to colours. The
materials are cel-shaded (two flat bands, lit and shadow) under a sun from straight above, a
weaker fill from the left of the view and a white sky, then a filmic view transform. The lights
turn with the camera, so every view is lit the same way: these numbers hold in all four views.

Rendered values are the PNG's own 0-1 RGB (sRGB), sampled at the middle of each face of a 1.6 m
cube. Measured on 20 Nov 2026 (Blender 5.2.3); `tools/palette/` rebuilds it.

## What to take from it

- **Top faces render far lighter and greyer than the colour you give.** Black (0.03) comes out
  as a 0.26 grey on a roof or a ledge, and anything from about 0.55 up comes out near the same
  0.8 off-white. Roofs, paving and tops of walls are where colours get washed out.
- **Walls (the side faces) stay near the input up to about 0.4, then flatten out.** 0.95 white
  renders about 0.6, and 0.7 and 0.95 look nearly alike. A "white" trim against a "cream" wall
  barely separates: separate neighbouring parts by darkness, not by small shifts near white.
- **For a colour that must read as dark (slate roofs, iron, window glass at night), go very dark:
  0.03 to 0.15.** 0.25 already renders as a light grey on top.
- **Saturation survives on the sides, not the tops.** Pick stronger, darker hues than you would
  for a flat picture; light tints all converge on pale grey.

## Measured colours

Left and right are the two wall faces you see in every view, as they appear on screen.

| Swatch | PALETTE (r, g, b) | Top face | Left wall | Right wall |
| --- | --- | --- | --- | --- |
""" + "\n".join(rows) + "\n"
    out = ROOT / "scripts" / "assetkit" / "palette-guide.md"
    out.write_text(text)
    print("wrote", out)


if __name__ == "__main__":
    main(sys.argv[1])
