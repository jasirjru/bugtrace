/* CausaOps 3D cross-section: a block of ground, a shop on top, a drill that descends layer by layer,
   and a root system that lights up when the cause is found. One persistent renderer driven by the
   "causaops:*" events from app.js. Pauses off-screen; renders still frames under reduced motion. */
import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js";

const canvas = document.getElementById("scene");
const stage = canvas.closest(".stage");
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
} catch (err) {
  document.documentElement.classList.add("no-3d");
  throw err;
}
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);
camera.position.set(6.2, 3.6, 9.4);
camera.lookAt(0, -1.6, 0);

/* ---------- light ---------- */
scene.add(new THREE.HemisphereLight(0xfff4e6, 0x1a1410, 1.15));
const sun = new THREE.DirectionalLight(0xfff1dc, 1.6);
sun.position.set(4, 8, 6);
scene.add(sun);
const tipLight = new THREE.PointLight(0xff8a3d, 0, 3.2, 1.6);
scene.add(tipLight);
const rootLight = new THREE.PointLight(0xff8a3d, 0, 5, 1.4);
scene.add(rootLight);

/* ---------- the block ---------- */
const W = 3.0, D = 2.2, H = 4.4, SURFACE = 0.22;
const STRATA = [0x7a5a3e, 0x8c6a45, 0x6d5644, 0x56504c, 0x44434a, 0x35353d, 0x2b2c33, 0x232429, 0x1d1e23, 0x18191d];
const world = new THREE.Group();
scene.add(world);

const surfaceMat = new THREE.MeshStandardMaterial({ color: 0xb9a47f, roughness: 0.95 });
const surface = new THREE.Mesh(new THREE.BoxGeometry(W, SURFACE, D), surfaceMat);
surface.position.y = SURFACE / 2;
world.add(surface);

/* the shop and its alarm */
const shop = new THREE.Group();
const body = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.55, 0.62), new THREE.MeshStandardMaterial({ color: 0xf3ede3, roughness: 0.7 }));
body.position.y = SURFACE + 0.275;
const roof = new THREE.Mesh(new THREE.BoxGeometry(1.02, 0.08, 0.74), new THREE.MeshStandardMaterial({ color: 0xb4501b, roughness: 0.6 }));
roof.position.y = SURFACE + 0.59;
const door = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.3, 0.02), new THREE.MeshStandardMaterial({ color: 0x2a221c }));
door.position.set(0, SURFACE + 0.15, 0.32);
const beaconMat = new THREE.MeshStandardMaterial({ color: 0xe5432f, emissive: 0xe5432f, emissiveIntensity: 1.6 });
const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.07, 20, 16), beaconMat);
beacon.position.y = SURFACE + 0.7;
const beaconLight = new THREE.PointLight(0xe5432f, 2.2, 2.4, 1.5);
beaconLight.position.copy(beacon.position);
shop.add(body, roof, door, beacon, beaconLight);
shop.position.set(-0.55, 0, -0.2);
world.add(shop);

let layerMeshes = [];
let layerTops = [];
const layerGroup = new THREE.Group();
world.add(layerGroup);

function buildLayers(layers) {
  layerGroup.clear();
  layerMeshes.forEach((m) => { m.geometry.dispose(); m.material.dispose(); });
  layerMeshes = [];
  layerTops = [];
  const total = layers.reduce((a, l) => a + Math.max(0.6, l.secs), 0) || 1;
  let y = 0;
  layers.forEach((l, i) => {
    const h = (Math.max(0.6, l.secs) / total) * H;
    const color = l.slip ? 0x8a6a2a : STRATA[Math.min(i, STRATA.length - 1)];
    const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.96, emissive: 0xff8a3d, emissiveIntensity: 0 });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(W, h, D), mat);
    mesh.position.y = y - h / 2;
    const edge = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry), new THREE.LineBasicMaterial({ color: 0xf3ede3, transparent: true, opacity: 0.08 }));
    mesh.add(edge);
    layerGroup.add(mesh);
    layerMeshes.push(mesh);
    layerTops.push({ top: y, bottom: y - h });
    y -= h;
  });
}

/* ---------- drill + roots ---------- */
const drillMat = new THREE.MeshStandardMaterial({ color: 0xd9d2c6, metalness: 0.6, roughness: 0.35 });
const drill = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 1, 12), drillMat);
const tip = new THREE.Mesh(new THREE.ConeGeometry(0.09, 0.22, 16), new THREE.MeshStandardMaterial({ color: 0xffc27a, emissive: 0xff8a3d, emissiveIntensity: 1.2 }));
tip.rotation.x = Math.PI;
/* the drill runs down the open front face so it stays visible */
const DRILL_X = 0.55, DRILL_Z = D / 2 + 0.07, DRILL_TOP = 1.1;
world.add(drill, tip);

const roots = new THREE.Group();
const rootMat = new THREE.MeshStandardMaterial({ color: 0x3a2a1f, emissive: 0xff8a3d, emissiveIntensity: 0, roughness: 0.8 });
let seed = 7;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
for (let k = 0; k < 9; k += 1) {
  const pts = [new THREE.Vector3(0, 0, 0)];
  let p = new THREE.Vector3(0, 0, 0);
  for (let s = 0; s < 5; s += 1) {
    p = p.clone().add(new THREE.Vector3((rand() - 0.5) * 0.9, -0.12 - rand() * 0.18, (rand() - 0.5) * 0.7));
    pts.push(p);
  }
  roots.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 24, 0.022 + rand() * 0.02, 6), rootMat));
}
world.add(roots);

