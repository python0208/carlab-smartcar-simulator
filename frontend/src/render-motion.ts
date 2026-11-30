/** Presentation interpolation only. Never generates physics or sensor poses. */
export type CarPose = {
  x: number; y: number; yaw: number; speed_mps: number;
  steering_rad: number; distance_m: number;
};

export type MotionSnapshot = { time: number; arrivedAt: number; car: CarPose };

export function shortestAngle(from: number, to: number): number {
  return Math.atan2(Math.sin(to - from), Math.cos(to - from));
}

export function interpolatePose(a: CarPose, b: CarPose, fraction: number): CarPose {
  const t = Math.max(0, Math.min(1, fraction));
  const lerp = (x: number, y: number) => x + (y - x) * t;
  return {
    x: lerp(a.x, b.x), y: lerp(a.y, b.y),
    yaw: a.yaw + shortestAngle(a.yaw, b.yaw) * t,
    speed_mps: lerp(a.speed_mps, b.speed_mps),
    steering_rad: lerp(a.steering_rad, b.steering_rad),
    distance_m: lerp(a.distance_m, b.distance_m),
  };
}

/** Delay by two network updates, interpolate between received states, never extrapolate. */
export function displayPose(history: MotionSnapshot[], now: number, delaySeconds = .08): CarPose | undefined {
  if (!history.length) return undefined;
  const latest = history[history.length - 1];
  const target = Math.min(latest.time, latest.time + (now - latest.arrivedAt) / 1000 - delaySeconds);
  if (target <= history[0].time) return { ...history[0].car };
  for (let i = 1; i < history.length; i++) {
    const after = history[i], before = history[i - 1];
    if (target <= after.time) {
      return interpolatePose(before.car, after.car, (target - before.time) / Math.max(.000001, after.time - before.time));
    }
  }
  return { ...latest.car };
}
