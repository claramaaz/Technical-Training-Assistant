// A twin-engine airliner built in code (no model file to download or license), in FlightWise colours.
// One unit is about 3 metres; x forward, y up, z to the right wing. The axis of the cabin is y = 0.
// It is a generic airliner with typical proportions, not a particular Boeing or Airbus.
import {
  AdditiveBlending, BufferGeometry, CanvasTexture, CircleGeometry, DoubleSide, Float32BufferAttribute, Group,
  LatheGeometry, Mesh, MeshBasicMaterial, MeshPhysicalMaterial, SphereGeometry, Sprite, SpriteMaterial,
  SRGBColorSpace, Vector2,
} from "three";

const WHITE = "#f4f7fc";
const NAVY = "#143566";
const BLUE = "#3f7ade";
const SKY = "#8db4f5";
const AMBER = "#ffb638";
const GLASS = "#0a1526";

const NOSE = 6.4;
const TAIL = -6.6;
const RADIUS = 0.66;

// The airflow uses the same shapes as the model.
export const WING = { halfSpan: 5.6 };
export const ENGINE = { x: 2.05, y: -0.77, z: 1.95, length: 1.45, radius: 0.37 };

export function bodyAt(x) {
  if (x > NOSE || x < TAIL) return null;
  const n = Math.min((NOSE - x) / 2.3, 1);          // 0 at the tip of the nose, 1 where the cabin starts
  const t = Math.max((-2.5 - x) / (-2.5 - TAIL), 0); // 0 where the tail cone starts, 1 at its end
  const round = (1 - (1 - n) ** 2.1) ** 0.62;
  const droop = -0.2 * (1 - n) ** 2;
  const cone = t * t * (3 - 2 * t) * 0.55 + t * 0.45;
  return {
    halfWidth: RADIUS * round * (1 - 0.87 * cone ** 1.15),
    top: droop + RADIUS * (1 - (1 - n) ** 1.75) ** 0.8 + 0.001 - 0.18 * t ** 2,
    bottom: droop - RADIUS * round + 1.0 * cone,
  };
}

export function wingAt(z) {
  const s = Math.min(Math.abs(z), WING.halfSpan);
  const lead = 1.75 - 0.53 * s;
  const kink = 1.9;
  const back = s < kink ? -0.85 : -0.85 - ((s - kink) / (WING.halfSpan - kink)) * 0.92; // trailing edge
  return { lead, chord: lead - back, y: -0.44 + 0.1 * s };
}

