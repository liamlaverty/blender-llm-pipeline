# Palette guide: what a PALETTE colour looks like once rendered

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
| grey 0.03 | (0.03, 0.03, 0.03) | (0.26, 0.26, 0.26) | (0.10, 0.10, 0.10) | (0.09, 0.09, 0.09) |
| grey 0.08 | (0.08, 0.08, 0.08) | (0.44, 0.44, 0.44) | (0.14, 0.14, 0.14) | (0.19, 0.19, 0.18) |
| grey 0.15 | (0.15, 0.15, 0.15) | (0.57, 0.57, 0.57) | (0.22, 0.22, 0.22) | (0.28, 0.27, 0.27) |
| grey 0.25 | (0.25, 0.25, 0.25) | (0.67, 0.67, 0.67) | (0.30, 0.30, 0.30) | (0.32, 0.28, 0.28) |
| grey 0.40 | (0.40, 0.40, 0.40) | (0.74, 0.74, 0.74) | (0.39, 0.39, 0.39) | (0.46, 0.37, 0.36) |
| grey 0.55 | (0.55, 0.55, 0.55) | (0.79, 0.79, 0.79) | (0.48, 0.47, 0.47) | (0.55, 0.52, 0.51) |
| grey 0.70 | (0.70, 0.70, 0.70) | (0.81, 0.81, 0.81) | (0.60, 0.60, 0.60) | (0.55, 0.52, 0.49) |
| grey 0.85 | (0.85, 0.85, 0.85) | (0.84, 0.84, 0.84) | (0.58, 0.58, 0.57) | (0.63, 0.58, 0.53) |
| grey 0.95 | (0.95, 0.95, 0.95) | (0.85, 0.85, 0.85) | (0.62, 0.61, 0.60) | (0.66, 0.63, 0.61) |
| dark red | (0.34, 0.07, 0.05) | (0.76, 0.43, 0.39) | (0.39, 0.15, 0.12) | (0.37, 0.14, 0.10) |
| mid red | (0.75, 0.15, 0.12) | (0.86, 0.61, 0.57) | (0.52, 0.20, 0.16) | (0.62, 0.27, 0.21) |
| light red | (0.88, 0.57, 0.56) | (0.84, 0.79, 0.79) | (0.61, 0.46, 0.44) | (0.66, 0.56, 0.54) |
| dark orange | (0.38, 0.20, 0.05) | (0.76, 0.61, 0.43) | (0.47, 0.33, 0.14) | (0.36, 0.27, 0.09) |
| mid orange | (0.85, 0.45, 0.12) | (0.86, 0.74, 0.61) | (0.56, 0.39, 0.17) | (0.55, 0.44, 0.18) |
| light orange | (0.93, 0.72, 0.56) | (0.85, 0.82, 0.79) | (0.62, 0.53, 0.44) | (0.61, 0.58, 0.51) |
| dark sand | (0.38, 0.34, 0.23) | (0.74, 0.71, 0.66) | (0.43, 0.39, 0.30) | (0.35, 0.35, 0.28) |
| mid sand | (0.85, 0.75, 0.50) | (0.84, 0.82, 0.78) | (0.55, 0.51, 0.42) | (0.54, 0.56, 0.48) |
| light sand | (0.93, 0.88, 0.75) | (0.85, 0.84, 0.82) | (0.62, 0.59, 0.54) | (0.62, 0.63, 0.60) |
| dark green | (0.10, 0.25, 0.09) | (0.52, 0.66, 0.48) | (0.23, 0.37, 0.21) | (0.17, 0.29, 0.17) |
| mid green | (0.22, 0.55, 0.20) | (0.67, 0.78, 0.65) | (0.27, 0.42, 0.24) | (0.28, 0.46, 0.30) |
| light green | (0.61, 0.78, 0.60) | (0.80, 0.82, 0.80) | (0.47, 0.54, 0.46) | (0.52, 0.58, 0.55) |
| dark teal | (0.07, 0.23, 0.23) | (0.47, 0.65, 0.65) | (0.14, 0.31, 0.30) | (0.12, 0.27, 0.29) |
| mid teal | (0.15, 0.50, 0.50) | (0.64, 0.78, 0.78) | (0.20, 0.41, 0.41) | (0.24, 0.44, 0.49) |
| light teal | (0.57, 0.75, 0.75) | (0.80, 0.82, 0.82) | (0.46, 0.54, 0.55) | (0.55, 0.59, 0.61) |
| dark blue | (0.09, 0.16, 0.32) | (0.50, 0.60, 0.72) | (0.21, 0.31, 0.43) | (0.16, 0.24, 0.33) |
| mid blue | (0.20, 0.35, 0.70) | (0.66, 0.73, 0.82) | (0.24, 0.36, 0.50) | (0.28, 0.38, 0.49) |
| light blue | (0.60, 0.68, 0.85) | (0.80, 0.81, 0.84) | (0.46, 0.51, 0.58) | (0.54, 0.56, 0.59) |
| dark purple | (0.20, 0.11, 0.27) | (0.62, 0.55, 0.69) | (0.28, 0.22, 0.34) | (0.25, 0.20, 0.31) |
| mid purple | (0.45, 0.25, 0.60) | (0.75, 0.69, 0.80) | (0.38, 0.30, 0.46) | (0.41, 0.34, 0.51) |
| light purple | (0.72, 0.62, 0.80) | (0.82, 0.81, 0.83) | (0.52, 0.48, 0.57) | (0.58, 0.56, 0.61) |
| dark brown | (0.20, 0.13, 0.07) | (0.64, 0.53, 0.42) | (0.34, 0.26, 0.18) | (0.34, 0.26, 0.18) |
| mid brown | (0.45, 0.28, 0.15) | (0.77, 0.68, 0.59) | (0.40, 0.30, 0.21) | (0.51, 0.40, 0.29) |
| light brown | (0.72, 0.64, 0.57) | (0.82, 0.80, 0.79) | (0.53, 0.49, 0.46) | (0.60, 0.58, 0.56) |
| dark slate | (0.14, 0.15, 0.18) | (0.55, 0.58, 0.61) | (0.23, 0.25, 0.27) | (0.27, 0.29, 0.32) |
| mid slate | (0.30, 0.34, 0.40) | (0.70, 0.72, 0.74) | (0.32, 0.35, 0.38) | (0.42, 0.45, 0.48) |
| light slate | (0.65, 0.67, 0.70) | (0.81, 0.81, 0.82) | (0.50, 0.51, 0.53) | (0.59, 0.59, 0.60) |
