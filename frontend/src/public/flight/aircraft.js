// A light training aircraft built in code (no model file to download or license).
// Metres; x forward, y up, z to the right wing. The propeller shaft is at y = 0.
import {
  BufferGeometry, CanvasTexture, CircleGeometry, DoubleSide, Float32BufferAttribute, Group, LatheGeometry,
  Mesh, MeshBasicMaterial, MeshPhysicalMaterial, SphereGeometry, SRGBColorSpace, Vector2,
} from "three";

const WHITE = "#f3f6fb";
const NAVY = "#173c70";
const BLUE = "#4f86dd";
const AMBER = "#ffb638";
const GLASS = "#0b1728";

// Fuselage: x, half width, top, bottom.
const BODY = [
  [3.34, 0.27, 0.27, -0.29], [3.22, 0.4, 0.34, -0.42], [2.95, 0.51, 0.4, -0.54], [2.5, 0.57, 0.45, -0.63],
  [2.0, 0.6, 0.5, -0.68], [1.55, 0.63, 0.57, -0.71], [1.1, 0.65, 0.8, -0.72], [0.6, 0.66, 1.0, -0.72],
  [0.05, 0.66, 1.08, -0.7], [-0.6, 0.63, 1.05, -0.63], [-1.2, 0.55, 0.91, -0.51], [-2.0, 0.4, 0.66, -0.33],
  [-3.0, 0.25, 0.46, -0.13], [-4.0, 0.13, 0.34, 0.03], [-4.6, 0.04, 0.27, 0.13],
];
const X0 = BODY[0][0];
const X1 = BODY[BODY.length - 1][0];

// Wing: the leading edge from the root to the up-turned tip. The airflow uses the same numbers.
export const WING = { halfSpan: 5.35, rootLead: 1.15, tipLead: 0.8, rootChord: 1.55, tipChord: 0.85, rootY: -0.5, dihedral: 0.085 };

export function bodyAt(x) {
  if (x > X0 || x < X1) return null;
  let i = 0;
  while (i < BODY.length - 2 && BODY[i + 1][0] > x) i += 1;
  const [p0, p1, p2, p3] = [BODY[Math.max(i - 1, 0)], BODY[i], BODY[i + 1], BODY[Math.min(i + 2, BODY.length - 1)]];
  const h = p2[0] - p1[0];
  const t = (x - p1[0]) / h;
  const at = (k) => { // cubic through the stations, for unequal spacing
    const m1 = p1 === p0 ? (p2[k] - p1[k]) / h : (p2[k] - p0[k]) / (p2[0] - p0[0]);
    const m2 = p3 === p2 ? (p2[k] - p1[k]) / h : (p3[k] - p1[k]) / (p3[0] - p1[0]);
    const t2 = t * t;
    const t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * p1[k] + (t3 - 2 * t2 + t) * h * m1 + (3 * t2 - 2 * t3) * p2[k] + (t3 - t2) * h * m2;
  };
  return { halfWidth: at(1), top: at(2), bottom: at(3) };
}

export function wingAt(z) {
  const s = Math.min(Math.abs(z) / WING.halfSpan, 1);
  return {
    lead: WING.rootLead + (WING.tipLead - WING.rootLead) * s,
    chord: WING.rootChord + (WING.tipChord - WING.rootChord) * s,
    y: WING.rootY + Math.abs(z) * WING.dihedral,
  };
}

// Grid of points (rows x cols) to a smooth surface.
function surface(rows, cols, point) {
  const position = [];
  const uv = [];
  const index = [];
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      const p = point(r, c);
      position.push(p[0], p[1], p[2]);
      uv.push(p[3], p[4]);
      if (r && c) {
        const a = r * cols + c;
        index.push(a - cols - 1, a - 1, a - cols, a - cols, a - 1, a);
      }
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(position, 3));
  geometry.setAttribute("uv", new Float32BufferAttribute(uv, 2));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  // The first and last column are the same line in space: one normal, so there is no visible seam.
  const n = geometry.attributes.normal;
  for (let r = 0; r < rows; r += 1) {
    const a = r * cols;
    const b = a + cols - 1;
    const v = [n.getX(a) + n.getX(b), n.getY(a) + n.getY(b), n.getZ(a) + n.getZ(b)];
    const l = Math.hypot(...v) || 1;
    n.setXYZ(a, v[0] / l, v[1] / l, v[2] / l);
    n.setXYZ(b, v[0] / l, v[1] / l, v[2] / l);
  }
  return geometry;
}

