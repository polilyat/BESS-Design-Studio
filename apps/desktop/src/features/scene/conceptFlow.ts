import { BufferGeometry, Float32BufferAttribute, Group, LineBasicMaterial, LineSegments, Vector3 } from 'three';
import type { Point } from '../../desktop';

export type ConceptFlowField = {
  medium: 'air' | 'coolant';
  samples: { positionM: Point; velocityMS: Point }[];
};

export const conceptFlowColors = { air: 0x5ce1cb, coolant: 0x4085ff };

export function addConceptFlow(group: Group, { medium, samples }: ConceptFlowField, modelSpan = 1) {
  const ends: number[] = [];
  const speed = Math.max(0, ...samples.map(({ velocityMS }) => Math.hypot(...velocityMS)));
  if (!Number.isFinite(speed) || speed <= 0) return;
  const stride = Math.max(1, Math.ceil(samples.length / 180));
  const origin = new Vector3();
  const direction = new Vector3();
  const side = new Vector3();
  const up = new Vector3(0, 1, 0);
  const right = new Vector3(1, 0, 0);
  for (let index = 0; index < samples.length; index += stride) {
    const { positionM, velocityMS } = samples[index];
    const magnitude = direction.set(...velocityMS).length();
    if (!magnitude || !positionM.every(Number.isFinite)) continue;
    direction.divideScalar(magnitude);
    const length = modelSpan * (0.011 + 0.041 * (magnitude / speed));
    const stem = origin.set(...positionM);
    const tip = stem.clone().addScaledVector(direction, length);
    const neck = tip.clone().addScaledVector(direction, -length * 0.28);
    side.crossVectors(direction, Math.abs(direction.y) < 0.9 ? up : right).normalize().multiplyScalar(length * 0.15);
    const wingA = neck.clone().add(side);
    const wingB = neck.sub(side);
    ends.push(...stem, ...tip, ...tip, ...wingA, ...tip, ...wingB);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(ends, 3));
  const lines = new LineSegments(geometry, new LineBasicMaterial({ color: conceptFlowColors[medium], depthTest: false,
    depthWrite: false, transparent: true, opacity: 0.9 }));
  lines.renderOrder = 6;
  group.add(lines);
}
