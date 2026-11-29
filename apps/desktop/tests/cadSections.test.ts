import assert from 'node:assert/strict';
import test from 'node:test';
import type { CadPlaced, CadVector } from '../src/features/design-workspace/contracts.ts';
import { sectionFaces } from '../src/features/design-workspace/cadSections.ts';

// A 10 × 5 footprint rotated by atan2(4,3). Its sides in world XY are (6,8) and (-4,3).
const rotated: CadPlaced = {
  id: 'cabinet', definitionId: 'cabinet-def', label: 'Cabinet', kind: 'part', sizeMm: [10, 5, 12],
  worldOriginMm: [10, -20, -7], worldYawDeg: Math.atan2(4, 3) * 180 / Math.PI,
  outlineMm: [[10, -20, -7], [16, -12, -7], [12, -9, -7], [6, -17, -7]],
};
const rack: CadPlaced = {
  id: 'rack', definitionId: 'rack-def', label: 'Rack', kind: 'part', sizeMm: [5, 4, 15],
  worldOriginMm: [-5, 2, 10], worldYawDeg: 0,
  outlineMm: [[-5, 2, 10], [0, 2, 10], [0, 6, 10], [-5, 6, 10]],
};

test('cuts yawed parts on Y and X using footprint edge intersections in world mm', () => {
  assert.deepEqual(sectionFaces([rotated], 'y', -16), [{
    id: 'cabinet', polygon: [[6.75, -7], [13, -7], [13, 5], [6.75, 5]], contact: false,
  }]);
  assert.deepEqual(sectionFaces([rotated], 'x', 9), [{
    id: 'cabinet', polygon: [[-19.25, -7], [-13, -7], [-13, 5], [-19.25, 5]], contact: false,
  }]);
});

test('intersection through an intermediate footprint vertex still cuts material', () => {
  assert.deepEqual(sectionFaces([rotated], 'y', -17), [{
    id: 'cabinet', polygon: [[6, -7], [12.25, -7], [12.25, 5], [6, 5]], contact: false,
  }]);
});

test('a plane along a side face keeps the face area and a plane tangent at a footprint corner keeps its vertical edge', () => {
  assert.deepEqual(sectionFaces([rack], 'y', 2), [{
    id: 'rack', polygon: [[-5, 10], [0, 10], [0, 25], [-5, 25]], contact: true,
  }]);
  assert.deepEqual(sectionFaces([rotated], 'x', 6), [{
    id: 'cabinet', polygon: [[-17, -7], [-17, 5]], contact: true,
  }]);
  assert.deepEqual(sectionFaces([rotated], 'x', 6 - 1e-6), []);
});

test('horizontal cuts respect each individual bottom and top and keep physical XY orientation', () => {
  const parts = [rack, rotated];
  for (const z of [-7, 0, 5]) assert.deepEqual(sectionFaces(parts, 'z', z), [{
    id: 'cabinet', polygon: [[10, -20], [16, -12], [12, -9], [6, -17]], contact: z !== 0,
  }]);
  assert.deepEqual(sectionFaces(parts, 'z', 6), []);
  assert.equal(sectionFaces(parts, 'z', 10)[0].id, 'rack');
  assert.deepEqual(sectionFaces(parts, 'z', 25.001), []);
});

test('roundoff snaps at a boundary without swallowing the interior of a thin translated part', () => {
  const east = 1e8;
  const thin = { ...rack, sizeMm: [1e-6, 4, 15] as CadVector, worldOriginMm: [east, 2, 10] as CadVector,
    outlineMm: [[east, 2, 10], [east + 1e-6, 2, 10], [east + 1e-6, 6, 10], [east, 6, 10]] as CadVector[] };
  assert.equal(sectionFaces([thin], 'x', east - 1.5e-8)[0].contact, true);
  assert.equal(sectionFaces([thin], 'x', east + 5e-7)[0].contact, false);
  assert.deepEqual(sectionFaces([thin], 'x', east - 1e-5), []);
});

test('precision-collapsed vertical contact retains a point without inventing a visible height', () => {
  const z = 1e8;
  const foil: CadPlaced = { ...rotated, sizeMm: [10, 5, 1e-9], worldOriginMm: [10, -20, z],
    outlineMm: rotated.outlineMm.map(([x, y]) => [x, y, z]) };
  assert.deepEqual(sectionFaces([foil], 'x', 6), [{ id: 'cabinet', polygon: [[-17, z]], contact: true }]);
});

test('keeps occurrence order and omits group frames, missing dimensions and nonfinite cuts', () => {
  const group: CadPlaced = { ...rack, kind: 'assembly', sizeMm: null, outlineMm: [] };
  const malformed: CadPlaced = { ...rack, sizeMm: [5, NaN, 15] };
  const parts = [group, { ...rack, id: 'C2' }, malformed, { ...rack, id: 'C1' }];
  assert.deepEqual(sectionFaces(parts, 'x', -3).map(face => face.id), ['C2', 'C1']);
  for (const value of [NaN, Infinity, -Infinity]) assert.deepEqual(sectionFaces(parts, 'x', value), []);
});
