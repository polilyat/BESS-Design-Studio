import type { CadPlaced } from './contracts';

export type SectionAxis = 'x' | 'y' | 'z';
type Point = [number, number];
export type SectionFace = { id: string; polygon: Point[]; contact: boolean };

function locateCut(value: number, low: number, high: number) {
  // Snap rounding noise from world transforms, but preserve the interior of very thin solids.
  const roundoff = 4 * Number.EPSILON * Math.max(1, Math.abs(low), Math.abs(high));
  const tolerance = Math.min(roundoff, (high - low) / 4);
  if (Math.abs(value - low) <= tolerance) return low;
  if (Math.abs(value - high) <= tolerance) return high;
  return value < low || value > high ? undefined : value;
}

function verticalFace(left: number, right: number, base: number, top: number): Point[] {
  if (left === right && base === top) return [[left, base]];
  if (left === right) return [[left, base], [left, top]];
  if (base === top) return [[left, base], [right, base]];
  return [[left, base], [right, base], [right, top], [left, top]];
}

/** Intersect closed, upright convex CAD prisms in world mm. A supporting plane marks contact. */
export function sectionFaces(parts: readonly CadPlaced[], axis: SectionAxis, cutMm: number): SectionFace[] {
  const faces: SectionFace[] = [];
  if (!Number.isFinite(cutMm)) return faces;
  for (const part of parts) {
    const { outlineMm, sizeMm, worldOriginMm } = part;
    if (part.kind !== 'part' || !sizeMm || outlineMm.length < 3 ||
        !sizeMm.every(n => Number.isFinite(n) && n > 0) ||
        !outlineMm.every(point => point.every(Number.isFinite))) continue;
    const base = worldOriginMm[2], top = base + sizeMm[2];
    if (!Number.isFinite(base) || !Number.isFinite(top)) continue;
    if (axis === 'z') {
      const z = locateCut(cutMm, base, top);
      if (z !== undefined) faces.push({
        id: part.id, polygon: outlineMm.map(([x, y]) => [x, y]), contact: z === base || z === top,
      });
      continue;
    }

    const normal = axis === 'x' ? 0 : 1, horizontal = axis === 'x' ? 1 : 0;
    const coordinates = outlineMm.map(point => point[normal]);
    const low = Math.min(...coordinates), high = Math.max(...coordinates);
    const cut = locateCut(cutMm, low, high);
    if (cut === undefined) continue;
    const hits: number[] = [];
    for (let i = 0; i < outlineMm.length; i++) {
      const a = outlineMm[i], b = outlineMm[(i + 1) % outlineMm.length];
      const start = a[normal], end = b[normal];
      if (start === cut) hits.push(a[horizontal]);
      if ((start < cut && cut < end) || (end < cut && cut < start)) {
        const fraction = (cut - start) / (end - start);
        hits.push(a[horizontal] + fraction * (b[horizontal] - a[horizontal]));
      }
    }
    if (hits.length) {
      const polygon = verticalFace(Math.min(...hits), Math.max(...hits), base, top);
      faces.push({ id: part.id, polygon, contact: polygon.length < 3 || cut === low || cut === high });
    }
  }
  return faces;
}
