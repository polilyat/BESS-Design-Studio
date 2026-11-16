import type { Part, Point } from '../../desktop';
import type { ConceptMotion } from '../scene';

export type VisualMotionSpec = {
  partId: string;
  kind: 'hinge' | 'slide' | 'spin' | 'explode';
  pivotM: Point;
  axis: Point;
  travel: number;
  label?: string;
  note?: string;
  status?: 'pass' | 'fail' | 'unverified';
  hidePartIds?: string[];
  explodedParts?: ConceptMotion['explodedParts'];
};

type VisualMotion = ConceptMotion & Pick<VisualMotionSpec, 'label' | 'note' | 'status'>;

function finitePoint(value: Point): boolean {
  return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
}

export function visualConceptMotions(parts: Part[], specs: VisualMotionSpec[] = []): VisualMotion[] {
  const byId = new Map(parts.map((part) => [part.id, part]));
  const children = new Map<string, string[]>();
  const joints = new Map<string, VisualMotionSpec>();
  for (const part of parts) {
    if (part.parentId) {
      const siblings = children.get(part.parentId) ?? [];
      siblings.push(part.id);
      children.set(part.parentId, siblings);
    }
    if (part.kind === 'fan-rotor' && part.cad) {
      joints.set(`spin:${part.id}`, { partId: part.id, kind: 'spin', pivotM: part.position, axis: [0, 1, 0], travel: 360 });
    }
  }
  for (const spec of Array.isArray(specs) ? specs : []) {
    if (!spec) continue;
    const part = byId.get(spec.partId);
    if (part?.cad && (spec.kind === 'slide' || spec.kind === 'explode' || spec.kind === 'hinge' && part.kind === 'enclosure-door' ||
      spec.kind === 'spin' && part.kind === 'fan-rotor')) joints.set(`${spec.kind}:${spec.partId}`, spec);
  }
  const descendants = (root: string) => {
    const ids = new Set([root]);
    for (const id of ids) for (const child of children.get(id) ?? []) ids.add(child);
    return ids;
  };
  const motions: VisualMotion[] = [];
  for (const { partId, kind, pivotM, axis, travel, label, note, status, hidePartIds, explodedParts } of joints.values()) {
    if (!finitePoint(pivotM) || !finitePoint(axis) || Math.abs(Math.hypot(...axis) - 1) > 1e-6 ||
      !Number.isFinite(travel) || travel <= 0 || kind !== 'slide' && travel > 360) continue;
    const moving = descendants(partId);
    const disassembly = new Map<string, NonNullable<ConceptMotion['explodedParts']>[number]>();
    if (kind === 'explode') {
      if (!Array.isArray(explodedParts) || !explodedParts.length || explodedParts.some((entry) => {
        if (!entry || entry.partId === partId || !moving.has(entry.partId) || !finitePoint(entry.offsetM)) return true;
        const startAt = entry.startAt ?? 0;
        const endAt = entry.endAt ?? 1;
        return !Number.isFinite(startAt) || !Number.isFinite(endAt) || startAt < 0 || endAt > 1 || endAt <= startAt;
      })) continue;
      const offsets = new Map(explodedParts.map((entry) => [entry.partId, entry]));
      for (const id of moving) {
        let current = byId.get(id);
        while (current && current.id !== partId) {
          const entry = offsets.get(current.id);
          if (entry) { disassembly.set(id, { ...entry, partId: id }); break; }
          current = current.parentId ? byId.get(current.parentId) : undefined;
        }
      }
    }
    motions.push({
      partId, kind, pivotM, axis, movingPartIds: kind === 'explode' ? [...disassembly.keys()] : [...moving],
      positions: [0, kind === 'explode' ? 1 : kind === 'slide' ? travel : travel * Math.PI / 180],
      stepSeconds: kind === 'hinge' ? 1.2 : kind === 'explode' ? 3 : 1.6,
      loop: kind === 'spin' && travel === 360,
      hidePartIds: kind === 'slide' && Array.isArray(hidePartIds)
        ? [...new Set(hidePartIds.filter((id) => byId.has(id) && !moving.has(id)))].flatMap((id) => [...descendants(id)].filter((part) => !moving.has(part)))
        : undefined,
      explodedParts: kind === 'explode' ? [...disassembly.values()] : undefined,
      label: typeof label === 'string' ? label.trim() || undefined : undefined,
      note: typeof note === 'string' ? note.trim() || undefined : undefined,
      status: status === 'pass' || status === 'fail' ? status : 'unverified',
    });
  }
  return motions;
}
