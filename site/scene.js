/* CausaOps 3D: a copper root sculpture in Jruva night light. A silver strand is the path the agent took;
   during the dig a gold bead travels down it one step at a time and the strand lights up behind it.
   The core at the bottom flares gold when the answer was right, red when it was wrong.
   Driven by "causaops:*" events from app.js. Pauses off-screen; still frames under reduced motion. */
import * as THREE from "three";
import { RoomEnvironment } from "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/environments/RoomEnvironment.js";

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
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.0;

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 60);
camera.position.set(0, 0.2, 10.5);

const GOLD = 0xffb347, RED = 0xff5a46;
const copper = new THREE.MeshStandardMaterial({ color: 0xc27a45, metalness: 1, roughness: 0.27 });
const silver = new THREE.MeshStandardMaterial({ color: 0xdedad3, metalness: 1, roughness: 0.16 });
const group = new THREE.Group();
scene.add(group);

/* ---------- geometry ---------- */
let seed = 11;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const TOP = new THREE.Vector3(0, 2.05, 0), FORK = new THREE.Vector3(0, 0.15, 0);
const trunk = new THREE.CatmullRomCurve3([TOP, new THREE.Vector3(0.04, 1.1, 0.03), FORK]);
group.add(new THREE.Mesh(new THREE.TubeGeometry(trunk, 32, 0.17, 18), copper));
const path = new THREE.CatmullRomCurve3([
  FORK, new THREE.Vector3(0.12, -0.45, 0.12), new THREE.Vector3(0.42, -1.05, 0.26),
  new THREE.Vector3(0.66, -1.6, 0.36), new THREE.Vector3(0.86, -2.15, 0.42),
]);
group.add(new THREE.Mesh(new THREE.TubeGeometry(path, 96, 0.095, 14), silver));

const PATH_SEGS = 120, PATH_RADIAL = 12;
const litGeo = new THREE.TubeGeometry(path, PATH_SEGS, 0.108, PATH_RADIAL);
/* the lit path is self-lit, so tone mapping cannot wash it out or blend it into the copper */
const litMat = new THREE.MeshBasicMaterial({ color: 0xffa733, toneMapped: false });
const lit = new THREE.Mesh(litGeo, litMat);
litGeo.setDrawRange(0, 0);
group.add(lit);

function branch(start, dir, len, radius, depth) {
  const pts = [start.clone()];
  let p = start.clone();
  const d = dir.clone();
  for (let i = 0; i < 6; i += 1) {
    d.add(new THREE.Vector3((rnd() - 0.5) * 0.55, -0.14, (rnd() - 0.5) * 0.55)).normalize();
    p = p.clone().addScaledVector(d, len / 6);
    pts.push(p);
  }
  const curve = new THREE.CatmullRomCurve3(pts);
  group.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 36, radius, 10), copper));
  if (depth > 0) {
    for (let k = 0; k < 2; k += 1) {
      const a = rnd() * Math.PI * 2;
      branch(curve.getPoint(0.45 + rnd() * 0.45), new THREE.Vector3(Math.cos(a), -0.7, Math.sin(a)).normalize(), len * 0.6, radius * 0.6, depth - 1);
    }
  }
}
branch(FORK, new THREE.Vector3(-0.7, -1, -0.1).normalize(), 1.9, 0.1, 2);
branch(FORK, new THREE.Vector3(0.1, -1, -0.8).normalize(), 1.6, 0.085, 2);
branch(FORK, new THREE.Vector3(-0.2, -1, 0.8).normalize(), 1.4, 0.075, 1);
branch(path.getPoint(0.5), new THREE.Vector3(0.9, -0.8, -0.3).normalize(), 1.1, 0.06, 1);

/* soft additive halo used for the travelling bead and the cause */
function haloTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, "rgba(255,214,140,0.95)");
  grad.addColorStop(0.25, "rgba(255,170,70,0.45)");
  grad.addColorStop(1, "rgba(255,140,40,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}
const HALO = haloTexture();
const halo = (size) => {
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: HALO, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
  sp.scale.setScalar(size);
  return sp;
};
const coreMat = new THREE.MeshStandardMaterial({ color: 0xffb54d, emissive: GOLD, emissiveIntensity: 0.8 });
const core = new THREE.Mesh(new THREE.SphereGeometry(0.16, 32, 24), coreMat);
core.position.copy(path.getPoint(1));
group.add(core);
const coreHalo = halo(1.1);
coreHalo.position.copy(path.getPoint(1));
group.add(coreHalo);
const coreLight = new THREE.PointLight(GOLD, 1.5, 4.5, 1.6);
coreLight.position.copy(core.position);
group.add(coreLight);

const bead = new THREE.Mesh(new THREE.SphereGeometry(0.12, 24, 18), new THREE.MeshBasicMaterial({ color: 0xfff0c8, toneMapped: false }));

const beadHalo = halo(0.9);
const beadLight = new THREE.PointLight(GOLD, 0, 3, 1.5);
bead.add(beadLight, beadHalo);
bead.visible = false;
group.add(bead);

/* soil layers as thin orbit rings, the Jruva poster's orbit lines */
const ringMat = new THREE.LineBasicMaterial({ color: 0xc9925c, transparent: true, opacity: 0.32 });
[2.05, 1.0, -0.1, -1.2].forEach((y, i) => {
  const r = 2.35 - i * 0.1;
  const pts = Array.from({ length: 129 }, (_, k) => {
    const a = (k / 128) * Math.PI * 2;
    return new THREE.Vector3(Math.cos(a) * r, y, Math.sin(a) * r * 0.92);
  });
  group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), ringMat));
});
const motes = new THREE.Points(
  new THREE.BufferGeometry().setFromPoints(Array.from({ length: 80 }, () =>
    new THREE.Vector3((rnd() - 0.5) * 7, (rnd() - 0.5) * 6.5, (rnd() - 0.5) * 3))),
  new THREE.PointsMaterial({ color: 0xe8b46a, size: 0.035, transparent: true, opacity: 0.6 }));
