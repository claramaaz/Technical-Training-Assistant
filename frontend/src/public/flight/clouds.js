// Soft clouds that drift past, below and behind the aircraft: they give the speed.
import { CanvasTexture, Color, Group, Sprite, SpriteMaterial, SRGBColorSpace } from "three";

const FRONT = 22;
const LENGTH = 52;

function cloudTexture(random) {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 256;
  const g = canvas.getContext("2d");
  for (let i = 0; i < 46; i += 1) { // many faint puffs, flatter and denser toward the middle
    const a = random() * Math.PI * 2;
    const r = random() ** 0.7;
    const x = 256 + Math.cos(a) * r * 165;
    const y = 138 + Math.sin(a) * r * 50 - (1 - r) * 22;
    const size = 26 + (1 - r) * 62 * (0.6 + random() * 0.4);
    const puff = g.createRadialGradient(x, y, 0, x, y, size);
    puff.addColorStop(0, "rgba(255, 255, 255, 0.2)");
    puff.addColorStop(1, "rgba(255, 255, 255, 0)");
    g.fillStyle = puff;
    g.fillRect(0, 0, 512, 256);
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

export function buildClouds() {
  let seed = 7;
  const random = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }; // the same sky each time
  const textures = [0, 1, 2].map(() => cloudTexture(random));
  const group = new Group();
  const clouds = Array.from({ length: 13 }, (_, i) => {
    const sprite = new Sprite(new SpriteMaterial({ map: textures[i % 3], transparent: true, depthWrite: false, toneMapped: false }));
    const size = 7 + random() * 9;
    sprite.scale.set(size, size * 0.42, 1);
    const far = random();
    sprite.position.set(0, -6.5 + random() * (2 + far * 9), 1 - far * 24);
    sprite.renderOrder = -1;
    group.add(sprite);
    return { sprite, start: ((i + random() * 0.6) / 13) * LENGTH, speed: 1.5 - far * 0.7 };
  });
  const color = new Color();
  let strength = 0.5;

  return {
    group,
    setLook(value, opacity) {
      color.set(value);
      strength = opacity;
      clouds.forEach(({ sprite }) => sprite.material.color.copy(color));
    },
    animate(t) {
      clouds.forEach(({ sprite, start, speed }) => {
        const way = (start + t * speed) % LENGTH;
        sprite.position.x = FRONT - way;
        sprite.material.opacity = strength * Math.min(way / 8, (LENGTH - way) / 8, 1);
      });
    },
  };
}
