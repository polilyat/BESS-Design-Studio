import type { CadVector, PointMm } from './contracts';

export type CadPlacement = { positionMm: CadVector; worldDelta: PointMm };

function targetAxis(origin: number, delta: number, gridMm?: number) {
  if (delta === 0) return origin;
  const target = origin + delta;
  if (gridMm === undefined) return target;
  const gridUnits = Math.abs(target) / gridMm;
  return Number.isFinite(gridUnits) ? Math.sign(target) * Math.round(gridUnits) * gridMm : target;
}

export function cadPlanPlacement(
  local: CadVector, world: CadVector, pointerDelta: PointMm, parentYawDeg: number, gridMm?: number,
): CadPlacement {
  const xMm = targetAxis(world[0], pointerDelta.xMm, gridMm) - world[0];
  const yMm = targetAxis(world[1], pointerDelta.yMm, gridMm) - world[1];
  const radians = parentYawDeg * Math.PI / 180;
  const cosine = Math.cos(radians);
  const sine = Math.sin(radians);
  // Cardinal axes should stay exact even when the other axis moves a large distance.
  const c = Math.abs(cosine) < 1e-14 ? 0 : cosine;
  const s = Math.abs(sine) < 1e-14 ? 0 : sine;
  return {
    positionMm: [local[0] + c * xMm + s * yMm, local[1] - s * xMm + c * yMm, local[2]],
    worldDelta: { xMm, yMm },
  };
}