// Grid of points (rows x cols) to a smooth surface.
function surface(rows, cols, point, closed = true) {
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
  if (!closed) return geometry;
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

function bodyPoint(x, a, grow = 0) { // a: 0 at the roof, a quarter turn at the right side
  const { halfWidth, top, bottom } = bodyAt(x);
  return [x, (top + bottom) / 2 + ((top - bottom) / 2 + grow) * Math.cos(a), (halfWidth + grow) * Math.sin(a)];
}

function fuselage() {
  const rows = 170;
  const cols = 81;
  return surface(rows, cols, (r, c) => {
    const s = r / (rows - 1);
    const u = s < 0.3 ? 0.18 * (s / 0.3) ** 2 : 0.18 + 0.82 * ((s - 0.3) / 0.7); // finer at the nose
    const a = (c / (cols - 1)) * Math.PI * 2;
    const v = a / Math.PI;
    return [...bodyPoint(NOSE + (TAIL - NOSE) * u, a), u, v > 1 ? 2 - v : v]; // both sides have the same paint
  });
}

// A lifting surface: airfoil sections along a list of { at: leading edge, chord, thick, normal }.
function foil(stations, camber = 0) {
  const n = 24;
  return surface(stations.length, 2 * n + 1, (r, c) => {
    const s = stations[r];
    const t = Math.abs(c - n) / n;
    const k = (1 - Math.cos(t * Math.PI)) / 2; // closer together at the leading edge
    const half = 5 * s.thick * (0.2969 * Math.sqrt(k) - 0.126 * k - 0.3516 * k ** 2 + 0.2843 * k ** 3 - 0.1036 * k ** 4);
    const h = (camber * 4 * k * (1 - k) + (c <= n ? half : -half)) * s.chord;
    return [s.at[0] - k * s.chord, s.at[1] + s.normal[0] * h, s.at[2] + s.normal[1] * h, k, s.v ?? r / (stations.length - 1)];
  });
}

function wing(side) {
  const stations = [];
  for (let i = 0; i <= 40; i += 1) {
    const z = (WING.halfSpan * i) / 40;
    const w = wingAt(z);
    stations.push({ at: [w.lead, w.y, z * side], chord: w.chord, thick: 0.135 - 0.035 * (i / 40), normal: [1, -0.1 * side], v: 0.85 * (i / 40) });
  }
  // The blended winglet: the section turns up along an arc, then runs straight and sweeps back.
  const tip = wingAt(WING.halfSpan);
  let y = tip.y;
  let z = WING.halfSpan;
  const steps = 22;
  for (let i = 1; i <= steps; i += 1) {
    const t = i / steps;
    const angle = 0.1 + Math.min(t / 0.45, 1) * 1.28;
    y += (1.25 / steps) * Math.sin(angle);
    z += (1.25 / steps) * Math.cos(angle);
    const round = t > 0.86 ? Math.sqrt(1 - ((t - 0.86) / 0.14) ** 2) : 1;
    const full = tip.chord - 0.3 * t;
    const chord = full * (0.5 + 0.5 * round);
    stations.push({
      at: [tip.lead - 0.12 * t - 0.62 * t * t - (full - chord) * 0.6, y, z * side], chord, thick: 0.1 * Math.max(round, 0.04),
      normal: [Math.cos(angle), -Math.sin(angle) * side], v: 0.85 + 0.15 * t,
    });
  }
  return foil(stations, 0.018);
}

function tapered(station, steps = 24) { // rounded, closed tip
  const list = [];
  for (let i = 0; i <= steps; i += 1) {
    const t = i / steps;
    const s = station(t);
    const round = t > 0.93 ? Math.sqrt(1 - ((t - 0.93) / 0.07) ** 2) : 1;
    const chord = s.chord * (0.6 + 0.4 * round);
    list.push({ ...s, at: [s.at[0] - (s.chord - chord) * 0.6, s.at[1], s.at[2]], chord, thick: s.thick * Math.max(round, 0.03), v: t });
  }
  return foil(list);
}

const stabilizer = (side) => tapered((t) => ({ at: [-4.95 - 1.28 * t, 0.3 + 0.24 * t, 2.2 * t * side], chord: 1.25 - 0.78 * t, thick: 0.1, normal: [1, 0] }));

const fin = () => tapered((t) => {
  const fillet = 0.85 * Math.max(0, 1 - t / 0.17) ** 2; // the dorsal fin at its foot
  return { at: [-4.0 - 1.72 * t + fillet, 0.42 + 2.2 * t, 0], chord: 1.98 - 1.22 * t + fillet, thick: 0.095, normal: [0, 1] };
}, 40);

function canvas(width, height, draw, isColor = true) {
  const el = document.createElement("canvas");
  el.width = width;
  el.height = height;
  draw(el.getContext("2d"), width, height);
  const texture = new CanvasTexture(el);
  texture.flipY = false;
  texture.anisotropy = 8;
  if (isColor) texture.colorSpace = SRGBColorSpace;
  return texture;
}

// Paint of the fuselage: u runs from nose to tail, v from the roof (0) to the belly (1).
function bodyPaint() {
  const W = 4096;
  const H = 1024;
  const X = (x) => ((x - NOSE) / (TAIL - NOSE)) * W;
  const cockpit = [
    [[5.86, 0.012], [5.87, 0.17], [5.58, 0.15], [5.5, 0.012]],
    [[5.86, 0.195], [5.77, 0.315], [5.4, 0.3], [5.54, 0.175]],
    [[5.72, 0.335], [5.52, 0.385], [5.22, 0.37], [5.32, 0.32]],
  ];
  const drawGlass = (g, color, frame) => {
    g.fillStyle = color;
    g.lineJoin = "round";
    cockpit.forEach((shape) => {
      g.beginPath();
      shape.forEach(([x, v], i) => g[i ? "lineTo" : "moveTo"](X(x), v * H));
      g.closePath();
      if (frame) {
        g.lineWidth = 16;
        g.strokeStyle = frame;
        g.stroke();
      }
      g.fill();
    });
    for (let x = 4.35; x > -4.35; x -= 0.172) { // cabin windows
      if (frame) {
        g.fillStyle = frame;
        g.beginPath();
        g.roundRect(X(x) - 16, 0.414 * H - 30, 32, 60, 15);
        g.fill();
        g.fillStyle = color;
      }
      g.beginPath();
      g.roundRect(X(x) - 11, 0.414 * H - 24, 22, 48, 11);
      g.fill();
    }
  };
  const color = canvas(W, H, (g) => {
    g.fillStyle = WHITE;
    g.fillRect(0, 0, W, H);
    const sweep = (drop, fill) => { // the belly colour climbs over the tail
      g.fillStyle = fill;
      g.beginPath();
      g.moveTo(X(NOSE), (0.7 + drop) * H);
      g.bezierCurveTo(X(2.5), (0.72 + drop) * H, X(-1.6), (0.78 + drop) * H, X(-3.35 - drop * 6), -0.02 * H);
      g.lineTo(W, -10);
      g.lineTo(W, H);
      g.lineTo(0, H);
      g.fill();
    };
    sweep(0, AMBER);
    sweep(0.014, SKY);
    sweep(0.045, BLUE);
    sweep(0.085, NAVY);
    g.strokeStyle = "rgba(25, 45, 80, 0.4)"; // doors and overwing exits
    g.lineWidth = 3;
    [[4.86, 0.3, 0.27, 96], [-4.72, 0.3, 0.27, 90], [0.62, 0.355, 0.13, 62], [0.1, 0.355, 0.13, 62]].forEach(([x, v, h, w]) => {
      g.beginPath();
      g.roundRect(X(x) - w / 2, v * H, w, h * H, 16);
      g.stroke();
    });
    drawGlass(g, GLASS, "rgba(120, 138, 165, 0.75)");
  });
  const rough = canvas(W / 2, H / 2, (g) => {
    g.fillStyle = "rgb(0, 78, 0)";
    g.fillRect(0, 0, W, H);
    g.scale(0.5, 0.5);
    drawGlass(g, "rgb(0, 14, 0)");
  }, false);
  return { color, rough };
}

// Paint of the wings: x is the chord, y the span (0 at the root).
const wingPaint = () => canvas(512, 2048, (g, W, H) => {
  g.fillStyle = "#dde4ee";
  g.fillRect(0, 0, W, H);
  g.fillStyle = "#f7f9fc"; // bare metal leading edge
  g.fillRect(0, 0, 0.09 * W, 0.86 * H);
  const line = "rgba(30, 50, 85, 0.4)";
  g.fillStyle = line;
  g.fillRect(0.13 * W, 0.1 * H, 3, 0.73 * H);  // slats
  [0.27, 0.42, 0.57, 0.71].forEach((v) => g.fillRect(0, v * H, 0.13 * W, 4));
  g.fillRect(0.72 * W, 0.1 * H, 4, 0.72 * H);  // flaps and aileron
  [0.1, 0.288, 0.6, 0.82].forEach((v) => g.fillRect(0.72 * W, v * H, W, 5));
  g.fillStyle = "rgba(30, 50, 85, 0.13)";      // spoilers
  [0.32, 0.385, 0.45, 0.515].forEach((v) => g.fillRect(0.56 * W, v * H, 0.145 * W, 0.058 * H));
  g.fillStyle = NAVY;                          // winglet
  g.fillRect(0, 0.895 * H, W, H);
  g.fillStyle = AMBER;
  g.fillRect(0, 0.882 * H, W, 0.013 * H);
});

const stabilizerPaint = () => canvas(256, 512, (g, W, H) => {
  g.fillStyle = "#e6ebf3";
  g.fillRect(0, 0, W, H);
  g.fillStyle = "rgba(30, 50, 85, 0.4)";
  g.fillRect(0.68 * W, 0.12 * H, 3, 0.82 * H);
});

const finPaint = () => canvas(1024, 1024, (g, W, H) => { // the wing feathers of the FlightWise logo
  g.fillStyle = NAVY;
  g.fillRect(0, 0, W, H);
  const feather = (y, fill) => {
    g.fillStyle = fill;
    g.beginPath();
    g.moveTo(0.1 * W, (y - 0.03) * H);
    g.bezierCurveTo(0.35 * W, (y + 0.01) * H, 0.7 * W, (y + 0.08) * H, 1.02 * W, (y + 0.25) * H);
    g.bezierCurveTo(0.95 * W, (y + 0.05) * H, 0.5 * W, (y - 0.09) * H, 0.1 * W, (y - 0.03) * H);
    g.fill();
  };
  feather(0.3, BLUE);
  feather(0.46, SKY);
  feather(0.62, AMBER);
  g.fillStyle = "rgba(4, 12, 30, 0.5)"; // rudder
  g.fillRect(0.7 * W, 0.1 * H, 4, 0.82 * H);
});

const titlePaint = () => canvas(1024, 192, (g, W, H) => {
  g.fillStyle = NAVY;
  g.font = '700 150px "Inter Variable", Inter, system-ui, sans-serif';
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.fillText("FlightWise", W / 2, H / 2 + 8, W * 0.96);
});

const fanPaint = () => canvas(512, 512, (g) => {
  g.translate(256, 256);
  g.fillStyle = "#0b111c";
  g.beginPath();
  g.arc(0, 0, 256, 0, 7);
  g.fill();
  for (let i = 0; i < 22; i += 1) { // swept blades
    g.rotate((Math.PI * 2) / 22);
    const metal = g.createLinearGradient(0, -20, 0, 48);
    metal.addColorStop(0, "#a7b4c8");
    metal.addColorStop(1, "#2b364a");
    g.fillStyle = metal;
    g.beginPath();
    g.moveTo(60, -6);
    g.quadraticCurveTo(160, -30, 252, 8);
    g.lineTo(246, 48);
    g.quadraticCurveTo(150, 4, 60, 10);
    g.fill();
  }
  g.fillStyle = "#1b2536"; // spinner with its white spiral
  g.beginPath();
  g.arc(0, 0, 74, 0, 7);
  g.fill();
  g.strokeStyle = "#f4f7fc";
  g.lineWidth = 11;
  g.lineCap = "round";
  g.beginPath();
  for (let a = 0; a < 4.6; a += 0.1) g.lineTo(Math.cos(a) * (12 + a * 10), Math.sin(a) * (12 + a * 10));
  g.stroke();
});

const glowPaint = () => canvas(64, 64, (g) => {
  const glow = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  glow.addColorStop(0, "rgba(255, 255, 255, 1)");
  glow.addColorStop(0.18, "rgba(255, 255, 255, 0.6)");
  glow.addColorStop(1, "rgba(255, 255, 255, 0)");
  g.fillStyle = glow;
  g.fillRect(0, 0, 64, 64);
});

export function buildAircraft() {
  const aircraft = new Group();
  const paint = (options) => new MeshPhysicalMaterial({ roughness: 0.32, clearcoat: 0.9, clearcoatRoughness: 0.1, side: DoubleSide, ...options });
  const add = (geometry, material, parent = aircraft) => {
    const mesh = new Mesh(geometry, material);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh;
  };

  const body = bodyPaint();
  add(fuselage(), paint({ map: body.color, roughnessMap: body.rough, roughness: 1 }));
  const wings = paint({ map: wingPaint(), roughness: 0.38 });
  const stabilizers = paint({ map: stabilizerPaint(), roughness: 0.38 });
  const white = paint({ color: WHITE });
  const belly = paint({ color: NAVY });
  const pale = paint({ color: "#dde4ee" });
  const metal = paint({ color: "#d5dce6", metalness: 0.95, roughness: 0.18, clearcoat: 0 });
  const dark = paint({ color: "#2a3140", metalness: 0.7, roughness: 0.45, clearcoat: 0 });
  add(fin(), paint({ map: finPaint() }));

  const fairing = add(new SphereGeometry(1, 40, 24), belly); // where the wings meet the body
  fairing.scale.set(2.15, 0.4, 0.66);
  fairing.position.set(0.25, -0.42, 0);

  const title = new MeshBasicMaterial({ map: titlePaint(), transparent: true, depthWrite: false });
  title.color.set("#dfe5ee");
  const nacelle = [[0.36, 0.272], [0.2, 0.278], [0.07, 0.292], [0.01, 0.318], [0, 0.332]];
  const cowl = [[0, 0.332], [0.02, 0.35], [0.08, 0.367], [0.3, 0.382], [0.62, 0.382], [0.95, 0.355], [1.25, 0.305], [1.45, 0.268], [1.44, 0.255], [1.15, 0.25]];
  const core = [[1.1, 0.2], [1.45, 0.195], [1.72, 0.15], [1.72, 0.12], [1.95, 0.02]];
  const lathe = (points) => new LatheGeometry(points.map(([along, r]) => new Vector2(r, -along)), 56);
  const lip = [...nacelle.slice(1), ...cowl.slice(1, 3)];
  const fanDisc = new MeshBasicMaterial({ map: fanPaint() });
  const fans = [];

  [1, -1].forEach((side) => {
    add(wing(side), wings);
    add(stabilizer(side), stabilizers);

    // The name above the windows, readable from both sides
    add(surface(24, 8, (r, c) => {
      const s = r / 23;
      const v = c / 7;
      return [...bodyPoint(1.55 + 2.55 * s, (0.225 + 0.125 * v) * Math.PI * side, 0.006), side > 0 ? s : 1 - s, v];
    }, false), title).castShadow = false;
    title.side = DoubleSide;

    [2.75, 3.75, 4.65].forEach((z) => { // flap track fairings
      const w = wingAt(z);
      const pod = add(new SphereGeometry(1, 18, 12), pale);
      pod.scale.set(0.36, 0.065, 0.05);
      pod.position.set(w.lead - w.chord * 0.92, w.y - 0.05, z * side);
    });

    const engine = new Group();
    engine.position.set(ENGINE.x, ENGINE.y, ENGINE.z * side);
    aircraft.add(engine);
    const turn = (mesh) => { mesh.rotation.z = -Math.PI / 2; return mesh; };
    turn(add(lathe(nacelle), dark, engine));
    turn(add(lathe(cowl), belly, engine));
    turn(add(lathe(lip), metal, engine)).scale.set(1.006, 1.006, 1.006);
    turn(add(lathe(core), dark, engine));
    const fan = new Mesh(new CircleGeometry(0.275, 48), fanDisc);
    fan.rotation.y = Math.PI / 2;
    fan.position.x = -0.27;
    const spin = new Group();
    spin.add(fan);
    engine.add(spin);
    fans.push(spin);
    // Pylon
    add(foil([[-0.36, 0.33, 1.35], [-0.75, 0.62, 1.75]].map(([x, y, chord]) => ({ at: [x, y, 0], chord, thick: 0.085, normal: [0, 1] }))), white, engine);
  });

  // Position lights: red on the left wing, green on the right, a white flash about once a second.
  const glow = glowPaint();
  const light = (color, size, x, y, z) => {
    const sprite = new Sprite(new SpriteMaterial({ map: glow, color, transparent: true, depthWrite: false, blending: AdditiveBlending, toneMapped: false }));
    sprite.scale.setScalar(size);
    sprite.position.set(x, y, z);
    aircraft.add(sprite);
    return sprite;
  };
  const tip = wingAt(WING.halfSpan);
  light("#3dff9a", 0.34, tip.lead + 0.06, tip.y + 0.03, WING.halfSpan);
  light("#ff4a4a", 0.34, tip.lead + 0.06, tip.y + 0.03, -WING.halfSpan);
  const strobes = [
    light("#ffffff", 0.95, tip.lead - tip.chord, tip.y + 0.05, WING.halfSpan + 0.1),
    light("#ffffff", 0.95, tip.lead - tip.chord, tip.y + 0.05, -WING.halfSpan - 0.1),
  ];

  function animate(t) {
    fans.forEach((fan) => { fan.rotation.x = -t * 9; });
    const beat = (t % 1.3) / 1.3;
    strobes.forEach((s) => { s.material.opacity = Math.exp(-(((beat - 0.5) / 0.035) ** 2)); });
  }

  return { aircraft, animate };
}
