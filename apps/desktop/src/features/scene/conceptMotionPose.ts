import { Quaternion, Vector3, type Object3D } from 'three';
import type { Point } from '../../desktop';

export type ConceptMotion = { partId: string; kind: 'hinge' | 'slide' | 'spin' | 'screw' | 'explode'; pivotM: Point;
  axis: Point; positions: number[]; stepSeconds: number; movingPartIds: string[]; loop?: boolean;
  hidePartIds?: string[]; explodedParts?: { partId: string; offsetM: Point; startAt?: number; endAt?: number }[] };

export function bindConceptMotion(parts: Object3D[], held: ConceptMotion[] = [], motion?: ConceptMotion) {
  const definitions = motion ? [...held, motion] : held;
  const ids = new Set(definitions.flatMap(({ movingPartIds, hidePartIds }) => [...movingPartIds, ...(hidePartIds ?? [])]));
  const moving = parts.filter((item) => ids.has(item.userData.partId))
    .map((item) => ({ item, origin: item.position.clone(), orientation: item.quaternion.clone(), visible: item.visible }));
  const byPartId = new Map(moving.map(({ item }) => [item.userData.partId, item]));
  const restore = () => {
    for (const { item, origin, orientation, visible } of moving) {
      item.position.copy(origin);
      item.quaternion.copy(orientation);
      item.visible = visible;
    }
  };
  const define = (definition: ConceptMotion) => {
    const pivot = new Vector3(...definition.pivotM);
    const direction = new Vector3(...definition.axis);
    const moved = definition.movingPartIds.flatMap((id) => byPartId.get(id) ?? []);
    const hidden = definition.hidePartIds?.flatMap((id) => byPartId.get(id) ?? []) ?? [];
    const offsets = new Map(definition.explodedParts?.map(({ partId, offsetM, startAt, endAt }) =>
      [partId, { vector: new Vector3(...offsetM), startAt: startAt ?? 0, endAt: endAt ?? 1 }]));
    const rotation = new Quaternion();
    return (position: number) => {
      for (const item of moved) {
        if (definition.kind === 'slide') item.position.addScaledVector(direction, position);
        else if (definition.kind === 'explode') {
          const offset = offsets.get(item.userData.partId);
          if (offset) item.position.addScaledVector(offset.vector,
            Math.max(0, Math.min(1, (position - offset.startAt) / (offset.endAt - offset.startAt))));
        } else {
          item.position.sub(pivot).applyAxisAngle(direction, position).add(pivot);
          item.quaternion.premultiply(rotation.setFromAxisAngle(direction, position));
        }
      }
      if (definition.kind === 'slide' && position > 0) for (const item of hidden) item.visible = false;
    };
  };
  const heldPoses = held.map((definition) => [define(definition), definition.positions.at(-1) ?? 0] as const);
  const activePose = motion && define(motion);
  return {
    apply(position?: number) {
      restore();
      for (const [apply, at] of heldPoses) apply(at);
      if (position !== undefined) activePose?.(position);
    },
    restore,
  };
}
