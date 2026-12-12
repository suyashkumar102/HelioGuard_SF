
import { describe, expect, it } from "vitest";
import { createSimulationClock, eruptionAt, rippleStrengthAt } from "../features/solar-system/simulationClock";

describe("landing solar scene clock", () => {
  it.each([0, 1, 10, 100])("advances at speed %i", speed => {
    const clock = createSimulationClock();
    clock.advance(0, speed);
    for (let i = 1; i <= 10; i++) clock.advance(i * 100, speed);
    expect(clock.advance(1000, speed).seconds).toBeCloseTo(speed);
  });

  it("preserves simulation phase on pause, speed changes and resume after hiding", () => {
    const clock = createSimulationClock();
    clock.advance(0, 100);
    const before = clock.advance(100, 100).seconds;
    expect(clock.advance(200, 0).seconds).toBe(before);
    expect(eruptionAt(clock.advance(300, 0).seconds)).toEqual(eruptionAt(before));
    clock.suspend();
    expect(clock.advance(60000, 10).seconds).toBe(before);
    expect(clock.advance(60100, 10).seconds).toBeCloseTo(before + 1);
  });

  it("bounds frame delta and computes eruption state directly after a jump", () => {
    const clock = createSimulationClock();
    clock.advance(0, 100);
    const direct = clock.advance(800, 100).seconds;
    expect(direct).toBe(10);
    const incremental = createSimulationClock();
    incremental.advance(0, 100);
    incremental.advance(50, 100);
    expect(eruptionAt(incremental.advance(100, 100).seconds)).toEqual(eruptionAt(direct));
    expect(eruptionAt(1400).opacity).toBe(0);
  });
});


it("reacts only when the simulated ripple reaches the planet at the right bearing", () => {
  const event = Array.from({ length: 18 * 20 }, (_, i) => eruptionAt(i / 20))
    .find(row => row.radius > 8 && row.waveOpacity > 0.1)!;
  expect(rippleStrengthAt(event, event.radius, event.longitude)).toBeGreaterThan(0);
  expect(rippleStrengthAt(event, event.radius + 2, event.longitude)).toBe(0);
  expect(rippleStrengthAt(event, event.radius, event.longitude + Math.PI)).toBe(0);
});