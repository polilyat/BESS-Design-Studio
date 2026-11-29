import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import {
  electricalSeries,
  electricalSignals,
  electricalValue,
  nearestElectricalFrame,
  zoomTime,
} from '../src/features/design-workspace/study/electricalSeries.ts';
import type { StudyData } from '../src/features/design-workspace/study/studyTypes.ts';

const fixture = JSON.parse(
  readFileSync(new URL('../../../specs/002-bess-commercial/contracts/demo-result.json', import.meta.url), 'utf8'),
) as StudyData;
const { electrical, frameSeconds } = fixture;

test('reads separate exact values at all three fixture frames', () => {
  assert.deepEqual(frameSeconds, [0, 60, 120]);
  assert.deepEqual(electricalSignals.map(signal => signal.unit), ['A', 'V', 'V', 'W']);
  assert.deepEqual(frameSeconds.map((_, frame) =>
    electricalSignals.map(signal => electricalValue(electrical, signal.key, frame)),
  ), [[0, 800, 0, 0], [100, 800, 0.5, 50], [200, 800, 1, 200]]);
  const drop = electricalSeries(electrical, frameSeconds, 'dropV');
  const source = electricalSeries(electrical, frameSeconds, 'sourceV');
  assert.deepEqual([drop.min, drop.max, source.min, source.max], [0, 1, 0, 800]);
});

test('missing current splits all dependent traces, with no interpolation or implied zero', () => {
  const incomplete = { ...electrical, currentA: [0, null, -200] };
  for (const signal of ['currentA', 'dropV', 'lossW'] as const) {
    const { segments } = electricalSeries(incomplete, frameSeconds, signal);
    assert.equal(electricalValue(incomplete, signal, 1), null);
    assert.deepEqual(segments.map(segment => segment.map(point => point.second)), [[0], [120]]);
  }
  assert.equal(electricalValue(incomplete, 'sourceV', 1), 800);
  assert.equal(electricalSeries(incomplete, frameSeconds, 'currentA').min, -200);
  assert.equal(electricalValue(incomplete, 'sourceV', -1), null);
  assert.equal(electricalValue(incomplete, 'sourceV', 3), null);
  const independentGap = { ...electrical, sourceV: [800, null, 800] };
  assert.deepEqual(
    electricalSeries(independentGap, frameSeconds, 'sourceV').segments.map(segment => segment.map(point => point.second)),
    [[0], [120]],
  );
});

test('time zoom stays within bounds, leaving cursor snaps on recorded frames', () => {
  const bounds = { start: 0, end: 120 };
  assert.deepEqual(zoomTime(bounds, 0), { start: 0, end: 60 });
  assert.deepEqual(zoomTime(bounds, 60), { start: 30, end: 90 });
  assert.deepEqual(zoomTime(bounds, 120), { start: 60, end: 120 });
  assert.equal(nearestElectricalFrame(frameSeconds, 30, bounds), 0);
  assert.equal(nearestElectricalFrame(frameSeconds, 31, bounds), 1);
  assert.equal(nearestElectricalFrame(frameSeconds, 87, zoomTime(bounds, 60)), 1);
  assert.equal(nearestElectricalFrame(frameSeconds, 130, zoomTime(bounds, 120)), 2);
  assert.equal(nearestElectricalFrame([23], 23, { start: 23, end: 23 }), 0);
  assert.equal(nearestElectricalFrame([], 0, bounds), undefined);
  assert.deepEqual(frameSeconds, [0, 60, 120]);
  assert.equal(electricalValue(electrical, 'lossW', 2), 200);
});
