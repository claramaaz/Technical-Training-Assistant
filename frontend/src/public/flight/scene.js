// The aircraft in the airflow, for the landing page. Loaded on its own (FlightScene.jsx), after the page.
import {
  ACESFilmicToneMapping, ConeGeometry, CylinderGeometry, DirectionalLight, Group, HemisphereLight, Mesh,
  MeshBasicMaterial, PCFShadowMap, PerspectiveCamera, PMREMGenerator, Scene, Vector3, WebGLRenderer,
} from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { buildAircraft } from "./aircraft.js";
import { buildAirflow } from "./airflow.js";

const COLORS = {
  dark: { slow: "#3f6fd0", mid: "#7fc4ff", fast: "#ffc65c", base: 0.13, glow: 0.95, lift: "#ffc65c", thrust: "#8fd0ff", light: 1 },
  light: { slow: "#3f6cb8", mid: "#1f7fd6", fast: "#d97a00", base: 0.17, glow: 0.8, lift: "#c46f00", thrust: "#1c62b8", light: 1.15 },
};

// The four forces: opposite forces share a colour and a length (steady flight).
const FORCES = [
  { name: "lift", from: [0.35, 1.35, 0], to: [0.35, 3.55, 0], pair: "lift" },
  { name: "weight", from: [0.35, -1.0, 0], to: [0.35, -3.2, 0], pair: "lift" },
  { name: "thrust", from: [4.2, 0, 0], to: [6.2, 0, 0], pair: "thrust" },
  { name: "drag", from: [-4.95, 0.2, 0], to: [-6.95, 0.2, 0], pair: "thrust" },
];

const YAW = 0.86;   // seen from the front right, a little above
const PITCH = 0.3;
const CENTER = new Vector3(-0.1, 0.1, 0);

const ease = (t) => 1 - (1 - Math.min(Math.max(t, 0), 1)) ** 3;

function buildForce({ from, to }) {
  const group = new Group();
  const a = new Vector3(...from);
  const direction = new Vector3(...to).sub(a);
  const length = direction.length();
  const material = new MeshBasicMaterial({ transparent: true, toneMapped: false });
  const shaft = new Mesh(new CylinderGeometry(0.035, 0.035, length - 0.4, 12), material);
  shaft.position.y = (length - 0.4) / 2;
  const head = new Mesh(new ConeGeometry(0.14, 0.42, 24), material);
  head.position.y = length - 0.21;
  group.add(shaft, head);
  group.position.copy(a);
  group.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), direction.normalize());
  return { group, material, tip: new Vector3(...to).addScaledVector(direction, direction.x ? 1.25 : 0.42) };
}

