import { Matrix3, Matrix4, Vector3 } from 'three';
import { OBB } from 'three/addons/math/OBB.js';

export const OPEN_ANGLE = 105 * Math.PI / 180;
export const DOOR_WIDTH = 1.12;
export const DOOR_HEIGHT = 2.12;
export const DOOR_THICKNESS = 0.075;
const STEP = 1 / 120;
const INERTIA = 22 * DOOR_WIDTH ** 2 / 3;
const SPRING = 110;
const DAMPER = 62;
const ANGLE_EPSILON = 0.002;

export type DoorMotion = { angle: number; velocity: number; target: number; blocked: boolean };

export function stationaryDoor(): DoorMotion {
  return { angle: 0, velocity: 0, target: 0, blocked: false };
}

export function doorBody(origin: Vector3, angle: number): OBB {
  const rotation = new Matrix4().makeRotationY(-angle);
  const center = new Vector3(DOOR_WIDTH / 2, DOOR_HEIGHT / 2, 0).applyMatrix4(rotation).add(origin);
  return new OBB(center, new Vector3(DOOR_WIDTH, DOOR_HEIGHT, DOOR_THICKNESS).multiplyScalar(0.5), new Matrix3().setFromMatrix4(rotation));
}

export function advanceDoor(motion: DoorMotion, origin: Vector3, obstacles: OBB[]): boolean {
  if (Math.abs(motion.angle - motion.target) <= ANGLE_EPSILON && Math.abs(motion.velocity) < 0.008) {
    if (!obstacles.some((obstacle) => doorBody(origin, motion.target).intersectsOBB(obstacle))) motion.angle = motion.target;
    motion.velocity = 0;
    return false;
  }

  const torque = SPRING * (motion.target - motion.angle) - DAMPER * motion.velocity;
  motion.velocity += STEP * torque / INERTIA;
  const angle = Math.max(0, Math.min(OPEN_ANGLE, motion.angle + STEP * motion.velocity));
  const candidate = doorBody(origin, angle);
  if (obstacles.some((obstacle) => candidate.intersectsOBB(obstacle))) {
    motion.velocity = 0;
    motion.blocked = true;
    return false;
  }

  motion.angle = angle;
  motion.blocked = false;
  if (angle === 0 || angle === OPEN_ANGLE) motion.velocity = 0;
  return true;
}

export const DOOR_STEP_SECONDS = STEP;
