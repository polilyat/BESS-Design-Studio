import assert from 'node:assert/strict';
import test from 'node:test';
import { Object3D } from 'three';
import type { Part } from '../src/desktop.ts';
import { visualConceptMotions, type VisualMotionSpec } from '../src/features/module-design/visualConceptMotion.ts';
import { bindConceptMotion } from '../src/features/scene/conceptMotionPose.ts';

function part(id: string, kind: string, parentId?: string): Part {
  return { id, kind, label: id, parentId, position: [0, 1, 2], size: [1, 1, 1], cad: { material: 'test', source: 'test' } };
}

const hinge: VisualMotionSpec = { partId: 'door', kind: 'hinge', pivotM: [1, 1, 2], axis: [0, 1, 0], travel: 90 };

test('door preview follows its declared hinge and carries the full hardware subtree', () => {
  const parts = [part('screw', 'hardware', 'handle'), part('frame', 'enclosure-frame'),
    part('handle', 'hardware', 'door'), part('door', 'enclosure-door', 'frame')];
  assert.deepEqual(visualConceptMotions(parts), []);
  const [motion] = visualConceptMotions(parts, [hinge]);
  assert.deepEqual(motion.movingPartIds, ['door', 'handle', 'screw']);
  assert.deepEqual(motion.pivotM, hinge.pivotM);
  assert.deepEqual(motion.positions, [0, Math.PI / 2]);
  assert.equal(motion.loop, false);
  assert.deepEqual(visualConceptMotions(parts, [{ ...hinge, axis: [0, 2, 0] }, { ...hinge, partId: 'frame' }]), []);
});

test('a modeled rotor spins through a full loop around its center without moving its frame', () => {
  const frame = part('frame', 'fan-frame');
  const rotor = part('rotor', 'fan-rotor', 'frame');
  assert.deepEqual(visualConceptMotions([frame]), []);
  const [motion] = visualConceptMotions([frame, rotor]);
  assert.deepEqual(motion.movingPartIds, ['rotor']);
  assert.deepEqual(motion.pivotM, rotor.position);
  assert.deepEqual(motion.positions, [0, 2 * Math.PI]);
  assert.equal(motion.loop, true);
});

test('an imported pack translates by declared metres with its descendants and service metadata', () => {
  const parts = [part('rack', 'rack'), part('pack', 'battery-pack', 'rack'),
    part('front', 'hardware', 'pack'), part('jack', 'hardware', 'front')];
  const slide: VisualMotionSpec = {
    partId: 'pack', kind: 'slide', pivotM: [0, 1, 2], axis: [0, 0, 1], travel: 0.34,
    label: 'Khay 1', note: 'Ngắt đầu nối trước khi kéo.', status: 'pass',
  };
  const [motion] = visualConceptMotions(parts, [slide]);
  assert.deepEqual(motion.positions, [0, 0.34]);
  assert.deepEqual(motion.movingPartIds, ['pack', 'front', 'jack']);
  assert.equal(motion.label, slide.label);
  assert.equal(motion.note, slide.note);
  assert.equal(motion.status, 'pass');
  assert.equal(motion.loop, false);

  assert.deepEqual(visualConceptMotions(parts, [{ ...slide, axis: [0, 0, 2] }, { ...slide, travel: 0 }]), []);
  assert.deepEqual(visualConceptMotions([{ ...parts[1], cad: undefined }], [slide]), []);
});

test('pack withdrawal hides its interfering link until seated and keeps other routes', () => {
  const parts = [part('pack', 'module'), part('link', 'component'), part('other', 'component'), part('lid', 'component', 'pack')];
  const [slide] = visualConceptMotions(parts, [{ ...hinge, kind: 'slide', partId: 'pack', axis: [0, 0, 1], travel: 0.31,
    hidePartIds: ['link', 'unknown', 'lid'] }]);
  const objects = parts.map(({ id }) => Object.assign(new Object3D(), { userData: { partId: id } }));
  const [pack, link, other, lid] = objects;
  const pose = bindConceptMotion(objects, [], slide);
  pose.apply(0.31);
  assert.deepEqual(slide.hidePartIds, ['link']);
  assert.equal(pack.position.z, 0.31);
  assert.equal(lid.position.z, 0.31);
  assert.equal(link.visible, false);
  assert.equal(other.visible, true);
  pose.apply(0);
  assert.equal(pack.position.z, 0);
  assert.equal(link.visible, true);
});

test('the lid clears first and the detached cell stays at the held withdrawal offset', () => {
  const parts = [part('pack', 'module'), part('lid', 'component', 'pack'), part('cell', 'cell', 'pack')];
  const [slide, dismantle] = visualConceptMotions(parts, [
    { ...hinge, kind: 'slide', partId: 'pack', axis: [0, 0, 1], travel: 0.31 },
    { ...hinge, kind: 'explode', partId: 'pack', travel: 1, explodedParts: [
      { partId: 'lid', offsetM: [0, 0.38, 0], endAt: 0.5 },
      { partId: 'cell', offsetM: [0, 0.24, 0], startAt: 0.5 },
    ] },
  ]);
  const objects = parts.map(({ id }) => Object.assign(new Object3D(), { userData: { partId: id } }));
  const [pack, lid, cell] = objects;
  const pose = bindConceptMotion(objects, [slide], dismantle);
  pose.apply(0.5);
  assert.equal(lid.position.y, 0.38);
  assert.equal(cell.position.y, 0);
  pose.apply(1);
  assert.deepEqual(pack.position.toArray(), [0, 0, 0.31]);
  assert.deepEqual(lid.position.toArray(), [0, 0.38, 0.31]);
  assert.deepEqual(cell.position.toArray(), [0, 0.24, 0.31]);
  pose.restore();
  assert.deepEqual(cell.position.toArray(), [0, 0, 0]);
});