function fuselage() {
  const rows = 130;
  const cols = 73;
  return surface(rows, cols, (r, c) => {
    const u = r / (rows - 1);
    const x = X0 + (X1 - X0) * u;
    const { halfWidth, top, bottom } = bodyAt(x);
    const a = (c / (cols - 1)) * Math.PI * 2; // 0 at the top
    const half = (top - bottom) / 2;
    const power = 2 / 2.35;
    const y = Math.sign(Math.cos(a)) * Math.abs(Math.cos(a)) ** power;
    const z = Math.sign(Math.sin(a)) * Math.abs(Math.sin(a)) ** power;
    const v = a / Math.PI; // the paint is the same on both sides
    return [x, (top + bottom) / 2 + half * y, halfWidth * z, u, v > 1 ? 2 - v : v];
  });
}

// A lifting surface: airfoil sections along a list of { at: leading edge, chord, thick, normal }.
function foil(stations, camber = 0) {
  const n = 26;
  const cols = 2 * n + 1;
  return surface(stations.length, cols, (r, c) => {
    const s = stations[r];
    const upper = c <= n;
    const t = Math.abs(c - n) / n;
    const k = (1 - Math.cos(t * Math.PI)) / 2; // closer together at the leading edge
    const half = 5 * s.thick * (0.2969 * Math.sqrt(k) - 0.126 * k - 0.3516 * k ** 2 + 0.2843 * k ** 3 - 0.1036 * k ** 4);
    const h = (camber * 4 * k * (1 - k) + (upper ? half : -half)) * s.chord;
    return [s.at[0] - k * s.chord, s.at[1] + s.normal[0] * h, s.at[2] + s.normal[1] * h, k, r / (stations.length - 1)];
  });
}

function wing(side) {
  const stations = [];
  for (let i = 0; i <= 24; i += 1) {
    const z = (WING.halfSpan * i) / 24;
    const w = wingAt(z);
    stations.push({ at: [w.lead, w.y, z * side], chord: w.chord, thick: 0.15 - 0.03 * (i / 24), normal: [1, -WING.dihedral * side] });
  }
  const tip = wingAt(WING.halfSpan);
  for (let i = 1; i <= 14; i += 1) { // the winglet: the section turns up along a curve, then sweeps back
    const t = i / 14;
    const angle = Math.min(t * 1.7, 1) * 1.25;
    const z = WING.halfSpan + 0.42 * Math.sin(angle) * Math.min(t * 1.7, 1) + 0.06 * t;
    const y = tip.y + 0.42 * (1 - Math.cos(angle)) + 0.5 * Math.max(0, t - 0.35);
    const round = t > 0.85 ? Math.sqrt(Math.max(0, 1 - ((t - 0.85) / 0.15) ** 2)) * 0.6 + 0.4 : 1;
    const chord = (tip.chord - 0.42 * t) * round;
    stations.push({ at: [tip.lead - 0.5 * t * t - (1 - round) * 0.12, y, z * side], chord, thick: 0.11 * (t === 1 ? 0.05 : 1), normal: [Math.cos(angle), -Math.sin(angle) * side] });
  }
  return foil(stations, 0.025);
}

function tail(side) {
  return foil(tapered((t) => ({ at: [-3.55 - 0.28 * t, 0.26 + 0.05 * t, 1.75 * t * side], chord: 0.95 - 0.35 * t, thick: 0.1, normal: [1, 0] })));
}

function fin() {
  return foil(tapered((t) => ({ at: [-3.05 - 1.02 * t ** 0.85, 0.36 + 1.5 * t, 0], chord: 1.42 - 0.78 * t, thick: 0.09, normal: [0, 1] })));
}

function tapered(station) { // rounded, closed tip
  const list = [];
  for (let i = 0; i <= 18; i += 1) {
    const t = i / 18;
    const s = station(t);
    const round = t > 0.88 ? Math.sqrt(1 - ((t - 0.88) / 0.12) ** 2) : 1;
    const chord = s.chord * (0.55 + 0.45 * round);
    list.push({ ...s, at: [s.at[0] - (s.chord - chord) * 0.6, s.at[1], s.at[2]], chord, thick: s.thick * Math.max(round, 0.03) });
  }
  return list;
}

