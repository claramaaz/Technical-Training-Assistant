// The air around the wing, as streamlines traced through a simple but real velocity field:
//   the free stream + a horseshoe vortex (the lift of the wing and its two wingtip vortices)
//   + a source at the nose and a sink at the tail (the air parting around the fuselage).
// So the upwash, the downwash and the wingtip vortices come out of the calculation; they are not drawn
// by hand. The lift is exaggerated to be easy to see: this is an illustration, not flight data.
import { BufferGeometry, Color, DoubleSide, Float32BufferAttribute, Mesh, ShaderMaterial, Vector2, Vector4 } from "three";
import { bodyAt, ENGINE, WING, wingAt } from "./aircraft.js";

const LIFT = 1.25;       // circulation, for a free stream of 1
const START = 13;
const END = -19;
const STEP = 0.1;
const TIP = wingAt(WING.halfSpan);
const TIP_X = TIP.lead - 0.6;
const TIP_Y = TIP.y + 0.55;  // the vortex leaves from the winglet
const TIP_Z = WING.halfSpan + 0.55;

function velocity(x, y, z) {
  let vx = -1;
  let vy = 0;
  let vz = 0;

  // Bound vortex along the span
  const w = wingAt(z);
  const dx = x - (w.lead - w.chord / 4); // follows the sweep of the wing
  const dy = y - w.y;
  const r2 = dx * dx + dy * dy;
  const reach = ((TIP_Z - z) / Math.hypot(TIP_Z - z, Math.sqrt(r2)) + (TIP_Z + z) / Math.hypot(TIP_Z + z, Math.sqrt(r2))) / 2;
  const bound = ((LIFT * 0.75) / (2 * Math.PI)) * reach / (r2 + 0.35);
  vx -= bound * dy;
  vy += bound * dx;

  // The two trailing vortices, one behind each wingtip
  const behind = TIP_X - x;
  for (const side of [1, -1]) {
    const ty = y - TIP_Y;
    const tz = z - side * TIP_Z;
    const d2 = ty * ty + tz * tz;
    const grown = 0.5 * (1 + behind / Math.sqrt(behind * behind + d2 + 0.05));
    const trail = (side * LIFT * grown) / (2 * Math.PI * (d2 + 0.035));
    vy += trail * tz;
    vz -= trail * ty;
  }

  // Fuselage
  for (const [sx, sy, m] of [[5.4, -0.1, 0.12], [-3.6, 0.1, -0.06], [-5.2, 0.25, -0.05]]) {
    const ax = x - sx;
    const ay = y - sy;
    const q = m / (ax * ax + ay * ay + z * z + 0.02) ** 1.5;
    vx += q * ax;
    vy += q * ay;
    vz += q * z;
  }
  return [vx, vy, vz];
}

// The field knows the wing and fuselage only roughly: keep each line just outside the real surfaces.
function keepOutside(p, above) {
  const body = bodyAt(p[0]);
  if (body) {
    const mid = (body.top + body.bottom) / 2;
    const ry = (body.top - body.bottom) / 2 + 0.07;
    const rz = body.halfWidth + 0.07;
    const d = Math.hypot((p[1] - mid) / ry, p[2] / rz);
    if (d < 1) {
      p[1] = mid + (p[1] - mid) / (d || 1);
      p[2] /= d || 1;
    }
  }
  const ey = p[1] - ENGINE.y;
  const ez = Math.abs(p[2]) - ENGINE.z;
  const er = Math.hypot(ey, ez);
  if (er < ENGINE.radius + 0.07 && p[0] < ENGINE.x + 0.15 && p[0] > ENGINE.x - ENGINE.length) {
    const out = (ENGINE.radius + 0.07) / (er || 1);
    p[1] = ENGINE.y + ey * out;
    p[2] = Math.sign(p[2]) * (ENGINE.z + ez * out);
  }
  if (Math.abs(p[2]) < WING.halfSpan + 0.1) {
    const w = wingAt(p[2]);
    const k = (w.lead + 0.1 - p[0]) / (w.chord + 0.1);
    if (k > 0 && k < 1) {
      const gap = w.chord * 0.24 * Math.sqrt(k) * (1 - k) + 0.05;
      if (above && p[1] < w.y + gap) p[1] = w.y + gap;
      if (!above && p[1] > w.y - gap) p[1] = w.y - gap;
    }
  }
}

function trace(y, z) {
  const line = [];
  const p = [START, y, z];
  let above = true;
  let time = 0;
  while (p[0] > END && line.length < 460) {
    const a = velocity(...p);
    const b = velocity(p[0] + a[0] * STEP * 0.5, p[1] + a[1] * STEP * 0.5, p[2] + a[2] * STEP * 0.5);
    line.push([p[0], p[1], p[2], time, Math.hypot(...b)]);
    for (let i = 0; i < 3; i += 1) p[i] += b[i] * STEP;
    time += STEP;
    const w = wingAt(p[2]);
    if (p[0] > w.lead + 0.1) above = p[1] > w.y; // which side of the wing this line will pass
    keepOutside(p, above);
  }
  for (let pass = 0; pass < 6; pass += 1) { // soften the places where a line was pushed out
    for (let i = 1; i < line.length - 1; i += 1) {
      for (let k = 0; k < 3; k += 1) line[i][k] = (line[i - 1][k] + 2 * line[i][k] + line[i + 1][k]) / 4;
    }
  }
  return line;
}

