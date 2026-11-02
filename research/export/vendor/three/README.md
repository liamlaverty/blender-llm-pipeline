# three.js, vendored

The review page's 3D view (`research/export/viewer.js`) uses these files, so it works offline.
They're copied unchanged from the npm package, keeping its directory layout, so their relative
imports resolve. `review.html`'s import map points `three` at `build/three.module.js` and
`three/addons/` at `examples/jsm/`.

- **Version:** three 0.186.1 (released 24 Sep 2026)
- **Source:** <https://registry.npmjs.org/three/-/three-0.186.1.tgz>, SHA-256
  `8cd068708ea44f2c73c944b1cead2ba2f0d5c15c8fc194e5700f4e4f4a033fe7`
- **Licence:** MIT, in `LICENSE`

| File | Why |
| --- | --- |
| `build/three.module.js`, `build/three.core.js` | three itself; the module imports the core |
| `examples/jsm/loaders/GLTFLoader.js` | Loads `asset.glb` |
| `examples/jsm/utils/BufferGeometryUtils.js`, `examples/jsm/utils/SkeletonUtils.js` | Imported by `GLTFLoader` |
| `examples/jsm/controls/OrbitControls.js` | Drag to turn, scroll to zoom |
| `examples/jsm/effects/OutlineEffect.js` | Black inverted-hull outlines |

The package publishes no minified builds, so the files are about 2.2 MB in all.

## Upgrading

1. Download the new version's tarball from the npm registry, and note its SHA-256.
2. Replace every file above with the package's copy at the same path. If an addon now imports a
   file that isn't here, add it.
3. Check the imports resolve: `grep -ho "from '[^']*'" build/*.js examples/jsm/*/*.js | sort -u`.
4. Update the version, date and hash above. Open the review page with `?view=model` and check
   that a model loads.