function canvas(width, height, draw) {
  const el = document.createElement("canvas");
  el.width = width;
  el.height = height;
  draw(el.getContext("2d"), width, height);
  const texture = new CanvasTexture(el);
  texture.flipY = false;
  texture.anisotropy = 8;
  return texture;
}

function polygon(g, points, radius) {
  g.beginPath();
  points.forEach((p, i) => {
    const q = points[(i + 1) % points.length];
    const mid = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
    if (i === 0) g.moveTo(...mid);
    const r = points[(i + 2) % points.length];
    g.arcTo(q[0], q[1], (q[0] + r[0]) / 2, (q[1] + r[1]) / 2, radius);
  });
  g.closePath();
  g.fill();
}

// Paint of the fuselage: u runs from nose to tail, v from the roof (0) to the belly (1).
function bodyPaint() {
  const W = 2048;
  const H = 768;
  const at = ([x, v]) => [((x - X0) / (X1 - X0)) * W, v * H];
  const windows = [
    [[1.62, -0.3], [1.5, 0.12], [1.12, 0.385], [0.86, 0.3], [0.7, 0.1], [0.66, -0.3]],
    [[1.0, 0.4], [0.74, 0.3], [0.56, 0.17], [-0.2, 0.155], [-0.24, 0.415]],
    [[-0.36, 0.415], [-0.32, 0.155], [-0.95, 0.19], [-1.55, 0.38]],
  ];
  const drawWindows = (g, color) => {
    g.fillStyle = color;
    windows.forEach((w) => polygon(g, w.map(at), 26));
  };
  const color = canvas(W, H, (g) => {
    g.fillStyle = WHITE;
    g.fillRect(0, 0, W, H);
    const sweep = (v, fill) => { // a cheat line that climbs to the tail
      g.fillStyle = fill;
      g.beginPath();
      g.moveTo(...at([X0, v]));
      g.bezierCurveTo(...at([1.2, v + 0.04]), ...at([-1.6, v + 0.03]), ...at([X1, v - 0.5]));
      g.lineTo(W, H);
      g.lineTo(0, H);
      g.fill();
    };
    sweep(0.55, AMBER);
    sweep(0.572, WHITE);
    sweep(0.6, BLUE);
    sweep(0.66, NAVY);
    g.strokeStyle = "rgba(20, 40, 70, 0.28)"; // cowling and door
    g.lineWidth = 2.5;
    g.beginPath();
    g.moveTo(...at([1.95, 0]));
    g.lineTo(...at([1.95, 1]));
    g.stroke();
    g.beginPath();
    g.roundRect(...at([1.02, 0.14]), 330, 0.42 * H, 40);
    g.stroke();
    drawWindows(g, GLASS);
    g.fillStyle = GLASS; // air intakes
    g.beginPath();
    g.ellipse(...at([3.27, 0.5]), 13, 62, 0, 0, 7);
    g.fill();
  });
  color.colorSpace = SRGBColorSpace;
  const rough = canvas(W / 2, H / 2, (g) => {
    g.fillStyle = "rgb(0, 88, 0)";
    g.fillRect(0, 0, W, H);
    g.scale(0.5, 0.5);
    drawWindows(g, "rgb(0, 12, 0)");
  });
  return { color, rough };
}