/* dust motes in front of the cut face */
const motes = new THREE.Points(
  new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(Array.from({ length: 240 }, (_, i) =>
    (i % 3 === 0 ? (rand() - 0.5) * 4 : i % 3 === 1 ? -rand() * H : 1.2 + rand() * 0.8)), 3)),
  new THREE.PointsMaterial({ color: 0xffd9b0, size: 0.018, transparent: true, opacity: 0.45 }));
world.add(motes);

/* ---------- state from the page ---------- */
const target = { surface: 0, dig: 0, active: -1, correct: true };
const cur = { lift: 0, depth: 0, glow: 0 };

window.addEventListener("causaops:case", (e) => {
  buildLayers(e.detail.layers);
  target.correct = e.detail.correct;
  const c = e.detail.correct ? 0xff8a3d : 0xff5a46;
  rootMat.emissive.setHex(c);
  rootLight.color.setHex(c);
  requestFrame();
});
window.addEventListener("causaops:layer", (e) => { target.active = e.detail.index; requestFrame(); });
window.addEventListener("causaops:progress", (e) => { target.surface = e.detail.surface; target.dig = e.detail.dig; requestFrame(); });

/* ---------- layout ---------- */
function layout() {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  const wide = w >= 900;
  narrow = !wide;
  camera.fov = wide ? 32 : 40;
  camera.updateProjectionMatrix();
  world.position.x = wide ? Math.min(2.6, 1.5 + (w - 900) / 900) : 0;
  world.scale.setScalar(wide ? 0.8 : 0.66);
  requestFrame();
}
window.addEventListener("resize", layout);

/* ---------- loop ---------- */
let raf = 0;
let narrow = false;
let last = performance.now();
function requestFrame() { if (!raf) raf = requestAnimationFrame(frame); }
function frame(now) {
  raf = 0;
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  const k = reduceMotion ? 1 : 1 - Math.pow(0.0015, dt);

  const n = layerTops.length;
  const activeIdx = Math.min(target.active, n - 1);
  const depthTarget = activeIdx >= 0 ? (layerTops[activeIdx].top + layerTops[activeIdx].bottom) / 2 : 0.15;
  const reachedRoot = target.dig > 0.86 && n > 0;
  const goal = reachedRoot ? layerTops[n - 1].bottom - 0.05 : depthTarget;
  cur.depth += (goal - cur.depth) * k;
  /* lift the block so the drill tip stays near the vertical middle while digging */
  const liftGoal = Math.min(H * 0.8, Math.max(0, -goal - 0.4)) * Math.min(1, target.dig * 3);
  cur.lift += (liftGoal - cur.lift) * k;
  cur.glow += ((reachedRoot ? 1 : 0) - cur.glow) * k;

  world.position.y = (cur.lift - 0.2 + (1 - Math.min(1, target.surface * 1.4)) * 0.9) * world.scale.y;
  const len = DRILL_TOP - cur.depth;
  drill.scale.y = Math.max(0.01, len);
  drill.position.set(DRILL_X, DRILL_TOP - len / 2, DRILL_Z);
  tip.position.set(DRILL_X, cur.depth - 0.11, DRILL_Z);
  tipLight.position.set(DRILL_X, cur.depth, DRILL_Z + 0.45);
  tipLight.intensity = target.dig > 0.02 ? 2.2 : 0;

  layerMeshes.forEach((m, i) => {
    const on = i === activeIdx ? 0.22 : i < activeIdx ? 0.04 : 0;
    m.material.emissiveIntensity += (on - m.material.emissiveIntensity) * k;
  });
  const bottom = n ? layerTops[n - 1].bottom : -H;
  roots.position.set(DRILL_X, bottom + 0.02, DRILL_Z);
  rootMat.emissiveIntensity = 0.1 + cur.glow * 2.4;
  rootLight.position.set(DRILL_X, bottom - 0.3, DRILL_Z + 0.9);
  rootLight.intensity = cur.glow * 5;

  const t = now / 1000;
  if (!reduceMotion) {
    beaconMat.emissiveIntensity = 1.2 + Math.sin(t * 5) * 0.8 * (1 - cur.glow);
    beaconLight.intensity = 1.6 + Math.sin(t * 5) * 1.2 * (1 - cur.glow);
    world.rotation.y = -0.28 + Math.sin(t * 0.18) * 0.06;
    motes.rotation.y = t * 0.02;
  } else {
    world.rotation.y = -0.28;
  }
  /* on phones the block sits behind the headline: keep it faint until the dig starts */
  canvas.style.opacity = narrow ? String(0.16 + 0.84 * Math.min(1, target.surface * 1.6)) : "1";
  renderer.render(scene, camera);

  const settling = Math.abs(goal - cur.depth) > 0.002 || Math.abs(liftGoal - cur.lift) > 0.002;
  const visible = !stage.classList.contains("is-off") && document.visibilityState === "visible";
  if (visible && (!reduceMotion || settling)) requestFrame();
}
document.addEventListener("visibilitychange", requestFrame);
new MutationObserver(requestFrame).observe(stage, { attributes: true, attributeFilter: ["class"] });

buildLayers([{ secs: 1 }, { secs: 1 }, { secs: 1 }, { secs: 1 }, { secs: 1 }]);
layout();
