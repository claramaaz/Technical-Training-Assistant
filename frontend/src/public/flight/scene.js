// The airliner in the airflow, for the landing page. Loaded on its own (FlightScene.jsx), after the page.
import {
  ACESFilmicToneMapping, DirectionalLight, HemisphereLight, PCFShadowMap, PerspectiveCamera, PMREMGenerator,
  Scene, Vector3, WebGLRenderer,
} from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { buildAircraft } from "./aircraft.js";
import { buildAirflow } from "./airflow.js";
import { buildClouds } from "./clouds.js";

const LOOKS = {
  dark: { slow: "#3f6fd0", mid: "#7fc4ff", fast: "#ffc65c", base: 0.1, glow: 0.95, exposure: 0.95, cloud: "#4a74b8", clouds: 0.3 },
  light: { slow: "#3f6cb8", mid: "#1c78cf", fast: "#d97a00", base: 0.13, glow: 0.75, exposure: 1.12, cloud: "#ffffff", clouds: 0.95 },
};

const YAW = 0.8;    // seen from the front right, a little above
const PITCH = 0.2;
const WIDTH = 14.6; // of the aircraft in this view, for the framing
const LENS = 26;
const CENTER = new Vector3(0, 0.25, 0);
const MAX_PIXELS = 3.2e6;

const ease = (t) => 1 - (1 - Math.min(Math.max(t, 0), 1)) ** 3;

export function createScene({ host, theme, still }) {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  const canvas = renderer.domElement;
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;
  renderer.shadowMap.autoUpdate = false; // the aircraft hardly turns: its shadow is drawn once
  renderer.shadowMap.needsUpdate = true;
  host.appendChild(canvas);

  const scene = new Scene();
  const pmrem = new PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  const environment = pmrem.fromScene(room, 0.03);
  scene.environment = environment.texture;
  scene.environmentIntensity = 0.55;
  room.dispose();
  pmrem.dispose();

  const sun = new DirectionalLight("#fff1dc", 2.2);
  sun.position.set(4, 10, 7);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.normalBias = 0.03;
  Object.assign(sun.shadow.camera, { left: -8.5, right: 8.5, top: 8.5, bottom: -8.5, near: 1, far: 26 });
  const rim = new DirectionalLight("#6ea4ff", 1.8);
  rim.position.set(-8, 2, -6);
  scene.add(new HemisphereLight("#cfe2ff", "#24406e", 0.45), sun, rim);

  const { aircraft, animate } = buildAircraft();
  const airflow = buildAirflow();
  const clouds = buildClouds();
  scene.add(clouds.group, aircraft, airflow.mesh);

  const camera = new PerspectiveCamera(LENS, 1, 1, 120);
  const view = { yaw: 0, pitch: 0, toYaw: 0, toPitch: 0 };
  let distance = 28;
  let quality = 1;
  let slow = 0;
  let time = 0;
  let last = 0;
  let frame = 0;
  let running = false;
  let drag = null;

  function setTheme(name) {
    const look = LOOKS[name];
    airflow.uniforms.uSlow.value.set(look.slow);
    airflow.uniforms.uMid.value.set(look.mid);
    airflow.uniforms.uFast.value.set(look.fast);
    airflow.uniforms.uBase.value = look.base;
    airflow.uniforms.uGlow.value = look.glow;
    clouds.setLook(look.cloud, look.clouds);
    renderer.toneMappingExposure = look.exposure;
    draw();
  }

  function resize() {
    const width = host.clientWidth || 1;
    const height = host.clientHeight || 1;
    const sharp = Math.min(window.devicePixelRatio || 1, 2, Math.max(1, Math.sqrt(MAX_PIXELS / (width * height))));
    renderer.setPixelRatio(sharp * quality);
    renderer.setSize(width, height);
    airflow.uniforms.uSize.value.set(width, height);
    airflow.uniforms.uWidth.value = width < 700 ? 1.6 : 2.1;
    // The place of the aircraft comes from the style sheet (.flight): beside the words, or below them.
    const style = getComputedStyle(host);
    const focus = parseFloat(style.getPropertyValue("--focus")) || 0.5;
    airflow.uniforms.uFade.value.fromArray(style.getPropertyValue("--air-fade").split(",").map(Number));
    const span = parseFloat(style.getPropertyValue("--span")) || 0.9;
    camera.aspect = width / height;
    camera.setViewOffset(width, height, (0.5 - focus) * width, 0, width, height);
    distance = Math.max(21, WIDTH / (2 * Math.tan((LENS * Math.PI) / 360) * span * camera.aspect));
    draw();
  }

  function draw() {
    const t = still ? 60 : time;
    // A little life: the aircraft rides the air and the view drifts.
    aircraft.position.y = 0.07 * Math.sin(t * 0.7);
    aircraft.rotation.set(0.02 * Math.sin(t * 0.55), 0, 0.008 * Math.sin(t * 0.7 + 1));
    animate(t);
    clouds.animate(t);
    airflow.uniforms.uTime.value = t * 4;
    airflow.uniforms.uReveal.value = still ? 1000 : t * 17;

    const arrive = still ? 1 : ease(t / 2.6);
    const yaw = YAW + view.yaw + 0.07 * Math.sin(t * 0.2) + (1 - arrive) * 0.4;
    const pitch = PITCH + view.pitch + 0.02 * Math.sin(t * 0.29);
    const d = distance * (1 + (1 - arrive) * 0.22);
    camera.position.set(
      CENTER.x + d * Math.sin(yaw) * Math.cos(pitch),
      CENTER.y + d * Math.sin(pitch),
      CENTER.z + d * Math.cos(yaw) * Math.cos(pitch),
    );
    camera.lookAt(CENTER);
    renderer.render(scene, camera);
  }

  function tick(now) {
    const gap = (now - last) / 1000;
    const dt = Math.min(gap, 0.05);
    last = now;
    time += dt;
    const k = 1 - Math.exp(-dt * 5);
    view.yaw += (view.toYaw - view.yaw) * k;
    view.pitch += (view.toPitch - view.pitch) * k;
    draw();
    // A slow graphics card: fewer pixels instead of a jerky picture. 30 a second is fine (a browser
    // saving power does that), and a very long gap is a page in the background, not a slow card.
    if (gap > 0.04 && gap < 0.2) slow += 1;
    else slow = Math.max(0, slow - 1);
    if (slow > 45 && quality > 0.75) {
      quality -= 0.125;
      slow = 0;
      resize();
    }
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
    view.toYaw = drag.yaw - (event.clientX - drag.x) * 0.006;
    view.toPitch = Math.min(Math.max(drag.pitch + (event.clientY - drag.y) * 0.004, -0.5), 0.9);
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