// Paint of the wings: x is the chord, y the span (0 at the root).
function foilPaint({ tipFrom, hinge, splits }) {
  const texture = canvas(512, 1024, (g, W, H) => {
    g.fillStyle = WHITE;
    g.fillRect(0, 0, W, H);
    if (tipFrom < 1) {
      g.fillStyle = NAVY;
      g.fillRect(0, tipFrom * H, W, H);
      g.fillStyle = AMBER;
      g.fillRect(0, (tipFrom - 0.02) * H, W, 0.011 * H);
    }
    g.fillStyle = "rgba(20, 40, 70, 0.42)"; // hinge line of the flaps and ailerons
    const [from, to] = [splits[0], splits[splits.length - 1]];
    g.fillRect(hinge * W, from * H, 5, (to - from) * H);
    splits.forEach((s) => g.fillRect(hinge * W, s * H, W, 4));
  });
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

function discPaint() { // the blur of a turning propeller
  const texture = canvas(256, 256, (g) => {
    const ring = g.createRadialGradient(128, 128, 14, 128, 128, 127);
    ring.addColorStop(0, "rgba(190, 212, 245, 0.05)");
    ring.addColorStop(0.7, "rgba(190, 212, 245, 0.2)");
    ring.addColorStop(0.9, "rgba(190, 212, 245, 0.24)");
    ring.addColorStop(0.915, "rgba(255, 190, 80, 0.55)");
    ring.addColorStop(0.97, "rgba(255, 190, 80, 0.4)");
    ring.addColorStop(1, "rgba(255, 190, 80, 0)");
    g.fillStyle = ring;
    g.fillRect(0, 0, 256, 256);
  });
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

export function buildAircraft() {
  const aircraft = new Group();
  const paint = (options) => new MeshPhysicalMaterial({ roughness: 0.34, clearcoat: 0.9, clearcoatRoughness: 0.12, side: DoubleSide, ...options });
  const add = (geometry, material, parent = aircraft) => {
    const mesh = new Mesh(geometry, material);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh;
  };

  const body = bodyPaint();
  add(fuselage(), paint({ map: body.color, roughnessMap: body.rough, roughness: 1 }));

  const wingPaint = paint({ map: foilPaint({ tipFrom: 0.7, hinge: 0.74, splits: [0.09, 0.36, 0.6] }) });
  const tailPaint = paint({ map: foilPaint({ tipFrom: 2, hinge: 0.62, splits: [0.1, 0.92] }) });
  const finPaint = paint({ map: foilPaint({ tipFrom: 0.52, hinge: 0.66, splits: [0.12, 0.94] }) });
  [1, -1].forEach((side) => {
    add(wing(side), wingPaint);
    add(tail(side), tailPaint);
  });
  add(fin(), finPaint);

  // Landing gear: a leg and a streamlined wheel fairing.
  const white = paint({ color: WHITE });
  const dark = paint({ color: "#141a24", roughness: 0.8, clearcoat: 0 });
  const gear = (x, z, top, scale) => {
    const legs = [0, 0.5, 1].map((t) => ({
      at: [x + 0.12 - 0.05 * t, top + (-1.33 - top) * t, z * (0.55 + 0.45 * t ** 0.7)], chord: 0.24 - 0.06 * t, thick: 0.24, normal: [0, 1],
    }));
    add(foil(legs), white);
    const pant = add(new SphereGeometry(1, 28, 18), white);
    pant.scale.set(0.46 * scale, 0.2 * scale, 0.125 * scale);
    pant.position.set(x - 0.06, -1.36, z);
    const wheel = add(new SphereGeometry(0.17 * scale, 20, 14), dark);
    wheel.scale.z = 0.42;
    wheel.position.set(x + 0.04, -1.45, z);
  };
  gear(0.15, 1.2, -0.45, 1);
  gear(0.15, -1.2, -0.45, 1);
  gear(2.45, 0, -0.5, 0.86);

  // Propeller
  const propeller = new Group();
  propeller.position.x = 3.42;
  aircraft.add(propeller);
  const cone = [];
  for (let i = 0; i <= 16; i += 1) cone.push(new Vector2(0.255 * Math.sqrt(1 - (i / 16) ** 1.7), (i / 16) * 0.52));
  const spinner = add(new LatheGeometry(cone, 40), paint({ color: NAVY, roughness: 0.2, metalness: 0.4 }), propeller);
  spinner.rotation.z = -Math.PI / 2;
  spinner.position.x = -0.08;
  const bladePaint = paint({ color: "#1c2533", roughness: 0.45, transparent: true, opacity: 0.6 });
  for (let b = 0; b < 3; b += 1) {
    const blade = add(foil(Array.from({ length: 12 }, (_, i) => {
      const t = i / 11;
      const chord = 0.1 + 0.13 * Math.sin(Math.PI * Math.min(t * 0.8 + 0.12, 1)) * (t === 1 ? 0.3 : 1);
      return { at: [0.08 + chord * 0.3, 0.12 + 0.93 * t, 0], chord, thick: 0.5 - 0.3 * t, normal: [0, 1] };
    })), bladePaint, propeller);
    blade.rotation.x = (b * Math.PI * 2) / 3;
    blade.castShadow = false;
  }
  const disc = new Mesh(new CircleGeometry(1.08, 64), new MeshBasicMaterial({ map: discPaint(), transparent: true, depthWrite: false, side: DoubleSide }));
  disc.rotation.y = Math.PI / 2;
  disc.position.x = 0.06;
  propeller.add(disc);

  return { aircraft, propeller };
}