group.add(motes);

const key = new THREE.DirectionalLight(0xfff0dc, 1.3);
key.position.set(3, 5, 6);
scene.add(key);

/* ---------- state from the page ---------- */
const want = { steps: 6, index: -1, correct: true, inDig: false, atRoot: false, hook: 0 };
const cur = { t: 0, glow: 0, spin: 0 };

window.addEventListener("causaops:case", (e) => {
  want.steps = Math.max(1, e.detail.steps);
  want.correct = e.detail.correct;
  want.index = -1;
  cur.t = 0;
  requestFrame();
});
window.addEventListener("causaops:step", (e) => { want.index = e.detail.index; requestFrame(); });
window.addEventListener("causaops:progress", (e) => { Object.assign(want, e.detail); requestFrame(); });

/* ---------- layout ---------- */
let narrow = false;
function layout() {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  narrow = w < 900;
  const halfW = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.position.z * camera.aspect;
  group.position.x = narrow ? 0 : Math.min(halfW * 0.5, 2.6);
  group.position.y = narrow ? 1.25 : 0.3;
  group.scale.setScalar(narrow ? Math.min(0.62, halfW / 3.6) : 1);
  requestFrame();
}
window.addEventListener("resize", layout);

/* ---------- loop ---------- */
let raf = 0;
let last = performance.now();
function requestFrame() { if (!raf) raf = requestAnimationFrame(frame); }
function frame(now) {
  raf = 0;
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  const k = reduceMotion ? 1 : 1 - Math.pow(0.002, dt);

  const tGoal = want.atRoot ? 1 : want.inDig && want.index >= 0 ? ((want.index + 1) / (want.steps + 1)) : 0;
  cur.t += (tGoal - cur.t) * k;
  cur.glow += ((want.atRoot ? 1 : 0) - cur.glow) * k;

  /* spin freely on the hook; settle to face the path while digging */
  if (want.inDig || reduceMotion) {
    const target = Math.round(cur.spin / (Math.PI * 2)) * Math.PI * 2 + 0.35;
    cur.spin += (target - cur.spin) * k;
  } else {
    cur.spin += dt * 0.22;
  }
  group.rotation.y = cur.spin;

  const drawn = Math.floor(PATH_SEGS * cur.t) * PATH_RADIAL * 6;
  litGeo.setDrawRange(0, drawn);
  bead.visible = want.inDig && cur.t > 0.005 && cur.t < 0.995;
  bead.position.copy(path.getPointAt(Math.min(1, cur.t)));
  beadLight.intensity = bead.visible ? 2.5 : 0;

  const color = want.atRoot && !want.correct ? RED : GOLD;
  coreMat.emissive.setHex(color);
  coreLight.color.setHex(color);
  litMat.color.setHex(!want.correct && cur.glow > 0.5 ? RED : 0xffa733);
  coreHalo.material.color.setHex(color);
  const pulse = reduceMotion ? 0 : Math.sin(now / 1000 * 2.2) * 0.25;
  coreHalo.scale.setScalar(0.9 + cur.glow * 1.6 + pulse * 0.4);
  coreMat.emissiveIntensity = 0.7 + pulse + cur.glow * 1.6;
  coreLight.intensity = 1.4 + cur.glow * 7;

  canvas.style.opacity = narrow && want.inDig ? "0.32" : "1";
  renderer.render(scene, camera);

  const settling = Math.abs(tGoal - cur.t) > 0.002 || Math.abs((want.atRoot ? 1 : 0) - cur.glow) > 0.01;
  const visible = !stage.classList.contains("is-off") && document.visibilityState === "visible";
  if (visible && (!reduceMotion || settling)) requestFrame();
}
document.addEventListener("visibilitychange", requestFrame);
new MutationObserver(requestFrame).observe(stage, { attributes: true, attributeFilter: ["class"] });
layout();
