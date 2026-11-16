import assert from 'node:assert/strict';
import test from 'node:test';
import { installationAssembly, installationMotion, installationPathStop, installationProgressLimit } from '../src/features/engineering/mechanicalScene.ts';
import type { InstallationStep, Part, Point } from '../src/desktop.ts';

test('installation translation follows segment length and stops at the core contact', () => {
  const path = installationMotion([[0, 0, 0], [3, 0, 0], [3, 4, 0]], [3, 1, 0], false);
  assert.deepEqual(path(-1)?.toArray(), [0, 0, 0]);
  assert.deepEqual(path(3 / 7)?.toArray(), [3, 0, 0]);
  assert.deepEqual(path(0.5)?.toArray(), [3, 0.5, 0]);
  assert.deepEqual(path(1)?.toArray(), [3, 1, 0]);
});

test('waiting steps stay staged and unrestricted steps reach the end', () => {
  const waiting = installationMotion([[2, 2, 2], [2, 2, 2], [2, 3, 2]], null, true);
  assert.deepEqual(waiting(1)?.toArray(), [2, 2, 2]);
  const clear = installationMotion([[2, 2, 2], [2, 3, 2]], null, false);
  assert.deepEqual(clear(2)?.toArray(), [2, 3, 2]);
});

test('the moving rack carries its descendants regardless of input order', () => {
  const parts: Part[] = [['cell', 'pack'], ['other-pack', 'other-rack'], ['pack', 'moving-rack']]
    .map(([id, parentId]) => ({ id, parentId, label: id, kind: 'pack', position: [0, 0, 0], size: [1, 1, 1] }));
  assert.deepEqual([...installationAssembly(parts, 'moving-rack')], ['moving-rack', 'pack', 'cell']);
});

test('repeated path positions use the reported segment and pause at the contact station', () => {
  const waypoints: Point[] = [[0, 0, 0], [4, 0, 0], [0, 0, 0], [0, 4, 0]];
  const contact = { segmentIndex: 1, fraction: 0.5, point: [2, 0, 0.25] as Point, resolutionM: 0.001 };
  const stopAt: Point = [2, 0, 0];
  const limit = installationProgressLimit(waypoints, contact);
  const motion = installationMotion(waypoints, stopAt, false, contact);
  assert.equal(limit, 0.5);
  assert.deepEqual(motion(1 / 3)?.toArray(), [4, 0, 0]);
  assert.deepEqual(motion(5 / 12)?.toArray(), [3, 0, 0]);
  assert.deepEqual(motion(limit)?.toArray(), stopAt);
  assert.deepEqual(motion(1)?.toArray(), stopAt);
  assert.deepEqual(installationMotion(waypoints, stopAt, true, contact)(1)?.toArray(), waypoints[0]);
});

test('envelope stations are authoritative and invalid stations stay at the start', () => {
  const step: InstallationStep = {
    id: 'step', label: 'Step', partId: 'part', state: 'blocked',
    obstacleIds: ['obstacle'], missingStepIds: [], presentPartIds: ['obstacle'],
    waypoints: [[0, 0, 0], [0, 3, 0], [0, 3, 1]], swept: [], stopAt: [0, 3, 0.5],
    stopSegmentIndex: 1, stopFraction: 0.5, geometry: 'envelope',
  };
  const stop = installationPathStop(step);
  assert.deepEqual(stop, { segmentIndex: 1, fraction: 0.5 });
  assert.equal(installationProgressLimit(step.waypoints, stop), 0.875);
  assert.deepEqual(installationMotion(step.waypoints, step.stopAt, false, stop)(1)?.toArray(), step.stopAt);
  assert.deepEqual(installationMotion(step.waypoints, step.stopAt, false, { segmentIndex: 9, fraction: 0.5 })(1)?.toArray(), step.waypoints[0]);
});
