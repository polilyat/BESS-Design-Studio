import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import type { StudyData } from '../src/features/design-workspace/study/studyTypes.ts';
import { cellsOnSlice, frameThermal, globalThermal, selectedExtrema, sliceCamera, thermalCriterion, thermalSample, thermalSwatch }
  from '../src/features/design-workspace/study/thermalStudyMath.ts';

const fixture = JSON.parse(readFileSync(new URL('../../../specs/002-bess-commercial/contracts/demo-result.json', import.meta.url), 'utf8')) as StudyData;

test('computes same-frame extrema and evaluates equality against the source limits', () => {
  assert.deepEqual(frameThermal(fixture, 'A', 1), {
    min: 35, max: 44, delta: 9, coldIds: ['C01'], hotIds: ['C04'], sampleCount: 4, totalCount: 4,
  });
  assert.deepEqual(frameThermal(fixture, 'B', 1), {
    min: 36, max: 40, delta: 4, coldIds: ['C01'], hotIds: ['C04'], sampleCount: 4, totalCount: 4,
  });
  const caseA = frameThermal(fixture, 'A', 2);
  assert.equal(caseA.max, 43);
  assert.equal(thermalCriterion(caseA.max, fixture.limits.maxC, false), 'fail');
  assert.equal(thermalCriterion(caseA.delta, fixture.limits.deltaK, false), 'pass');
  assert.equal(thermalCriterion(caseA.delta, fixture.limits.deltaK, true), 'stale');
  assert.equal(globalThermal(fixture, 'A').peak?.frameIndex, 1);
  assert.equal(globalThermal(fixture, 'A').spread?.value, 9);
  assert.equal(globalThermal(fixture, 'B').peak?.frameIndex, 2);
  assert.equal(globalThermal(fixture, 'B').spread?.frameIndex, 1);
});

test('lists tied IDs in lexical order independently of source order', () => {
  const data = structuredClone(fixture);
  data.cellIds = ['Hot-Z', 'Hot-A', 'Cold-Z', 'Cold-A'];
  data.thermalC.A[0] = [42, 42, 37, 37];
  const frame = frameThermal(data, 'A', 0);
  assert.deepEqual(frame.hotIds, ['Hot-A', 'Hot-Z']);
  assert.deepEqual(frame.coldIds, ['Cold-A', 'Cold-Z']);
  assert.deepEqual(selectedExtrema(frame, 'tmax'), ['Hot-A']);
  assert.deepEqual(selectedExtrema(frame, 'delta'), ['Hot-A', 'Cold-A']);
  assert.equal(frame.delta, 5);
});

test('keeps known samples visible while withholding incomplete-frame extrema', () => {
  const data = structuredClone(fixture);
  data.thermalC.B[1][2] = null;
  data.thermalC.B[2] = [];
  assert.equal(thermalSample(data, 'B', 1, 3), 40);
  const incomplete = frameThermal(data, 'B', 1);
  assert.equal(incomplete.sampleCount, 3);
  assert.equal(incomplete.totalCount, 4);
  assert.equal(thermalCriterion(incomplete.max, fixture.limits.maxC, false), 'missing');
  assert.equal(incomplete.delta, null);
  assert.equal(frameThermal(data, 'B', 2).max, null);
  const entireCase = globalThermal(data, 'B');
  assert.equal(entireCase.completeFrameCount, 1);
  assert.equal(entireCase.peak?.value, 33);
  assert.equal(entireCase.spread?.value, 2);
  data.frameSeconds = [];
  assert.equal(frameThermal(data, 'B', 0).max, null);
});

test('projects actual X/Y centers with uniform scale and keeps off-plane cells off the slice', () => {
  const data = structuredClone(fixture);
  data.cellIds.push('OFF-PLANE');
  data.cellCentersMm.push([100, 100, 200]);
  const cells = cellsOnSlice(data);
  assert.equal(cells.length, 4);
  const camera = sliceCamera(cells);
  const origin = camera.point(50, 50);
  const right = camera.point(150, 50);
  const up = camera.point(50, 150);
  assert.ok(right.x > origin.x);
  assert.ok(up.y < origin.y);
  assert.equal(right.y, origin.y);
  assert.equal(up.x, origin.x);
  assert.equal(right.x - origin.x, origin.y - up.y);
  assert.deepEqual(camera.xTicks, [0, 50, 100, 150, 200]);
});

test('uses the same palette endpoints for both cases and clamps only the color', () => {
  const [min, max] = fixture.slice.legendC;
  assert.deepEqual(thermalSwatch(min - 1, min, max), thermalSwatch(min, min, max));
  assert.deepEqual(thermalSwatch(max + 1, min, max), thermalSwatch(max, min, max));
  assert.notDeepEqual(thermalSwatch(44, min, max), thermalSwatch(40, min, max));
});
