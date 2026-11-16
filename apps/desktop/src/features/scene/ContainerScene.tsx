import { Box, DoorOpen, LocateFixed, MousePointer2, ScanLine } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AmbientLight, Box3, BoxGeometry, BufferGeometry, DirectionalLight, DoubleSide, EdgesGeometry, Float32BufferAttribute, GridHelper, Group, LineBasicMaterial, LineSegments,
  InstancedMesh, Matrix4, Mesh, MeshBasicMaterial, MeshStandardMaterial, OrthographicCamera, Plane, Raycaster, Scene, Vector2, Vector3, WebGLRenderer,
  Color, CylinderGeometry, Points, PointsMaterial, SphereGeometry, type Material, type Object3D,
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { OBB } from 'three/addons/math/OBB.js';
import { geometryLabel, linkedConnection, number, selectedPartId, type CadResult, type MechanicalResult, type Operation, type Part, type Point, type Selection, type Snapshot } from '../../desktop';
import { advanceDoor, DOOR_HEIGHT, DOOR_STEP_SECONDS, DOOR_THICKNESS, DOOR_WIDTH, OPEN_ANGLE, stationaryDoor } from './doorPhysics';
import { installationAssembly, installationMotion, installationPathStop, installationProgressLimit } from '../engineering/mechanicalScene';
import { assemblyMaterial, assemblyTemperature } from './assemblyMaterials';
import { addConceptDecal, conceptMaterial } from './conceptAppearance';
import { addConceptFlow, type ConceptFlowField } from './conceptFlow';
import { bindConceptMotion, type ConceptMotion } from './conceptMotionPose';
import './scene-mechanical.css';
import './scene-physics.css';

type RendererState = {
  draw: () => void;
  reset: (side?: 'top' | 'bottom') => void;
  focus: (min: Point, max: Point) => void;
  content: Group;
  overlays: Group;
  configureDoor: (study: Snapshot, testObstacle: boolean, installationActive: boolean) => void;
  moveDoor: (target?: number) => void;
  viewportSection: (position?: number) => void;
};

type AssemblyView = { exploded: boolean; frontFacing?: boolean; doorOpen?: boolean; inside?: boolean; sectionX?: number; temperatures?: ReadonlyMap<string, number> };

const baseColors: Record<string, number> = {
  rack: 0x38465a, pack: 0x64768d, pcs: 0x3d8290, aux: 0x625771, bay: 0x625771,
  cell: 0x7189a4, tray: 0x838a97, busbar: 0xc78348, insulator: 0xe0bd69,
  'bank-top': 0x282c35, 'battery-bank': 0x41648e, 'terminal-pad': 0x9ba8af, bms: 0x27834d,
  panel: 0x818a97, lid: 0x939da9, handle: 0x545e6c, 'dc-positive': 0xbd422c, 'dc-negative': 0x242a31,
  cooling: 0x3c91a2, controller: 0x44536d, alarm: 0xc85950,
};
const rackOffsets: Record<string, Point> = {
  lid: [0, .15, -.035], front: [0, 0, .17], rear: [0, 0, -.07], side: [-.095, 0, 0], 'side-right': [.095, 0, 0],
  handle: [0, 0, .17], 'handle-right': [0, 0, .17], 'terminal-positive': [0, 0, .17], 'terminal-negative': [0, 0, .17],
};
const clearEnvelope = 0x3fbaaa;
const blockedEnvelope = 0xec966e;
const waitingEnvelope = 0xe8b86c;
const assemblyDoorAngle = Math.PI * 0.63;

function disposeObject(root: Object3D) {
  root.traverse((item) => {
    const renderable = item as Object3D & { geometry?: BufferGeometry; material?: Material | Material[] };
    renderable.geometry?.dispose();
    if (Array.isArray(renderable.material)) renderable.material.forEach((material) => material.dispose());
    else renderable.material?.dispose();
  });
}

function createDoor() {
  const door = new Group();
  const panel = new BoxGeometry(DOOR_WIDTH, DOOR_HEIGHT, DOOR_THICKNESS);
  const leaf = new Mesh(panel, new MeshStandardMaterial({ color: 0xaa7850, metalness: 0.26, roughness: 0.5, transparent: true, opacity: 0.86 }));
  leaf.position.set(DOOR_WIDTH / 2, DOOR_HEIGHT / 2, 0);
  leaf.userData.door = true;
  leaf.add(new LineSegments(new EdgesGeometry(panel), new LineBasicMaterial({ color: 0xebc599 })));
  door.add(leaf);
  const handle = new Mesh(new BoxGeometry(0.055, 0.20, 0.07), new MeshStandardMaterial({ color: 0xf5ddad, metalness: 0.6, roughness: 0.26 }));
  handle.position.set(DOOR_WIDTH - 0.13, DOOR_HEIGHT / 2, DOOR_THICKNESS / 2 + 0.02);
  handle.userData.door = true;
  door.add(handle);
  return door;
}

