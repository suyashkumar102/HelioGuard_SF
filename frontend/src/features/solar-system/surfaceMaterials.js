
import { Color, DataTexture, LinearFilter } from "three";

const bands = {
  jupiter: ["#c28961", "#e0c3a5", "#8f604b"],
  saturn: ["#ba9366", "#ead2a0", "#9d805f"],
  venus: ["#bb7d43", "#e3bc83", "#f0c589"],
};

export function planetSurface(spec) {
  const width = 128;
  const height = 64;
  const pixels = new Uint8Array(width * height * 4);
  const palette = bands[spec.id]?.map(color => new Color(color));
  const base = new Color(spec.color);
  const color = new Color();

  for (let row = 0; row < height; row++) {
    for (let col = 0; col < width; col++) {
      const latitude = row / height;
      const longitude = col / width * Math.PI * 2;
      const patch = Math.sin(longitude * 8 + 41 * latitude) * Math.sin(longitude * 3 - 31 * latitude);
      if (palette) {
        const stripe = Math.sin(latitude * 32 + Math.sin(longitude * 2) * 0.34);
        color.copy(palette[0]).lerp(stripe > 0 ? palette[1] : palette[2], Math.abs(stripe) * 0.91);
        color.multiplyScalar(0.95 + 0.075 * patch);
      } else {
        const rocky = ["mercury", "mars"].includes(spec.id);
        const detail = rocky ? 0.24 : 0.08;
        color.copy(base).multiplyScalar(0.93 + patch * detail + 0.11 * Math.cos(latitude * 21));
      }
      const i = (row * width + col) * 4;
      pixels[i] = Math.min(255, color.r * 255);
      pixels[i + 1] = Math.min(255, color.g * 255);
      pixels[i + 2] = Math.min(255, color.b * 255);
      pixels[i + 3] = 255;
    }
  }
  return texture(pixels, width, height);
}

export function ringSurface() {
  const width = 128;
  const pixels = new Uint8Array(width * 4);
  for (let i = 0; i < width; i++) {
    const division = (i > 70 && i < 79) || (i > 102 && i < 105);
    const fineBands = 0.8 + Math.cos(i * 0.46) * 0.12;
    pixels[i * 4] = 235 * fineBands;
    pixels[i * 4 + 1] = 207 * fineBands;
    pixels[i * 4 + 2] = 158 * fineBands;
    pixels[i * 4 + 3] = division ? 14 : 182 + 45 * Math.sin(i * 0.17);
  }
  return texture(pixels, width, 1);
}

function texture(pixels, width, height) {
  const result = new DataTexture(pixels, width, height);
  result.magFilter = LinearFilter;
  result.minFilter = LinearFilter;
  result.needsUpdate = true;
  return result;
}
