
const MAX_FRAME_SECONDS = 0.1;
const TAU = 2 * Math.PI;

export function createSimulationClock() {
  let seconds = 0;
  let previous: number | null = null;

  return {
    advance(now: number, speed: number) {
      const delta = previous === null ? 0 : Math.max(0, Math.min((now - previous) / 1000, MAX_FRAME_SECONDS));
      previous = now;
      seconds += delta * speed;
      return { seconds, delta };
    },
    suspend() {
      previous = null;
    },
  };
}

function hash(seed: number) {
  const n = Math.imul(seed ^ 0x41c64e6d, 0x9e3779b1);
  return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
}

export function seededRandom(seed: number) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let value = Math.imul(state ^ (state >>> 15), state | 1);
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61);
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

export function eruptionAt(seconds: number) {
  const interval = 18;
  const window = Math.floor(seconds / interval);
  const phase = seconds % interval;
  const age = phase - (5 + 4 * hash(window));
  const active = age > 0 && age < 3;
  return {
    age: active ? age : 0,
    loopFade: Math.min(1, phase * .85, (interval - phase) * .85),
    flash: active ? Math.min(1, age * 3.5) * Math.exp(-age * 1.45) * Math.min(1, (3 - age) * 3) : 0,
    radius: 2.9 + Math.max(0, age) * 2.15,
    waveOpacity: age > 0 && age < 8 ? 0.44 * Math.min(1, age * 2) * (1 - age / 8) : 0,
    longitude: TAU * hash(window + 31337),
    opacity: active ? Math.sin(age * Math.PI / 3) * 0.72 : 0,
  };
}


export function rippleStrengthAt(event: ReturnType<typeof eruptionAt>, radius: number, longitude: number) {
  const radial = Math.max(0, 1 - Math.abs(radius - event.radius) / 1.6);
  const angular = Math.max(0, (Math.cos(longitude - event.longitude) - 0.72) / 0.28);
  return radial * angular * event.waveOpacity / 0.44;
}