function populateScene(content: Group, draw: () => void, study: Snapshot, proposed: boolean, provisional: Operation | null,
                       step: MechanicalResult['installation'][number] | undefined, cadResult: CadResult | undefined,
                       rectangularCells: boolean, modelSpan?: number, explodedRack?: boolean, assemblyView?: AssemblyView,
                       conceptView?: boolean) {
  disposeObject(content);
  content.clear();
  const assembly = step && installationAssembly(study.parts, step.partId);
  const present = step && new Set(step.presentPartIds);
  const assemblyCenter = step && study.parts.find((part) => part.id === step.partId)?.position;
  const cadMeshes = new Map(cadResult?.meshes.map((item) => [item.partId, item]));
  const instanceGroups = new Map<string, Part[]>();
  const parts = new Map(study.parts.map((part) => [part.id, part]));
  const portParts = new Map(study.ports.map((port) => [port.id, port.partId]));
  const connections = new Map(study.connections.map((connection) => [connection.id, connection]));
  const assemblyDoor = parts.get('front-door');
  const offsets = new Map<string, Vector3>();
  const hingesDoor = (part: Part) => part.id === assemblyDoor?.id || part.parentId === assemblyDoor?.id;
  const offsetFor = (id: string): Vector3 => {
    const cached = offsets.get(id);
    if (cached) return cached;
    const part = parts.get(id);
    const offset = new Vector3();
    if (assemblyView?.exploded && part) {
      if (part.parentId) offset.copy(offsetFor(part.parentId));
      if (/^pack-\d+$/.test(id)) offset.z += 0.22;
      if (/^pack-\d+-lid$/.test(id)) offset.y += 0.16;
      if (/^pack-\d+-cold-plate$/.test(id)) offset.y -= 0.06;
      if (id === 'front-door') offset.z += 0.38;
    }
    if (assemblyView?.doorOpen && !assemblyView.exploded && assemblyDoor && part && hingesDoor(part)) {
      const hinge = new Vector3(assemblyDoor.position[0] + assemblyDoor.size[0] / 2, assemblyDoor.position[1], assemblyDoor.position[2]);
      const relative = new Vector3(...part.position).sub(hinge);
      offset.copy(relative).applyAxisAngle(new Vector3(0, 1, 0), assemblyDoorAngle).sub(relative);
    }
    offsets.set(id, offset);
    return offset;
  };
  for (const part of study.parts) {
    const kind = part.kind.toLowerCase();
    if (conceptView && !part.cad) continue;
    const moving = assembly?.has(part.id);
    if (present && !kind.includes('container') && !moving && !present.has(part.id)) continue;
    const origin = new Vector3(...part.position);
    const assemblyOffset = moving && assemblyCenter ? origin.clone().sub(new Vector3(...assemblyCenter)) : undefined;
    const color = Object.keys(baseColors).find((key) => kind.includes(key));
    const imported = cadMeshes.get(part.id);
    if (assemblyView && part.cad && part.componentVersion) {
      const group = instanceGroups.get(part.componentVersion) ?? [];
      group.push(part);
      instanceGroups.set(part.componentVersion, group);
      continue;
    }
    if (assemblyView && !part.cad && kind === 'battery-bank') continue;
    if (imported?.positions.length && imported.indices.length) {
      const model = new BufferGeometry();
      model.setAttribute('position', new Float32BufferAttribute(imported.positions, 3));
      model.setIndex(imported.indices);
      model.translate(-origin.x, -origin.y, -origin.z);
      model.computeVertexNormals();
      const material = conceptView ? conceptMaterial(part, model, imported.surfaceColors) : assemblyView ? assemblyMaterial(part, color ? baseColors[color] : 0x778cab)
        : new MeshStandardMaterial({ color: color ? baseColors[color] : 0x778cab, side: DoubleSide,
          roughness: 0.68, transparent: kind.includes('container'), opacity: kind.includes('container') ? 0.3 : 1, depthWrite: !kind.includes('container') });
      const mesh = new Mesh(model, material);
      mesh.position.copy(origin).add(offsetFor(part.id));
      const offset = explodedRack && rackOffsets[part.id];
      if (offset) mesh.position.add(new Vector3(...offset));
      mesh.userData = { partId: part.id, color: mesh.material.color.getHex(), pick: { kind: 'part', id: part.id }, assemblyOffset, envelope: kind.includes('container') };
      content.add(mesh);
      if (conceptView) addConceptDecal(part, mesh, draw);
      continue;
    }
    const geometry = kind === 'cell' && !rectangularCells
      && (part.cellShape === 'cylinder' || (!part.cellShape && part.parentId !== 'module-pack'))
      ? new CylinderGeometry(part.size[0] / 2, part.size[0] / 2, part.size[1], 32) : new BoxGeometry(...part.size);
    if (kind.includes('container') || kind.includes('rack') || kind === 'module') {
      const outline = new LineSegments(new EdgesGeometry(geometry), new LineBasicMaterial({ color: kind.includes('container') ? 0x76879b : 0x46566d, transparent: true, opacity: 0.83 }));
      outline.position.copy(origin).add(offsetFor(part.id));
      outline.userData = { partId: part.id, color: outline.material.color.getHex(), assemblyOffset };
      if (!kind.includes('container')) outline.userData.pick = { kind: 'part', id: part.id };
      content.add(outline);
      geometry.dispose();
    } else {
      const mesh = new Mesh(geometry, conceptView ? conceptMaterial(part, geometry) : assemblyView ? assemblyMaterial(part, color ? baseColors[color] : 0x6d7480)
        : new MeshStandardMaterial({ color: color ? baseColors[color] : 0x6d7480, roughness: 0.72 }));
      mesh.position.copy(origin).add(offsetFor(part.id));
      mesh.userData = { partId: part.id, color: mesh.material.color.getHex(), pick: { kind: 'part', id: part.id }, assemblyOffset };
      const edge = new LineSegments(new EdgesGeometry(geometry), new LineBasicMaterial({ color: 0x202833, transparent: true, opacity: 0.55 }));
      if (conceptView) edge.material.opacity = 0.21;
      mesh.add(edge);
      content.add(mesh);
    }
  }
  for (const instances of instanceGroups.values()) {
    const reference = instances[0];
    const first = cadMeshes.get(reference.id);
    const geometry = first?.positions.length && first.indices.length ? new BufferGeometry() : new BoxGeometry(...reference.size);
    if (first?.positions.length && first.indices.length) {
      geometry.setAttribute('position', new Float32BufferAttribute(first.positions, 3));
      geometry.setIndex(first.indices);
      geometry.translate(...reference.position.map((value) => -value) as Point);
      geometry.computeVertexNormals();
    }
    const material = assemblyMaterial(reference, baseColors[reference.kind] ?? 0x778cab);
    const baseColor = material.color.clone();
    material.color.setHex(0xffffff);
    const mesh = new InstancedMesh(geometry, material, instances.length);
    const matrix = new Matrix4();
    mesh.userData = { instancePartIds: instances.map(({ id }) => id), baseColor,
      slavedTemperatureIds: instances.map((part) => part.kind === 'cell' ? part.id : part.parentId) };
    instances.forEach((part, index) => {
      const position = new Vector3(...part.position).add(offsetFor(part.id));
      if (assemblyView?.doorOpen && !assemblyView.exploded && assemblyDoor && hingesDoor(part)) {
        matrix.makeRotationY(assemblyDoorAngle).setPosition(position);
      } else matrix.makeTranslation(position.x, position.y, position.z);
      mesh.setMatrixAt(index, matrix);
      mesh.setColorAt(index, baseColor);
    });
    mesh.computeBoundingSphere();
    content.add(mesh);
  }
  if (step) return;
  const wireRadius = conceptView ? Math.max(0.003, Math.min(0.008, (modelSpan ?? 1) / 600)) : assemblyView ? .0015 : modelSpan ? modelSpan / 240 : 0.035;
  for (const route of study.routes) {
    if (assemblyView && !assemblyView.exploded && !assemblyView.inside && assemblyView.sectionX === undefined) continue;
    const points = provisional?.kind === 'reroute' && provisional.routeId === route.id ? provisional.waypoints : route.points;
    const stale = route.needsReroute || (provisional?.kind === 'set_endpoint' && provisional.connectionId === route.connectionId);
    const sourcePort = connections.get(route.connectionId)?.fromPortId;
    const offset = sourcePort && offsetFor(portParts.get(sourcePort) ?? '');
    for (let i = 1; i < points.length; i += 1) {
      const start = new Vector3(...points[i - 1]);
      const end = new Vector3(...points[i]);
      const direction = end.clone().sub(start);
      if (direction.lengthSq() === 0) continue;
      const color = stale ? 0xf0ac62 : conceptView ? 0x3aa7aa : proposed ? 0xa8acf6 : 0x43b6a3;
      const segment = new Mesh(new CylinderGeometry(wireRadius, wireRadius, direction.length(), 10), new MeshStandardMaterial({ color, emissive: color, emissiveIntensity: conceptView ? 0.12 : 0.28 }));
      segment.position.copy(start.add(end).multiplyScalar(0.5));
      if (offset) segment.position.add(offset);
      segment.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), direction.normalize());
      segment.userData = { connectionId: route.connectionId, routeId: route.id, color, pick: { kind: 'route', id: route.id } };
      content.add(segment);
    }
  }
}

