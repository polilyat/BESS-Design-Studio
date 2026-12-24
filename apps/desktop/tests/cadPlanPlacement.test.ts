import assert from 'node:assert/strict';
import test from 'node:test';
import { cadPlanPlacement } from '../src/features/design-workspace/cadPlanPlacement.ts';

test('converts a drawing XY movement into the rotated parent frame and preserves local Z', () => {
  assert.deepEqual(cadPlanPlacement([1000, 0, 25], [300, 1400, 35], { xMm: 75, yMm: -125 }, 90), {
    positionMm: [875, -75, 25], worldDelta: { xMm: 75, yMm: -125 },
  });
  assert.deepEqual(cadPlanPlacement([300, 100, 25], [300, 100, 25], { xMm: 0.25, yMm: -0.75 }, 0), {
    positionMm: [300.25, 99.25, 25], worldDelta: { xMm: 0.25, yMm: -0.75 },
  });
});

test('snaps moved axes on the drawing grid before converting into local coordinates', () => {
  assert.deepEqual(cadPlanPlacement([30, 0, 4], [101, 57, 4], { xMm: 31, yMm: 0 }, 90, 25), {
    positionMm: [30, -24, 4], worldDelta: { xMm: 24, yMm: 0 },
  });
  assert.deepEqual(cadPlanPlacement([0, 0, 4], [0, 0, 4], { xMm: -12.5, yMm: 12.5 }, 0, 25), {
    positionMm: [-25, 25, 4], worldDelta: { xMm: -25, yMm: 25 },
  });
});

test('leaves an off-grid origin unchanged on click and leaves a short in-grid drag unchanged', () => {
  assert.deepEqual(cadPlanPlacement([6, 9, 10], [6, 9, 10], { xMm: 0, yMm: 0 }, 0, 25), {
    positionMm: [6, 9, 10], worldDelta: { xMm: 0, yMm: 0 },
  });
  assert.deepEqual(cadPlanPlacement([50, 75, 10], [50, 75, 10], { xMm: 4, yMm: -6 }, 0, 25), {
    positionMm: [50, 75, 10], worldDelta: { xMm: 0, yMm: 0 },
  });
});