function seeds() {
  const list = [];
  for (let z = -7; z <= 7.01; z += 0.5) {
    const w = wingAt(z);
    list.push([w.y - 0.02, z, 1.1], [w.y + 0.42, z + 0.25, 0.7], [w.y - 0.75, z + 0.12, 0.5]);
  }
  for (let i = 0; i < 16; i += 1) { // around the fuselage
    const a = ((i + 0.5) / 16) * Math.PI * 2;
    const r = i % 2 ? 0.32 : 0.62;
    list.push([-0.12 + r * Math.sin(a), r * Math.cos(a), 0.85]);
  }
  for (const side of [1, -1]) { // the wingtip vortices
    for (let i = 0; i < 12; i += 1) {
      const a = (i / 12) * Math.PI * 2;
      const r = [0.16, 0.34, 0.55][i % 3];
      list.push([TIP_Y - 0.1 + r * Math.sin(a), side * (TIP_Z + r * Math.cos(a)), 1.2]);
    }
  }
  return list;
}

const vertexShader = `
  attribute vec3 aNext;
  attribute float aSide, aTime, aSpeed, aSeed, aWeight;
  uniform vec2 uSize;
  uniform float uWidth;
  varying float vSide, vTime, vSpeed, vSeed, vWeight, vX;
  varying vec2 vScreen;
  void main() {
    vec4 a = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    vec4 b = projectionMatrix * modelViewMatrix * vec4(aNext, 1.0);
    vec2 d = (b.xy / b.w - a.xy / a.w) * uSize;
    d = length(d) > 1e-5 ? normalize(d) : vec2(1.0, 0.0);
    float width = uWidth * clamp(26.0 / a.w, 0.55, 1.9);
    a.xy += vec2(-d.y, d.x) * aSide * width / uSize * a.w;
    vSide = aSide; vTime = aTime; vSpeed = aSpeed; vSeed = aSeed; vWeight = aWeight; vX = position.x;
    vScreen = a.xy / a.w * 0.5 + 0.5;
    gl_Position = a;
  }`;

const fragmentShader = `
  uniform float uTime, uBase, uGlow, uReveal;
  uniform vec3 uSlow, uMid, uFast;
  uniform vec4 uFade; // where the lines fade in: from the left (x to y) and from the top (z to w)
  varying vec2 vScreen;
  varying float vSide, vTime, vSpeed, vSeed, vWeight, vX;
  void main() {
    float head = fract((uTime - vTime) / 7.5 + vSeed);      // 0 just as a pulse arrives, then its tail
    float pulse = exp(-head * 6.0) * smoothstep(0.0, 0.012, head);
    float edge = 1.0 - smoothstep(0.35, 1.0, abs(vSide));
    float ends = smoothstep(${START.toFixed(1)}, 8.0, vX) * smoothstep(${END.toFixed(1)}, -7.0, vX);
    float shown = smoothstep(0.0, 2.5, uReveal - vTime);    // the lines are drawn in from the front
    float s = clamp((vSpeed - 0.9) / 0.26, 0.0, 1.0);
    vec3 color = s < 0.45 ? mix(uSlow, uMid, s / 0.45) : mix(uMid, uFast, (s - 0.45) / 0.55);
    float open = smoothstep(uFade.x, uFade.y, vScreen.x) * smoothstep(uFade.z, uFade.w, 1.0 - vScreen.y);
    float alpha = open * (uBase + uGlow * pulse) * vWeight * edge * ends * shown;
    gl_FragColor = vec4(color, min(alpha, 1.0));
    #include <colorspace_fragment>
  }`;

export function buildAirflow() {
  const data = { position: [], aNext: [], aSide: [], aTime: [], aSpeed: [], aSeed: [], aWeight: [] };
  const index = [];
  seeds().forEach(([y, z, weight], n) => {
    const line = trace(y, z);
    const seed = (n * 0.618034) % 1;
    line.forEach((p, i) => {
      const last = i === line.length - 1;
      const q = last ? p.map((v, k) => 2 * v - line[i - 1][k]) : line[i + 1];
      const at = data.aSide.length;
      for (const side of [-1, 1]) {
        data.position.push(p[0], p[1], p[2]);
        data.aNext.push(q[0], q[1], q[2]);
        data.aSide.push(side);
        data.aTime.push(p[3]);
        data.aSpeed.push(p[4]);
        data.aSeed.push(seed);
        data.aWeight.push(weight);
      }
      if (!last) index.push(at, at + 1, at + 2, at + 2, at + 1, at + 3);
    });
  });
  const geometry = new BufferGeometry();
  for (const [name, values] of Object.entries(data)) {
    geometry.setAttribute(name, new Float32BufferAttribute(values, name === "position" || name === "aNext" ? 3 : 1));
  }
  geometry.setIndex(index);
  const uniforms = {
    uSize: { value: new Vector2(1, 1) }, uWidth: { value: 2 }, uTime: { value: 0 }, uReveal: { value: 0 },
    uFade: { value: new Vector4(-1, 0, -1, 0) }, uBase: { value: 0.1 }, uGlow: { value: 0.9 },
    uSlow: { value: new Color() }, uMid: { value: new Color() }, uFast: { value: new Color() },
  };
  const material = new ShaderMaterial({ uniforms, vertexShader, fragmentShader, transparent: true, depthWrite: false, side: DoubleSide });
  const mesh = new Mesh(geometry, material);
  mesh.frustumCulled = false;
  return { mesh, uniforms };
}
