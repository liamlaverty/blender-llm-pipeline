// The review page's 3D view: a run's asset.glb, toon-shaded and outlined, on the game's tile grid.
//
// Loaded by review.js only when "Show: 3D model" is chosen, so three.js (vendored in
// vendor/three/, mapped in review.html's import map) loads only then. It's an inspection aid, not
// the sprite: the colours are the palette's, lit with a hard two-band toon light like the
// renders, with inverted-hull outlines. It draws on request (orbit, zoom, a rotation button),
// never in a loop, and dispose() frees its WebGL context: browsers keep only ~16.

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { OutlineEffect } from "three/addons/effects/OutlineEffect.js";

import { cameraDirection, gradientTexels, gridCells, gridLines, orthoHalfExtents, southMarker } from "./viewer-math.js";

const BACKGROUND = 0x808080;  // research/images.py GREY, the renders' background
const GRID = 0x5b6573;
const FOOTPRINT = 0x344a22;   // the page's highlight colour
const ASPECT = 4 / 3;

function toonGradient() {
  const texels = new Uint8Array(gradientTexels());
  const texture = new THREE.DataTexture(texels, texels.length, 1, THREE.RedFormat);
  texture.minFilter = texture.magFilter = THREE.NearestFilter;
  texture.generateMipmaps = false;
  texture.needsUpdate = true;
  return texture;
}

function ground(footprintTiles, tileM) {
  const group = new THREE.Group();
  const cells = gridCells(footprintTiles);
  const points = gridLines(cells, tileM).flatMap(([[x1, z1], [x2, z2]]) => [x1, 0.01, z1, x2, 0.01, z2]);
  const grid = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  group.add(new THREE.LineSegments(grid, new THREE.LineBasicMaterial({ color: GRID })));
  if (footprintTiles) {
    const half = (footprintTiles * tileM) / 2;
    const corners = [[-half, -half], [half, -half], [half, half], [-half, half], [-half, -half]];
    const outline = new THREE.BufferGeometry().setFromPoints(corners.map(([x, z]) => new THREE.Vector3(x, 0.02, z)));
    group.add(new THREE.Line(outline, new THREE.LineBasicMaterial({ color: FOOTPRINT })));
  }
  // A flat arrow just outside the south edge, pointing south: fronts should face it.
  const [mx, , mz] = southMarker(footprintTiles, tileM);
  const size = tileM * 0.3;
  const arrow = new THREE.Shape([new THREE.Vector2(-size / 2, 0), new THREE.Vector2(size / 2, 0), new THREE.Vector2(0, size)]);
  const marker = new THREE.Mesh(new THREE.ShapeGeometry(arrow), new THREE.MeshBasicMaterial({ color: FOOTPRINT, side: THREE.DoubleSide }));
  marker.rotation.x = Math.PI / 2;  // the shape's +Y becomes glTF +Z: south
  marker.position.set(mx, 0.02, mz - size / 2);
  marker.material.userData.outlineParameters = { visible: false };
  group.add(marker);
  return group;
}

// Mount a viewer in ``container``; resolves to { setRotation(r), dispose() }. Throws if WebGL is
// unavailable or the model can't be loaded: the caller shows a message instead.
export async function mount(container, { modelUrl, spec, footprintTiles, rotation = 0 }) {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  const width = Math.max(200, container.clientWidth);
  renderer.setPixelRatio(window.devicePixelRatio || 1);
  renderer.setSize(width, Math.round(width / ASPECT));
  container.append(renderer.domElement);
  const effect = new OutlineEffect(renderer, { defaultThickness: 0.012, defaultColor: [0, 0, 0], defaultAlpha: 1 });

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(BACKGROUND);
  const gradientMap = toonGradient();
  let disposed = false;
  const dispose = () => {
    if (disposed) return;
    disposed = true;
    controls?.dispose();
    scene.traverse((object) => {
      object.geometry?.dispose();
      for (const material of [object.material].flat()) material?.dispose();
    });
    gradientMap.dispose();
    renderer.dispose();
    renderer.forceContextLoss();
    renderer.domElement.remove();
  };

  let controls = null;
  try {
    const gltf = await new GLTFLoader().loadAsync(modelUrl);
    gltf.scene.traverse((object) => {
      if (!object.isMesh) return;
      const old = object.material;
      object.material = new THREE.MeshToonMaterial({ color: old.color, gradientMap, side: THREE.DoubleSide });
      old.dispose();
    });
    scene.add(gltf.scene);
    scene.add(ground(footprintTiles, spec.tile_m));

    // Lit like the renders: a key from straight above, ambient, and a fill that turns with the view.
    scene.add(new THREE.AmbientLight(0xffffff, 0.9));
    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(0, 10, 0);
    scene.add(key);

    const box = new THREE.Box3().setFromObject(gltf.scene);
    const target = box.getCenter(new THREE.Vector3());
    const radius = Math.max(box.getBoundingSphere(new THREE.Sphere()).radius, spec.tile_m / 2);
    const [halfW, halfH] = orthoHalfExtents(radius, ASPECT);
    const camera = new THREE.OrthographicCamera(-halfW, halfW, halfH, -halfH, 0.1, radius * 20);
    const fill = new THREE.DirectionalLight(0xffffff, 0.6);
    fill.position.set(-1, 1, 1);
    camera.add(fill);
    scene.add(camera);

    const draw = () => { if (!disposed) effect.render(scene, camera); };
    controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(target);
    controls.addEventListener("change", draw);

    const setRotation = (r) => {
      const [x, y, z] = cameraDirection(spec, r);
      camera.position.copy(target).add(new THREE.Vector3(x, y, z).multiplyScalar(radius * 5));
      camera.zoom = 1;
      camera.updateProjectionMatrix();
      controls.update();
      draw();
    };
    setRotation(rotation);
    return { setRotation, dispose };
  } catch (error) {
    dispose();
    throw error;
  }
}