export function createScene({ host, labels, theme, still }) {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true });
  const canvas = renderer.domElement;
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;
  host.appendChild(canvas);

  const scene = new Scene();
  const pmrem = new PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  const environment = pmrem.fromScene(room, 0.03);
  scene.environment = environment.texture;
  scene.environmentIntensity = 0.5;
  room.dispose();
  pmrem.dispose();

  const sky = new HemisphereLight("#cfe2ff", "#24406e", 0.35);
  const sun = new DirectionalLight("#fff1dc", 2.1);
  sun.position.set(3, 9, 5);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.normalBias = 0.04;
  renderer.shadowMap.autoUpdate = false; // the aircraft hardly turns: its shadow is drawn once
  renderer.shadowMap.needsUpdate = true;
  Object.assign(sun.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 1, far: 22 });
  const rim = new DirectionalLight("#6ea4ff", 1.6);
  rim.position.set(-7, 2, -6);
  scene.add(sky, sun, rim);

  const { aircraft, propeller } = buildAircraft();
  const airflow = buildAirflow();
  const forces = FORCES.map(buildForce);
  scene.add(aircraft, airflow.mesh, ...forces.map((f) => f.group));

  const camera = new PerspectiveCamera(26, 1, 1, 80);
  const point = new Vector3();
  let width = 1;
  let height = 1;
  let time = 0;
  let last = 0;
  let frame = 0;
  let running = false;
  const view = { yaw: 0, pitch: 0, toYaw: 0, toPitch: 0 };
  let drag = null;

  function setTheme(name) {
    const c = COLORS[name];
    airflow.uniforms.uSlow.value.set(c.slow);
    airflow.uniforms.uMid.value.set(c.mid);
    airflow.uniforms.uFast.value.set(c.fast);
    airflow.uniforms.uBase.value = c.base;
    airflow.uniforms.uGlow.value = c.glow;
    forces.forEach((f, i) => f.material.color.set(c[FORCES[i].pair]));
    renderer.toneMappingExposure = c.light;
    draw();
  }

  function resize() {
    width = host.clientWidth || 1;
    height = host.clientHeight || 1;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    airflow.uniforms.uSize.value.set(width, height);
    airflow.uniforms.uWidth.value = Math.max(1.5, Math.min(width / 260, 2.4));
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    draw();
  }

  function draw() {
    const t = still ? 60 : time;
    // A little life: the aircraft breathes in the air and the view drifts.
    aircraft.position.y = 0.05 * Math.sin(t * 0.9);
    aircraft.rotation.set(0.022 * Math.sin(t * 0.7), 0, 0.012 * Math.sin(t * 0.9 + 1));
    propeller.rotation.x = -t * 17;
    airflow.uniforms.uTime.value = t * 3.1;
    airflow.uniforms.uReveal.value = t * 14;

    const arrive = still ? 1 : ease(t / 2.2);
    const yaw = YAW + view.yaw + 0.09 * Math.sin(t * 0.22) + (1 - arrive) * 0.5;
    const pitch = PITCH + view.pitch + 0.025 * Math.sin(t * 0.31);
    const distance = Math.max(21.5, 31 / camera.aspect) * (1 + (1 - arrive) * 0.18);
    camera.position.set(
      CENTER.x + distance * Math.sin(yaw) * Math.cos(pitch),
      CENTER.y + distance * Math.sin(pitch),
      CENTER.z + distance * Math.cos(yaw) * Math.cos(pitch),
    );
    camera.lookAt(CENTER);
    camera.updateMatrixWorld();

    forces.forEach((f, i) => {
      const grown = still ? 1 : ease((t - 1.3 - i * 0.18) / 0.8);
      f.group.visible = grown > 0.01;
      f.group.scale.set(1, Math.max(grown, 0.01), 1);
      f.material.opacity = grown;
      const label = labels[FORCES[i].name];
      if (!label) return;
      point.copy(f.tip).project(camera);
      const x = Math.min(Math.max(((point.x + 1) / 2) * width, 34), width - 34);
      const y = Math.min(Math.max(((1 - point.y) / 2) * height, 16), height - 16);
      label.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
      label.style.opacity = grown;
    });
    renderer.render(scene, camera);
  }

  function tick(now) {
    const dt = Math.min((now - last) / 1000, 0.05);
    last = now;
    time += dt;
    const k = 1 - Math.exp(-dt * 5);
    view.yaw += (view.toYaw - view.yaw) * k;
    view.pitch += (view.toPitch - view.pitch) * k;
    draw();
    frame = requestAnimationFrame(tick);
  }

  function setRunning(on) {
    if (on === running || still) return;
    running = on;
    cancelAnimationFrame(frame);
    if (on) {
      last = performance.now();
      frame = requestAnimationFrame(tick);
    }
  }

  // Drag to look around the aircraft (up and down still scrolls the page on a phone).
  function onDown(event) {
    if (event.button) return;
    drag = { x: event.clientX, y: event.clientY, yaw: view.toYaw, pitch: view.toPitch };
    canvas.setPointerCapture(event.pointerId);
  }
  function onMove(event) {
    if (!drag) return;
    view.toYaw = drag.yaw - (event.clientX - drag.x) * 0.008;
    view.toPitch = Math.min(Math.max(drag.pitch + (event.clientY - drag.y) * 0.005, -0.55), 0.85);
    if (!running) { // paused or "reduce motion": follow the hand directly
      view.yaw = view.toYaw;
      view.pitch = view.toPitch;
      draw();
    }
  }
  function onUp() { drag = null; }
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onUp);

  setTheme(theme);
  const observer = new ResizeObserver(resize);
  observer.observe(host);
  resize();

  function dispose() {
    setRunning(false);
    observer.disconnect();
    scene.traverse((object) => {
      object.geometry?.dispose();
      if (object.material) {
        object.material.map?.dispose();
        object.material.roughnessMap?.dispose();
        object.material.dispose();
      }
    });
    environment.dispose();
    renderer.dispose();
    renderer.forceContextLoss();
    canvas.remove();
  }

  return { setTheme, setRunning, dispose };
}