function addEnvelope(group: Group, min: Point, max: Point, color: number) {
  const origin = new Vector3(...min);
  const span = new Vector3(...max).sub(origin);
  if (span.x <= 0 || span.y <= 0 || span.z <= 0) return;
  const geometry = new BoxGeometry(...span);
  const outline = new LineSegments(new EdgesGeometry(geometry), new LineBasicMaterial({ color }));
  outline.position.copy(origin.addScaledVector(span, 0.5));
  const fill = new Mesh(geometry, new MeshBasicMaterial({ color, transparent: true, opacity: 0.16, depthWrite: false }));
  fill.position.copy(outline.position);
  group.add(fill, outline);
}

function addContactMarker(group: Group, point: Point, visible: boolean) {
  const marker = new Mesh(new SphereGeometry(0.095, 16, 10), new MeshBasicMaterial({ color: 0xff875c, depthTest: false, depthWrite: false }));
  marker.position.set(...point);
  marker.renderOrder = 10;
  marker.userData.contact = true;
  marker.visible = visible;
  group.add(marker);
}

export function ContainerScene({ study, selection, choose, proposed, theme, provisional, mechanical, installationStepId,
  installationProgress = 0, maintenanceFocusId, selectInstallationStep, cadResult, label = 'Container 40HC', modelSpan,
  rectangularCells = false, thermalPoints, showThermalThroughGeometry = false, viewBounds, inspectAssembly = false, explodedRack = false, assemblyView,
  layoutZones, conceptView, conceptMotion, conceptHeldMotions, conceptMotionPlaying = true, onConceptMotionEnd, flowFields, packTemperatures }: {
  study: Snapshot; selection: Selection | null; choose: (selection: Selection | null) => void; proposed: boolean; theme: 'graphite' | 'daylight';
  provisional: Operation | null; mechanical?: MechanicalResult | null; installationStepId?: string | null;
  installationProgress?: number; maintenanceFocusId?: string | null; selectInstallationStep?: (id: string | null) => void;
  cadResult?: CadResult | null; label?: string; modelSpan?: number;
  rectangularCells?: boolean;
  thermalPoints?: { positionM: Point; temperatureC: number }[];
  showThermalThroughGeometry?: boolean;
  viewBounds?: [Point, Point];
  inspectAssembly?: boolean;
  explodedRack?: boolean;
  assemblyView?: AssemblyView;
  layoutZones?: { positionM: Point; sizeM: Point }[];
  conceptView?: boolean;
  conceptMotion?: ConceptMotion;
  conceptHeldMotions?: ConceptMotion[];
  conceptMotionPlaying?: boolean;
  onConceptMotionEnd?: () => void;
  flowFields?: ConceptFlowField[];
  packTemperatures?: ReadonlyMap<string, number>;
}) {
  const host = useRef<HTMLDivElement>(null);
  const state = useRef<RendererState | null>(null);
  const latestChoose = useRef(choose);
  const modelBounds = useRef<Box3>(null);
  const motion = useRef(stationaryDoor());
  const playback = useRef<{ motion: ConceptMotion; elapsed: number }>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [hasDoor, setHasDoor] = useState(false);
  const [testObstacle, setTestObstacle] = useState(false);
  const [showMaintenance, setShowMaintenance] = useState(false);
  const [doorView, setDoorView] = useState({ angle: 0, moving: false, blocked: false, target: 0 });
  const currentCad = cadResult?.revisionId === study.revisionId ? cadResult : undefined;
  const currentMechanical = mechanical?.revisionId === study.revisionId && mechanical.cadVersion === currentCad?.cadVersion ? mechanical : undefined;
  const step = currentMechanical?.installation.find((item) => item.id === installationStepId);
  const zones = currentMechanical?.maintenance;
  const partId = selectedPartId(study, selection);
  const focusZone = zones?.find((item) => item.id === maintenanceFocusId);
  const zone = focusZone ?? zones?.find((item) => item.partId === partId || item.obstacleIds.includes(partId ?? '')) ?? zones?.[0];
  const positionAt = useMemo(() => step && installationMotion(step.waypoints, step.stopAt, step.state === 'waiting' || step.state === 'unverified', installationPathStop(step)), [step]);
  const pathStop = step && installationPathStop(step);
  const contactLimit = step && pathStop ? installationProgressLimit(step.waypoints, pathStop) : null;
  const touched = contactLimit !== null && installationProgress >= contactLimit - 1e-9;
  const geometry = (step ? step.geometry : zone?.geometry) ?? currentMechanical?.geometryMode;
  const obstacleIds = step?.obstacleIds ?? (showMaintenance ? zone?.obstacleIds : undefined);
  const hasSection = assemblyView?.sectionX !== undefined;
  if (modelSpan) {
    const bounds = new Box3();
    if (viewBounds) {
      bounds.set(new Vector3(...viewBounds[0]), new Vector3(...viewBounds[1]));
    }
    for (const part of study.parts) {
      const center = new Vector3(...part.position);
      const offset = explodedRack && rackOffsets[part.id];
      if (offset) center.add(new Vector3(...offset));
      const half = new Vector3(...part.size).multiplyScalar(0.5);
      bounds.expandByPoint(center.clone().sub(half)).expandByPoint(center.add(half));
    }
    for (const route of study.routes) {
      for (const point of route.points) bounds.expandByPoint(new Vector3(...point));
    }
    modelBounds.current = bounds.isEmpty() ? null : bounds;
  }
  useEffect(() => { latestChoose.current = choose; }, [choose]);
  useEffect(() => { setShowMaintenance(false); }, [study.revisionId, currentCad?.cadVersion]);

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let renderer: WebGLRenderer;
    try { renderer = new WebGLRenderer({ alpha: true, antialias: true }); }
    catch { setUnavailable(true); return; }
    const scene = new Scene();
    const content = new Group();
    scene.add(content);
    const overlays = new Group();
    scene.add(overlays);
    const door = createDoor();
    door.visible = false;
    scene.add(door);
    const demoBlockSize = new Vector3(0.31, 0.77, 0.35);
    const demoBlock = new Mesh(new BoxGeometry(...demoBlockSize), new MeshStandardMaterial({ color: 0xce8761, roughness: 0.48 }));
    demoBlock.visible = false;
    scene.add(demoBlock);
    const camera = new OrthographicCamera(-9, 9, 5, -5, 0.1, 160);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.domElement.setAttribute('aria-hidden', 'true');
    element.append(renderer.domElement);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    controls.minZoom = 0.35;
    controls.maxZoom = 5;
    scene.add(new AmbientLight(0xffffff, conceptView ? 1.8 : 2.05));
    const key = new DirectionalLight(conceptView ? 0xf8f7ee : 0xd9e5ff, conceptView ? 2.0 : 2.3);
    key.position.set(2, 7, 4);
    scene.add(key);
    if (conceptView) {
      const fill = new DirectionalLight(0xb4cee3, 0.9);
      fill.position.set(-4, 2, -3);
      scene.add(fill);
    }
    const scale = modelSpan ? modelSpan / 14 : 1;
    camera.near = 0.1 * scale;
    camera.far = 160 * scale;
    const grid = new GridHelper(28 * scale, 28, theme === 'graphite' ? 0x41495a : 0xa1aab8, theme === 'graphite' ? 0x333943 : 0xd4d9e3);
    grid.position.y = -0.02 * scale;
    if (!conceptView) scene.add(grid);
    else grid.dispose();

    const draw = () => renderer.render(scene, camera);
    let obstacles: OBB[] = [];
    let frame = 0;
    let previousTime = 0;
    let remainder = 0;
    const showMotion = (moving: boolean) => {
      const { angle, blocked, target } = motion.current;
      const roundedAngle = Math.round(angle * 180 / Math.PI);
      setDoorView((previous) => previous.angle === roundedAngle && previous.blocked === blocked && previous.moving === moving && previous.target === target
        ? previous : { angle: roundedAngle, moving, blocked, target });
    };
    const tick = (time: number) => {
      const elapsed = previousTime ? Math.min(0.04, (time - previousTime) / 1000) : DOOR_STEP_SECONDS;
      previousTime = time;
      remainder += elapsed;
      let moving = true;
      while (moving && remainder >= DOOR_STEP_SECONDS) {
        moving = advanceDoor(motion.current, door.position, obstacles);
        remainder -= DOOR_STEP_SECONDS;
      }
      door.rotation.y = -motion.current.angle;
      showMotion(moving);
      draw();
      if (moving) frame = requestAnimationFrame(tick);
      else { frame = 0; previousTime = 0; remainder = 0; }
    };
    const moveDoor = (target = motion.current.target === 0 ? OPEN_ANGLE : 0) => {
      if (!door.visible) return;
      motion.current.target = target;
      motion.current.blocked = false;
      showMotion(true);
      if (!frame) frame = requestAnimationFrame(tick);
    };
    const configureDoor = (study: Snapshot, testObstacle: boolean, installationActive: boolean) => {
      const container = !conceptView && study.parts.find((part) => part.kind.toLowerCase() === 'container');
      setHasDoor(!!container);
      door.visible = !!container && !installationActive;
      demoBlock.visible = door.visible && testObstacle;
      if (!door.visible || !container) {
        cancelAnimationFrame(frame);
        frame = 0;
        previousTime = 0;
        remainder = 0;
        motion.current.velocity = 0;
        showMotion(false);
        return;
      }
      const [x, y, z] = container.position;
      const [width, height, depth] = container.size;
      door.position.set(x - width / 2 + 0.22, y - height / 2 + 0.13, z + depth / 2 + 0.065);
      demoBlock.position.copy(door.position).add(new Vector3(0.74, demoBlockSize.y / 2 - 0.13, 0.59));
      obstacles = study.parts.filter((part) => part.id !== container.id).map((part) => new OBB(new Vector3(...part.position), new Vector3(...part.size).multiplyScalar(0.5)));
      if (testObstacle) obstacles.push(new OBB(demoBlock.position.clone(), demoBlockSize.clone().multiplyScalar(0.5)));
      door.rotation.y = -motion.current.angle;
      if (Math.abs(motion.current.angle - motion.current.target) > 0.002) moveDoor(motion.current.target);
    };
    let fitOnResize = true;
    const fitModule = () => {
      const bounds = modelSpan && modelBounds.current;
      if (!bounds) return;
      const extent = new Vector3();
      camera.updateMatrixWorld();
      for (const x of [bounds.min.x, bounds.max.x]) {
        for (const y of [bounds.min.y, bounds.max.y]) {
          for (const z of [bounds.min.z, bounds.max.z]) {
            const point = new Vector3(x, y, z).applyMatrix4(camera.matrixWorldInverse);
            extent.max(new Vector3(Math.abs(point.x), Math.abs(point.y), 0));
          }
        }
      }
      camera.zoom = Math.min(camera.right / Math.max(extent.x, 1e-6), camera.top / Math.max(extent.y, 1e-6), 5) * 0.8;
    };
    const reset = (side?: 'top' | 'bottom') => {
      fitOnResize = true;
      camera.position.set(13 * scale, 10 * scale, 15 * scale);
      if (assemblyView?.frontFacing) camera.position.set(7 * scale, 5 * scale, 20 * scale);
      else if (assemblyView?.doorOpen) camera.position.set(-10 * scale, 8 * scale, 17 * scale);
      if (side) camera.position.set(0, (side === 'top' ? 20 : -20) * scale, 0.001 * scale);
      camera.zoom = 1;
      controls.target.set(0, 1, 0);
      if (modelSpan && modelBounds.current) {
        modelBounds.current.getCenter(controls.target);
        camera.position.add(controls.target);
      }
      controls.update();
      fitModule();
      camera.updateProjectionMatrix();
      draw();
    };
    const focus = (min: Point, max: Point) => {
      const center = new Vector3(...min).add(new Vector3(...max)).multiplyScalar(0.5);
      camera.position.add(center.clone().sub(controls.target));
      controls.target.copy(center);
      camera.zoom = Math.min(2.5, 4 / Math.max(1, new Vector3(...min).distanceTo(new Vector3(...max))));
      camera.updateProjectionMatrix();
      controls.update();
      draw();
    };
    const resize = () => {
      const { width, height } = element.getBoundingClientRect();
      if (width <= 0 || height <= 0) return;
      const aspect = width / height;
      const halfHeight = Math.max(4, 7 / aspect) * scale;
      camera.left = -halfHeight * aspect;
      camera.right = halfHeight * aspect;
      camera.top = halfHeight;
      camera.bottom = -halfHeight;
      if (fitOnResize) fitModule();
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
      draw();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    const raycaster = new Raycaster();
    raycaster.params.Line.threshold = 0.025 * scale;
    let pointerStart: Vector2 | undefined;
    const down = (event: PointerEvent) => { pointerStart = new Vector2(event.clientX, event.clientY); };
    const up = (event: PointerEvent) => {
      if (!pointerStart || pointerStart.distanceTo(new Vector2(event.clientX, event.clientY)) > 5 || event.button !== 0) return;
      const bounds = renderer.domElement.getBoundingClientRect();
      raycaster.setFromCamera(new Vector2((event.clientX - bounds.left) / bounds.width * 2 - 1, -(event.clientY - bounds.top) / bounds.height * 2 + 1), camera);
      const pickables = door.visible ? [...content.children, ...door.children] : content.children;
      const hits = raycaster.intersectObjects(pickables, false)
        .filter(({ object, point }) => object.visible && (object.userData.pick || object.userData.instancePartIds || object.userData.door)
          && renderer.clippingPlanes.every((plane) => plane.distanceToPoint(point) >= 0));
      const hit = hits.find(({ object }) => !object.userData.envelope) ?? hits[0];
      if (hit?.object.userData.door) moveDoor();
      else if (hit && hit.instanceId !== undefined) {
        const id = hit.object.userData.instancePartIds?.[hit.instanceId];
        latestChoose.current(id ? { kind: 'part', id } : null);
      }
      else latestChoose.current(hit?.object.userData.pick ?? null);
    };
    const contextLost = (event: Event) => { event.preventDefault(); setUnavailable(true); };
    renderer.domElement.addEventListener('pointerdown', down);
    renderer.domElement.addEventListener('pointerup', up);
    renderer.domElement.addEventListener('webglcontextlost', contextLost);
    controls.addEventListener('change', draw);
    controls.addEventListener('start', () => { fitOnResize = false; });
    const viewportSection = (position?: number) => {
      renderer.clippingPlanes = position === undefined ? [] : [new Plane(new Vector3(-1, 0, 0), position)];
      draw();
    };
    state.current = { draw, reset, focus, content, overlays, configureDoor, moveDoor, viewportSection };
    setUnavailable(false);
    reset();
    resize();
    return () => {
      state.current = null;
      cancelAnimationFrame(frame);
      observer.disconnect();
      renderer.domElement.removeEventListener('pointerdown', down);
      renderer.domElement.removeEventListener('pointerup', up);
      renderer.domElement.removeEventListener('webglcontextlost', contextLost);
      controls.dispose();
      disposeObject(scene);
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [theme, modelSpan, assemblyView?.frontFacing, assemblyView?.doorOpen, conceptView]);

  useEffect(() => {
    state.current?.configureDoor(study, testObstacle, !!step);
    state.current?.draw();
  }, [study, testObstacle, theme, step, modelSpan]);

  useEffect(() => {
    const current = state.current;
    if (!current) return;
    populateScene(current.content, current.draw, study, proposed, provisional, step, currentCad, rectangularCells, modelSpan, explodedRack, assemblyView, conceptView);
    current.draw();
  }, [study, proposed, theme, provisional, step, currentCad, modelSpan, rectangularCells, explodedRack,
    assemblyView?.exploded, assemblyView?.doorOpen, assemblyView?.inside, hasSection, !!assemblyView, conceptView]);

  useEffect(() => {
    const current = state.current;
    if (!current) return;
    if (!conceptMotion && !conceptHeldMotions?.length) {
      playback.current = null;
      return;
    }
    const pose = bindConceptMotion(current.content.children, conceptHeldMotions, conceptMotion);
    let frame = 0;
    const stepMs = (conceptMotion?.stepSeconds ?? 0) * 1000;
    if (conceptMotion && conceptMotion.positions.length >= 2 && Number.isFinite(stepMs) && stepMs > 0) {
      const { positions, loop } = conceptMotion;
      const clock = playback.current?.motion === conceptMotion ? playback.current : { motion: conceptMotion, elapsed: 0 };
      playback.current = clock;
      const duration = (positions.length - 1) * stepMs;
      const applyPose = () => {
        const time = clock.elapsed / stepMs;
        const lower = Math.floor(time);
        const position = positions[lower] + (positions[Math.min(lower + 1, positions.length - 1)] - positions[lower]) * (time - lower);
        pose.apply(position);
        current.draw();
      };
      let previous = performance.now();
      const play = (now: number) => {
        const elapsed = clock.elapsed + Math.max(0, now - previous);
        previous = now;
        clock.elapsed = loop ? elapsed % duration : Math.min(duration, elapsed);
        applyPose();
        if (clock.elapsed < duration) frame = requestAnimationFrame(play);
        else onConceptMotionEnd?.();
      };
      applyPose();
      if (conceptMotionPlaying && clock.elapsed < duration) frame = requestAnimationFrame(play);
    } else {
      playback.current = null;
      pose.apply();
      current.draw();
    }
    return () => {
      cancelAnimationFrame(frame);
      pose.restore();
      if (state.current === current) current.draw();
    };
  }, [conceptMotion, conceptHeldMotions, conceptMotionPlaying, onConceptMotionEnd, study, currentCad, theme, modelSpan,
    proposed, provisional, step, rectangularCells, explodedRack, assemblyView?.exploded, assemblyView?.doorOpen,
    assemblyView?.inside, hasSection, !!assemblyView, conceptView]);

  useEffect(() => {
    state.current?.viewportSection(assemblyView?.sectionX);
  }, [assemblyView?.sectionX, modelSpan, theme]);

  useEffect(() => {
    const current = state.current;
    if (!current) return;
    disposeObject(current.overlays);
    current.overlays.clear();
    for (const field of flowFields ?? []) addConceptFlow(current.overlays, field, modelSpan);
    if (thermalPoints?.length) {
      const values = thermalPoints.map(({ temperatureC }) => temperatureC);
      const low = Math.min(...values);
      const range = Math.max(...values) - low;
      const dots = new BufferGeometry();
      dots.setAttribute('position', new Float32BufferAttribute(thermalPoints.flatMap(({ positionM }) => positionM), 3));
      const color = new Color();
      dots.setAttribute('color', new Float32BufferAttribute(values.flatMap((value) => {
        color.setHSL(0.64 * (1 - (range ? (value - low) / range : 0)), 0.9, 0.58);
        return [color.r, color.g, color.b];
      }), 3));
      const samples = new Points(dots, new PointsMaterial({ size: showThermalThroughGeometry ? 5 : 4, sizeAttenuation: false,
        vertexColors: true, depthTest: !showThermalThroughGeometry, depthWrite: !showThermalThroughGeometry }));
      if (showThermalThroughGeometry) samples.renderOrder = 5;
      current.overlays.add(samples);
    }
    if (step) {
      const color = step.state === 'blocked' ? blockedEnvelope : step.state === 'ready' ? clearEnvelope : waitingEnvelope;
      for (const { min, max } of step.swept) addEnvelope(current.overlays, min, max, color);
      if (step.contact) addContactMarker(current.overlays, step.contact.point, touched);
    } else if (showMaintenance && zone) {
      const color = zone.verdict === 'fail' ? blockedEnvelope : zone.verdict === 'insufficient' ? waitingEnvelope : clearEnvelope;
      addEnvelope(current.overlays, zone.min, zone.max, color);
    }
    for (const { positionM: [x, y, z], sizeM: [width, height, depth] } of layoutZones ?? []) {
      addEnvelope(current.overlays, [x - width / 2, y - height / 2, z - depth / 2],
        [x + width / 2, y + height / 2, z + depth / 2], waitingEnvelope);
    }
    current.draw();
  }, [step, showMaintenance, zone, theme, touched, thermalPoints, showThermalThroughGeometry, modelSpan, layoutZones, flowFields]);

  useEffect(() => {
    if (!focusZone || step) return;
    setShowMaintenance(true);
    state.current?.focus(focusZone.min, focusZone.max);
  }, [focusZone, step]);

  useEffect(() => {
    if (!conceptView || !partId || partId === 'concept-site') return;
    const selected = study.parts.find((part) => part.id === partId);
    if (!selected) return;
    const mesh = state.current?.content.children.find((part) => part.userData.partId === partId);
    const center = mesh?.position.clone() ?? new Vector3(...selected.position);
    const half = new Vector3(...selected.size).multiplyScalar(0.5);
    state.current?.focus(center.clone().sub(half).toArray(), center.add(half).toArray());
  }, [conceptView, partId, study.parts]);

  useEffect(() => {
    const current = state.current;
    const position = positionAt?.(installationProgress);
    if (!current || !step || !position) return;
    for (const item of current.content.children) {
      const offset = item.userData.assemblyOffset;
      if (offset) item.position.copy(position).add(offset);
    }
    current.draw();
  }, [step, positionAt, installationProgress, study, proposed, theme, provisional, currentCad]);

  useEffect(() => {
    const current = state.current;
    if (!current) return;
    const connectionId = linkedConnection(study, selection)?.id;
    const temperatures = packTemperatures ?? assemblyView?.temperatures;
    const values = temperatures ? [...temperatures.values()] : [];
    const low = Math.min(...values), high = Math.max(...values);
    const highlight = new Color(0x7faeff);
    for (const object of current.content.children) {
      const shape = object as Mesh<BufferGeometry, MeshStandardMaterial> | LineSegments<BufferGeometry, LineBasicMaterial>;
      const data = object.userData;
      if (object instanceof InstancedMesh) {
        (data.instancePartIds as string[]).forEach((id, index) => {
          const cellId = data.slavedTemperatureIds[index];
          const value = temperatures?.get(cellId);
          object.setColorAt(index, id === partId || (partId && cellId === partId) ? highlight
            : value === undefined ? data.baseColor : assemblyTemperature(value, low, high));
        });
        if (object.instanceColor) object.instanceColor.needsUpdate = true;
        continue;
      }
      const active = (partId && data.partId === partId) || (connectionId && data.connectionId === connectionId)
        || (showMaintenance && focusZone && data.partId === focusZone.partId);
      const obstacle = obstacleIds?.includes(data.partId);
      const temperature = packTemperatures?.get(data.partId);
      if (temperature !== undefined && !active && !obstacle) shape.material.color.copy(assemblyTemperature(temperature, low, high));
      else shape.material.color.setHex(active ? 0x7faeff : obstacle ? blockedEnvelope : data.color);
      if (shape.geometry.hasAttribute('color')) {
        const vertexColors = !active && !obstacle && temperature === undefined;
        if (shape.material.vertexColors !== vertexColors) {
          shape.material.vertexColors = vertexColors;
          shape.material.needsUpdate = true;
        }
      }
    }
    current.draw();
  }, [study, selection, partId, proposed, theme, provisional, step, obstacleIds, showMaintenance, focusZone, currentCad, modelSpan,
    explodedRack, rectangularCells, assemblyView?.exploded, assemblyView?.doorOpen, assemblyView?.inside, hasSection, assemblyView?.temperatures, !!assemblyView, packTemperatures]);

  function focusMovement() {
    if (step?.swept.length) {
      const low = new Vector3(...step.swept[0].min);
      const high = new Vector3(...step.swept[0].max);
      for (const { min, max } of step.swept) {
        low.min(new Vector3(...min));
        high.max(new Vector3(...max));
      }
      state.current?.focus(low.toArray(), high.toArray());
    } else if (zone) state.current?.focus(zone.min, zone.max);
  }

  return <section className={'graphic-panel' + (conceptView ? ' concept-scene-panel' : '')}>
    <div className="panel-caption"><span><Box size={14} /> {label} {currentCad && currentCad.assets.length > 0 && <span className="tag" title="CAD STEP đã gắn">{currentCad.assets.length} STEP</span>}</span>
      <span role={inspectAssembly ? 'group' : undefined} aria-label={inspectAssembly ? 'Góc nhìn bản lắp' : undefined}>
        {inspectAssembly && <>
          <button className="button quiet" type="button" onClick={() => state.current?.reset('top')}>Mặt trên</button>
          <button className="button quiet" type="button" onClick={() => state.current?.reset('bottom')}>Mặt dưới</button>
        </>}
        <button className="icon-button" type="button" title="Đặt lại góc nhìn" aria-label="Đặt lại góc nhìn" onClick={() => state.current?.reset()}><LocateFixed size={15} /></button>
      </span>
    </div>
    <div className="scene-stage" ref={host} data-testid="container-scene" data-contact-marker={step?.contact && touched && !unavailable ? 'visible' : undefined}>
      {unavailable && <div className="scene-fallback" role="status">Thiết bị chưa mở được WebGL. Dùng cây thiết bị hoặc sơ đồ để chọn đối tượng.</div>}
      {hasDoor && !step && !unavailable && <div className="door-controls" aria-label="Mô phỏng cửa bảo trì">
        <div className="door-heading"><DoorOpen size={14} /><strong>Cửa bảo trì</strong><span className="tag">MÔ PHỎNG</span></div>
        <div className="door-actions">
          <button type="button" className="button" disabled={doorView.target === OPEN_ANGLE} onClick={() => state.current?.moveDoor(OPEN_ANGLE)}>Mở cửa</button>
          <button type="button" className="button" disabled={doorView.target === 0} onClick={() => state.current?.moveDoor(0)}>Đóng cửa</button>
          <span className="mono door-angle" aria-label="Góc cửa">{doorView.angle}°</span>
        </div>
        <label className="door-option"><input type="checkbox" checked={testObstacle} disabled={doorView.angle > 0 || doorView.moving} onChange={(event) => setTestObstacle(event.target.checked)} /> Vật cản mẫu</label>
        <p className={doorView.blocked ? 'door-state blocked' : 'door-state'} role="status">
          {doorView.blocked ? 'Dừng vì chạm vật cản.' : doorView.moving ? 'Cửa đang chuyển động.' : doorView.angle > 0 ? 'Đã mở đến giới hạn 105°.' : 'Cửa đã đóng.'}
        </p>
      </div>}
      {!unavailable && (step || !!zones?.length) && <div className="mechanical-controls" aria-label="Vùng thao tác cơ khí">
        {step
          ? <div className="mechanical-title"><ScanLine size={13} /><strong>{step.label}</strong></div>
          : <label className="mechanical-title"><input type="checkbox" checked={showMaintenance}
              onChange={(event) => setShowMaintenance(event.target.checked)} /> Vùng bảo trì</label>}
        {(step || showMaintenance) && <div className="mechanical-detail">
          {!step && zone && <span>{zone.label}</span>}
          {currentMechanical && <span className="mechanical-provenance" title={currentMechanical.revisionId + ' · ' + currentMechanical.source}>
            {geometryLabel(geometry)} · CAD v{currentMechanical.cadVersion} · r{study.revisionNumber}
          </span>}
          {step?.state === 'blocked' && <span className="mechanical-warning">{pathStop && !touched ? 'Có vật cản trên tuyến' : 'Dừng tại vật cản'}</span>}
          {step?.contact && <span>Tiếp xúc đầu tiên · đoạn {step.contact.segmentIndex + 1} · {number(step.contact.fraction * 100)}% đoạn
            {step.contact.resolutionM > 0 && <> · độ phân giải {number(step.contact.resolutionM, 1000)} mm</>}</span>}
          {step?.contact && touched && <output aria-label="Điểm tiếp xúc XYZ" className="mono">{step.contact.point.map((coordinate) => number(coordinate)).join(' · ')} m</output>}
          {step?.state === 'unverified' && <span className="mechanical-warning">Chưa xác minh tuyến lắp. Giữ ở vị trí bắt đầu.</span>}
          {step?.state === 'waiting' && <span className="mechanical-warning">Chờ bước phụ thuộc</span>}
          {!step && zone?.verdict === 'insufficient' && <span className="mechanical-warning">Chưa xác minh vùng bảo trì.</span>}
          {!step && zone?.overlapM3 != null && zone.overlapM3 > 0 && <span>Thể tích giao {number(zone.overlapM3, 1000)} L</span>}
          {(step?.analysisError ?? (!step && zone?.analysisError)) && <span className="mechanical-warning">{step?.analysisError ?? zone?.analysisError}</span>}
          {(!step || !!step.swept.length) && <button type="button" className="button" onClick={focusMovement}>Đưa vào tầm nhìn</button>}
          {step && selectInstallationStep && <button type="button" className="button" onClick={() => selectInstallationStep(null)}>Thoát mô phỏng</button>}
          {!!obstacleIds?.length && <div className="mechanical-obstacles" aria-label="Vật cản">
            {obstacleIds.map((id) => <button className="button" type="button" key={id} onClick={() => choose({ kind: 'part', id })}>
              {study.parts.find((part) => part.id === id)?.label ?? id}
            </button>)}
          </div>}
        </div>}
      </div>}
    </div>
    <div className="panel-foot"><MousePointer2 size={12} /> Kéo để xoay · Cuộn để thu phóng <span className="mono">X · Y · Z (m)</span></div>
  </section>;
}
