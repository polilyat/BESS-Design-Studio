import assert from 'node:assert/strict';
import test from 'node:test';
import { Vector3 } from 'three';
import { OBB } from 'three/addons/math/OBB.js';
import { advanceDoor, doorBody, OPEN_ANGLE, stationaryDoor, type DoorMotion } from '../src/features/scene/doorPhysics.ts';

const origin = new Vector3(-5.796, 0.13, 1.441);

function settle(motion: DoorMotion, obstacles: OBB[]) {
  for (let step = 0; step < 1000; step += 1) {
    if (!advanceDoor(motion, origin, obstacles)) return;
  }
  assert.fail('hinge did not settle within 1000 fixed steps');
}

test('hinge reaches its limits and reverses without passing through a sample obstacle', () => {
  const motion = stationaryDoor();
  motion.target = OPEN_ANGLE;
  assert(advanceDoor(motion, origin, []));
  assert(motion.angle > 0 && motion.angle < OPEN_ANGLE);
  settle(motion, []);
  assert.equal(motion.angle, OPEN_ANGLE);

  motion.target = 0;
  settle(motion, []);
  assert.equal(motion.angle, 0);

  const obstacle = new OBB(origin.clone().add(new Vector3(0.74, 0.255, 0.59)), new Vector3(0.155, 0.385, 0.175));
  motion.target = OPEN_ANGLE;
  settle(motion, [obstacle]);
  assert.equal(motion.blocked, true);
  assert(motion.angle > 0 && motion.angle < OPEN_ANGLE);
  assert(!doorBody(origin, motion.angle).intersectsOBB(obstacle));

  motion.target = 0;
  settle(motion, [obstacle]);
  assert.equal(motion.angle, 0);
  assert.equal(motion.blocked, false);
});
