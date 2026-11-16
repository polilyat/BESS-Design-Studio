import { Vector3 } from 'three';
import type { InstallationStep, MechanicalPathStop, Part, Point } from '../../desktop';

export function installationAssembly(parts: Part[], rootId: string) {
  const assembly = new Set([rootId]);
  for (const parentId of assembly) {
    for (const part of parts) if (part.parentId === parentId) assembly.add(part.id);
  }
  return assembly;
}

export function installationPathStop(step: InstallationStep): MechanicalPathStop | null | undefined {
  return step.stopSegmentIndex != null && step.stopFraction != null
    ? { segmentIndex: step.stopSegmentIndex, fraction: step.stopFraction }
    : step.contact;
}

export function installationProgressLimit(waypoints: Point[], contact?: MechanicalPathStop | null) {
  if (!contact) return 1;
  const lengths = waypoints.slice(1).map((end, index) => {
    const start = waypoints[index];
    return Math.hypot(end[0] - start[0], end[1] - start[1], end[2] - start[2]);
  });
  const total = lengths.reduce((sum, length) => sum + length, 0);
  const index = contact.segmentIndex;
  if (!total || !Number.isInteger(index) || index < 0 || index >= lengths.length
    || !Number.isFinite(contact.fraction) || contact.fraction < 0 || contact.fraction > 1) return 0;
  return (lengths.slice(0, index).reduce((sum, length) => sum + length, 0) + lengths[index] * contact.fraction) / total;
}

export function installationMotion(waypoints: Point[], stopAt: Point | null | undefined, waiting: boolean, explicitStop?: MechanicalPathStop | null) {
  const points = waypoints.map((point) => new Vector3(...point));
  const segments = points.slice(1).map((end, index) => ({
    start: points[index], end, length: points[index].distanceTo(end),
  }));
  const length = segments.reduce((sum, segment) => sum + segment.length, 0);
  const progressLimit = installationProgressLimit(waypoints, explicitStop);
  let limit = waiting ? 0 : length * progressLimit;
  if (stopAt && !waiting && !explicitStop) {
    // shortcut: legacy paths only give a stop point; use segment and fraction when available.
    const contact = new Vector3(...stopAt);
    let distance = 0;
    let closest = Infinity;
    for (const segment of segments) {
      if (segment.length === 0) continue;
      const offset = segment.end.clone().sub(segment.start);
      const fraction = Math.min(1, Math.max(0, contact.clone().sub(segment.start).dot(offset) / segment.length ** 2));
      const deviation = segment.start.clone().addScaledVector(offset, fraction).distanceToSquared(contact);
      if (deviation < closest - 1e-12) {
        closest = deviation;
        limit = distance + segment.length * fraction;
      }
      distance += segment.length;
    }
  }

  return (progress: number) => {
    if (explicitStop && stopAt && !waiting && progressLimit > 0 && progress >= progressLimit) return new Vector3(...stopAt);
    let distance = Math.min(limit, Math.min(1, Math.max(0, progress)) * length);
    for (const segment of segments) {
      if (segment.length === 0) continue;
      if (distance <= segment.length) return segment.start.clone().lerp(segment.end, Math.max(0, distance / segment.length));
      distance -= segment.length;
    }
    return (waiting ? points[0] : points.at(-1))?.clone();
  };
}
