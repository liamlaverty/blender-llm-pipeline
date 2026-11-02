// Pure helpers for the 3D viewer (viewer.js): no three.js, so Node can test them
// (research/tests/review_js_check.mjs).
//
// Axes: the GLB is glTF, +Y up and -Z north (harness/glb.py). Blender's (x, y, z) is glTF's
// (x, z, -y). The ground is y = 0 and the footprint is centred on the origin.

// Blender camera azimuth for each compass direction (scripts/common/camera.py CARDINAL_VIEWS).
export const CARDINAL_AZIMUTH = { north: 0, west: 90, south: 180, east: 270 };

// The toon band: shadow and lit brightness, as the Toon BSDF's hard edge (Size 0.6, Smooth 0).
export const TOON_STEPS = [0.45, 1.0];

export function blenderToGltf([x, y, z]) {
  return [x, z, -y];
}

// Unit vector from the target to the camera for game rotation ``rotation``, in glTF axes. As
// harness/export.py aims it: azimuth = the rotation's compass direction + the spec's offset, at
// the spec's elevation, so rotation 0 looks (roughly) north and sees the south (-Y) face.
export function cameraDirection(spec, rotation) {
  const azimuth = (CARDINAL_AZIMUTH[spec.rotations[rotation]] + spec.azimuth_offset_deg) * Math.PI / 180;
  const elevation = spec.elevation_deg * Math.PI / 180;
  const blender = [Math.cos(elevation) * Math.sin(azimuth), -Math.cos(elevation) * Math.cos(azimuth), Math.sin(elevation)];
  return blenderToGltf(blender).map((v) => Math.round(v * 1e12) / 1e12 + 0);
}

// Ground-grid line segments ([[x1, z1], [x2, z2]] in glTF's ground plane) for ``cells`` × ``cells``
// tiles of ``tileM`` metres centred on the origin: cells + 1 lines each way.
export function gridLines(cells, tileM) {
  const half = (cells * tileM) / 2;
  const lines = [];
  for (let i = 0; i <= cells; i++) {
    const c = -half + i * tileM;
    lines.push([[c, -half], [c, half]]);
    lines.push([[-half, c], [half, c]]);
  }
  return lines;
}

// The tiles drawn: the footprint and one ring of neighbours, or 3 × 3 when the brief has no plot.
export function gridCells(footprintTiles) {
  return (footprintTiles || 1) + 2;
}

// Where the south marker sits: just outside the footprint's south edge (Blender -Y, glTF +Z).
export function southMarker(footprintTiles, tileM) {
  return [0, 0, ((footprintTiles || 1) * tileM) / 2 + tileM / 2];
}

// The gradient map's texels (0–255) for MeshToonMaterial, one per toon step.
export function gradientTexels(steps = TOON_STEPS) {
  return steps.map((step) => Math.round(step * 255));
}

// Half-width and half-height of an orthographic frustum that holds a sphere of ``radius`` at
// ``aspect`` (width / height), with ``margin`` to spare.
export function orthoHalfExtents(radius, aspect, margin = 1.08) {
  const halfHeight = radius * margin / Math.min(1, aspect);
  return [halfHeight * aspect, halfHeight];
}
