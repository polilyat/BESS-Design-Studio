import { useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react';
import type { Analysis, CadGeometry, CadInstance, CadPlaced, CadVector, Design, PointMm, Route } from './contracts';
import { cadPlanPlacement, type CadPlacement } from './cadPlanPlacement';
import { instanceBranch } from './cadInstanceTree';
import './viewer.css';

export type ViewerSelection = {
  kind: 'route' | 'port' | 'equipment' | 'cell' | 'cad';
  id: string;
  routeId?: string;
  time?: string;
  end?: 'from' | 'to';
  metric?: 'tmax' | 'delta';
  waypointIndex?: number;
};

type ViewerProps = {
  mode: 'sld' | 'plan' | 'thermal';
  design: Design;
  analysis: Analysis | null;
  selection: ViewerSelection | null;
  onSelect: (selection: ViewerSelection) => void;
  onMoveRoutePoint: (routeId: string, index: number, point: PointMm) => void;
  proposedRoute?: Route;
  cadGeometry?: CadGeometry;
  cadDraft?: boolean;
  savedCadGeometry?: CadGeometry;
  canMoveCad?: boolean;
  cadLocks?: ReadonlyMap<string,string>;
  onMoveCad?: (id: string, positionMm: CadVector, expectedDesign: Design) => void;
};

const width = 748;
const planHeight = 355;
const zoomSteps = [1, 1.5, 2, 3];
const screenNumber = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
const point = (xMm: number, yMm: number): PointMm => ({ xMm, yMm });
const planPoint = ([x, y]: CadVector) => point(x, y);
const finitePoint = (p: PointMm) => Number.isFinite(p.xMm) && Number.isFinite(p.yMm);
const coordinateList = (points: PointMm[]) => points.map(({ xMm, yMm }) => xMm + ',' + yMm).join(' ');
const noCadInstances: CadPlaced[] = [];
const arrowDirections: Record<string, readonly [number, number]> = {
  ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1],
};

function planLabel(anchor: PointMm, label: string, sceneWidth: number, fontSize: number) {
  const towardLeft = anchor.xMm > sceneWidth / 2;
  const x = anchor.xMm + (towardLeft ? -10 : 10);
  const available = (towardLeft ? x : sceneWidth - x) - 5;
  const characters = Array.from(label);
  const limit = Math.max(1, Math.floor(available / (fontSize * 0.62)));
  return { x, anchor: towardLeft ? 'end' as const : 'start' as const,
    text: characters.length > limit ? characters.slice(0, limit - 1).join('') + '…' : label };
}

function fitPlan(points: PointMm[], viewWidth: number, viewHeight: number, minimumSpan = 250) {
  const bounds = points.filter(finitePoint).reduce((b, p) => [
    Math.min(b[0], p.xMm), Math.min(b[1], p.yMm), Math.max(b[2], p.xMm), Math.max(b[3], p.yMm),
  ], [Infinity, Infinity, -Infinity, -Infinity]);
  const [minX, minY, maxX, maxY] = Number.isFinite(bounds[0]) ? bounds : [0, 0, 0, 0];
  const padding = Math.min(32, viewWidth / 6, viewHeight / 6);
  const scale = Math.min((viewWidth - 2 * padding) / Math.max(maxX - minX, minimumSpan),
    (viewHeight - 2 * padding) / Math.max(maxY - minY, minimumSpan));
  const centerX = (maxX + minX) / 2;
  const centerY = (maxY + minY) / 2;
  return {
    project: (p: PointMm) => point(viewWidth / 2 + (p.xMm - centerX) * scale, viewHeight / 2 - (p.yMm - centerY) * scale),
    unproject: (p: PointMm) => point(centerX + (p.xMm - viewWidth / 2) / scale, centerY - (p.yMm - viewHeight / 2) / scale),
    scale,
  };
}

function selectable(label: string, selected: boolean, select: () => void) {
  return {
    role: 'button',
    tabIndex: 0,
    'aria-label': label,
    'aria-pressed': selected,
    onClick: select,
    onKeyDown: (event: KeyboardEvent<SVGGElement>) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        select();
      }
    },
  } as const;
}

function portsForRoute(route: Route) {
  return [
    { end: 'from' as const, actual: route.fromPortId, expected: route.expectedFromPortId },
    { end: 'to' as const, actual: route.toPortId, expected: route.expectedToPortId },
  ];
}

type PointDrag = {
  design: Design;
  routeId: string;
  index: number;
  pointerId: number;
  origin: PointMm;
  grab: PointMm;
  next: PointMm;
};

type ViewPan = { pointerId: number; clientX: number; clientY: number; left: number; top: number };
type CadPointerFrame = { inverse: DOMMatrix; unproject: (point: PointMm) => PointMm };
type CadMoveTarget = { placed: CadPlaced; instance: CadInstance; parentYaw: number };
type CadDrag = CadMoveTarget & {
  design: Design; pointerId: number; frame: CadPointerFrame;
  clientX: number; clientY: number; grab: PointMm; gridMm?: number;
  movingIds: Set<string>; next?: CadPlacement;
};

function NetworkView({ mode, design, selection, onSelect, onMoveRoutePoint, proposedRoute, cadGeometry, cadDraft,
  savedCadGeometry, canMoveCad, cadLocks, onMoveCad }: ViewerProps) {
  const plan = mode === 'plan';
  const cadInstances = plan ? cadGeometry?.instances ?? noCadInstances : noCadInstances;
  const hasDrawing = cadInstances.length > 0 || design.equipment.length > 0 || design.routes.length > 0;
  const stage = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<PointDrag | null>(null);
  const pan = useRef<ViewPan | null>(null);
  const cadDrag = useRef<CadDrag | null>(null);
  const [draft, setMoving] = useState<PointDrag | null>(null);
  const [cadGesture, setCadGesture] = useState<CadDrag | null>(null);
  const [cadMoveMode, setCadMoveMode] = useState(false);
  const [snap, setSnap] = useState(false);
  const [gridText, setGridText] = useState('25');
  const [viewport, setViewport] = useState({ width, height: planHeight });
  const [zoomIndex, setZoomIndex] = useState(0);
  const [focusedPoints, setFocusedPoints] = useState<PointMm[] | null>(null);
  const [panning, setPanning] = useState(false);
  const moving = draft?.design === design ? draft : null;
  const gridId = useId();
  const sceneWidth = plan ? viewport.width : width;
  const zoom = zoomSteps[zoomIndex];
  const gridValue = Number(gridText);
  const validGrid = Number.isFinite(gridValue) && gridValue > 0 && gridValue <= 1e9;
  const gridMm = snap && validGrid ? gridValue : undefined;
  const cadMoveReady = plan && cadMoveMode && canMoveCad && (!snap || validGrid);
  const activeCad = cadMoveReady && cadGesture?.design === design && cadGesture.gridMm === gridMm
    ? cadGesture : undefined;
  const oldFootprints = useMemo(() => {
    if (!plan || !cadGeometry || !savedCadGeometry) return noCadInstances;
    const current = new Map(cadInstances.map(item => [item.id, item]));
    return savedCadGeometry.instances.filter(item => {
      const now = current.get(item.id);
      return !!item.outlineMm.length && (!now || item.outlineMm.some((corner, index) =>
        corner.some((value, axis) => value !== now.outlineMm[index]?.[axis])));
    });
  }, [plan, cadGeometry, savedCadGeometry, cadInstances]);

  useLayoutEffect(() => {
    const element = stage.current;
    if (!element) return;
    const measure = () => {
      const next = { width: element.clientWidth, height: element.clientHeight };
      if (next.width > 0 && next.height > 0) {
        setViewport((old) => old.width === next.width && old.height === next.height ? old : next);
      }
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [hasDrawing]);

  useLayoutEffect(() => {
    const element = stage.current;
    if (!element) return;
    element.scrollLeft = (element.scrollWidth - element.clientWidth) / 2;
    element.scrollTop = (element.scrollHeight - element.clientHeight) / 2;
  }, [hasDrawing, zoom, viewport, focusedPoints]);

  const layout = useMemo(() => {
    const coordinates = fitPlan(focusedPoints ?? [
      ...design.equipment.flatMap(({ ports }) => ports),
      ...design.routes.flatMap(({ points }) => points),
      ...(proposedRoute?.points ?? []),
      ...cadInstances.flatMap(item => [item.worldOriginMm, ...item.outlineMm].map(planPoint)),
      ...oldFootprints.flatMap(item => item.outlineMm.map(planPoint)),
    ], sceneWidth, viewport.height, focusedPoints ? 50 : 250);
    const sources = new Set(design.routes.flatMap(({ fromPortId, expectedFromPortId }) => [fromPortId, expectedFromPortId]));
    const portLocations = new Map<string, { p: PointMm; side: number }>();
    let rowTop = 35;
    let rowHeight = 0;
    const equipment = design.equipment.map((item, index) => {
      const left = item.ports.filter((port) => !sources.has(port.id));
      const right = item.ports.filter((port) => sources.has(port.id));
      const boxHeight = Math.max(55, Math.max(left.length, right.length) * 20 + 15);
      if (index && index % 3 === 0) {
        rowTop += rowHeight + 80;
        rowHeight = 0;
      }
      rowHeight = Math.max(rowHeight, boxHeight);
      const box = { x: 65 + (index % 3) * 223, y: rowTop, width: 144, height: boxHeight };
      for (const [side, ports] of [[-1, left], [1, right]] as const) {
        ports.forEach((port, i) => {
          if (plan && !finitePoint(port)) return;
          const p = plan ? coordinates.project(port) : point(box.x + (side === 1 ? box.width : 0),
            box.y + (i + 1) * box.height / (ports.length + 1));
          portLocations.set(port.id, { p, side });
        });
      }
      const plottedPorts = item.ports.flatMap(({ id }) => {
        const p = portLocations.get(id)?.p;
        return p ? [p] : [];
      });
      return { item, box, plottedPorts };
    });
    return { coordinates, portLocations, equipment, layoutHeight: rowTop + rowHeight + 36 };
  }, [design, plan, sceneWidth, viewport.height, proposedRoute, cadInstances, oldFootprints, focusedPoints]);

  function selectionFootprint(): PointMm[] {
    if (!selection) return [];
    if (selection.kind === 'route') {
      const route = design.routes.find(item => item.id === selection.id);
      if (!route) return [];
      const waypoint = selection.waypointIndex !== undefined && route.points[selection.waypointIndex];
      return waypoint ? [waypoint] : route.points;
    }
    if (selection.kind === 'cad' && design.cadModel) {
      const ids = new Set(instanceBranch(design.cadModel, selection.id).map(item => item.id));
      return cadInstances.filter(item => ids.has(item.id)).flatMap(item =>
        [item.worldOriginMm, ...item.outlineMm].map(planPoint));
    }
    return design.equipment.flatMap(eq => eq.ports.filter(port =>
      (selection.kind === 'port' && port.id === selection.id) || (selection.kind === 'equipment' && eq.id === selection.id)));
  }

  const selectedRoute = selection?.kind === 'route' ? selection.id : selection?.routeId;
  const connection = (portId: string) => {
    const candidates = design.routes.flatMap((route) => portsForRoute(route).flatMap(({ actual, expected, end }) =>
      actual === portId || expected === portId ? [{ routeId: route.id, end }] : []));
    return candidates.find(({ routeId }) => routeId === selectedRoute) ?? (candidates.length === 1 ? candidates[0] : undefined);
  };
  const choosePort = (portId: string) => onSelect({ kind: 'port', id: portId, ...connection(portId) });
  const openRows = new Map<string, number>();
  if (!plan) {
    for (const route of design.routes) {
      if (portsForRoute(route).some(({ actual, expected }) => !layout.portLocations.has(actual) &&
        !layout.portLocations.has(expected))) openRows.set(route.id, openRows.size);
    }
  }
  const fallbackTop = Math.max(110, layout.layoutHeight);
  const sceneHeight = plan ? viewport.height : Math.max(230, fallbackTop + openRows.size * 45);
  const labelScale = zoom * Math.min(viewport.width / sceneWidth, viewport.height / sceneHeight);
  const labelFontSize = Math.min(20, 11 / labelScale);
  const selectedInstance = selection?.kind === 'cad' ? cadInstances.find(item => item.id === selection.id) : undefined;
  const clashes = new Set(cadGeometry?.clashes.flatMap(({ firstId, secondId }) => [firstId, secondId]) ?? []);
  const modelInstances = new Map(design.cadModel?.instances.map(item => [item.id, item]));
  const worldInstances = new Map(cadInstances.map(item => [item.id, item]));
  const snapPixels = cadMoveMode && gridMm !== undefined ? layout.coordinates.scale * gridMm : undefined;
  const snapOrigin = layout.coordinates.project(point(0, 0));

  function startPan(event: PointerEvent<SVGSVGElement>) {
    const element = stage.current;
    if (!element || zoom === 1 || event.button !== 0 || drag.current || pan.current || cadDrag.current ||
        !(event.target === event.currentTarget || (event.target as Element).hasAttribute('data-canvas-background'))) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    event.currentTarget.setPointerCapture(event.pointerId);
    pan.current = { pointerId: event.pointerId, clientX: event.clientX, clientY: event.clientY,
      left: element.scrollLeft, top: element.scrollTop };
    setPanning(true);
  }

  function endPan(restore: boolean, pointerId?: number) {
    const current = pan.current;
    if (!current || (pointerId !== undefined && pointerId !== current.pointerId)) return;
    pan.current = null;
    setPanning(false);
    if (restore) stage.current?.scrollTo(current.left, current.top);
    if (svg.current?.hasPointerCapture(current.pointerId)) svg.current.releasePointerCapture(current.pointerId);
  }

  function pointerPoint(event: PointerEvent<SVGElement>, frame?: CadPointerFrame) {
    const inverse = frame?.inverse ?? svg.current?.getScreenCTM()?.inverse();
    if (!inverse) return null;
    const local = new DOMPoint(event.clientX, event.clientY).matrixTransform(inverse);
    if (!Number.isFinite(local.x) || !Number.isFinite(local.y)) return null;
    return (frame?.unproject ?? layout.coordinates.unproject)(point(local.x, local.y));
  }

  function cadMoveTarget(placed: CadPlaced): CadMoveTarget | undefined {
    const instance = modelInstances.get(placed.id);
    if (!cadMoveReady || !instance || instance.anchorPortId || cadLocks?.has(placed.id)) return;
    const parent = instance.parentId ? worldInstances.get(instance.parentId) : undefined;
    if (instance.parentId && !parent) return;
    return { placed, instance, parentYaw: parent?.worldYawDeg ?? 0 };
  }

  function startCadDrag(event: PointerEvent<SVGGElement>, target: CadMoveTarget) {
    if (event.button !== 0 || drag.current || pan.current || cadDrag.current || !svg.current) return;
    const screen = svg.current.getScreenCTM();
    if (!screen) return;
    const frame = { inverse: screen.inverse(), unproject: layout.coordinates.unproject };
    const grab = pointerPoint(event, frame);
    if (!grab) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    onSelect({ kind: 'cad', id: target.instance.id });
    svg.current.setPointerCapture(event.pointerId);
    const movingIds = new Set([target.instance.id]);
    for (const movable of cadInstances) {
      let ancestor = movable.parentId;
      while (ancestor) {
        if (movingIds.has(ancestor)) {
          movingIds.add(movable.id);
          break;
        }
        ancestor = worldInstances.get(ancestor)?.parentId;
      }
    }
    cadDrag.current = { ...target, design, pointerId: event.pointerId, clientX: event.clientX, clientY: event.clientY,
      frame, grab, gridMm, movingIds };
  }

  function moveCadDrag(event: PointerEvent<SVGSVGElement>, current: CadDrag) {
    if (!cadMoveReady || current.design !== design || current.gridMm !== gridMm || current.frame.unproject !== layout.coordinates.unproject) {
      endCadDrag(false, event.pointerId);
      return;
    }
    if (!current.next && Math.hypot(event.clientX - current.clientX, event.clientY - current.clientY) < 4) return;
    const cursor = pointerPoint(event, current.frame);
    if (!cursor) return;
    const delta = point(cursor.xMm - current.grab.xMm, cursor.yMm - current.grab.yMm);
    const next = cadPlanPlacement(current.instance.positionMm, current.placed.worldOriginMm, delta, current.parentYaw, current.gridMm);
    cadDrag.current = { ...current, next };
    setCadGesture(cadDrag.current);
  }

  function endCadDrag(commit: boolean, pointerId?: number) {
    const current = cadDrag.current;
    if (!current || (pointerId !== undefined && current.pointerId !== pointerId)) return;
    cadDrag.current = null;
    setCadGesture(null);
    if (svg.current?.hasPointerCapture(current.pointerId)) svg.current.releasePointerCapture(current.pointerId);
    if (commit && cadMoveReady && current.design === design && current.gridMm === gridMm
      && current.frame.unproject === layout.coordinates.unproject && current.next
      && (current.next.worldDelta.xMm !== 0 || current.next.worldDelta.yMm !== 0)) {
      onMoveCad?.(current.instance.id, current.next.positionMm, current.design);
    }
  }

  function nudgeCad(event: KeyboardEvent<SVGGElement>, target: CadMoveTarget) {
    const direction = arrowDirections[event.key];
    if (!direction || cadDrag.current || drag.current || pan.current) return;
    event.preventDefault();
    event.stopPropagation();
    const step = (gridMm ?? 1) * (event.shiftKey ? 10 : 1);
    const delta = point(direction[0] * step, direction[1] * step);
    const next = cadPlanPlacement(target.instance.positionMm, target.placed.worldOriginMm, delta, target.parentYaw, gridMm);
    if (next.worldDelta.xMm !== 0 || next.worldDelta.yMm !== 0) onMoveCad?.(target.instance.id, next.positionMm, design);
  }

  function startDrag(event: PointerEvent<SVGCircleElement>, routeId: string, index: number, p: PointMm) {
    if (!plan || event.button !== 0 || drag.current || cadDrag.current || !svg.current) return;
    const grab = pointerPoint(event);
    if (!grab) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    onSelect({ kind: 'route', id: routeId, routeId, waypointIndex: index });
    if (canMoveCad === false) return;
    svg.current.setPointerCapture(event.pointerId);
    const next = { design, routeId, index, pointerId: event.pointerId, origin: p, grab, next: p };
    drag.current = next;
    setMoving(next);
  }

  function moveDrag(event: PointerEvent<SVGSVGElement>) {
    const activePan = pan.current;
    if (activePan?.pointerId === event.pointerId) {
      stage.current?.scrollTo(activePan.left - (event.clientX - activePan.clientX),
        activePan.top - (event.clientY - activePan.clientY));
      return;
    }
    const currentCad = cadDrag.current;
    if (currentCad?.pointerId === event.pointerId) {
      moveCadDrag(event, currentCad);
      return;
    }
    const current = drag.current;
    if (!current || current.pointerId !== event.pointerId) return;
    if (current.design !== design) {
      endDrag(false, event.pointerId);
      return;
    }
    const cursor = pointerPoint(event);
    if (!cursor) return;
    const next = point(Math.round(current.origin.xMm + cursor.xMm - current.grab.xMm),
      Math.round(current.origin.yMm + cursor.yMm - current.grab.yMm));
    drag.current = { ...current, next };
    setMoving(drag.current);
  }

  function endDrag(commit: boolean, pointerId?: number) {
    const current = drag.current;
    if (!current || (pointerId !== undefined && pointerId !== current.pointerId)) return;
    drag.current = null;
    setMoving(null);
    if (svg.current?.hasPointerCapture(current.pointerId)) svg.current.releasePointerCapture(current.pointerId);
    if (commit && current.design === design &&
        (current.next.xMm !== current.origin.xMm || current.next.yMm !== current.origin.yMm)) {
      onMoveRoutePoint(current.routeId, current.index, current.next);
    }
  }

  function moveWithKey(event: KeyboardEvent<SVGCircleElement>, routeId: string, index: number, p: PointMm) {
    const direction = arrowDirections[event.key];
    if (!direction || drag.current || canMoveCad === false) return;
    event.preventDefault();
    const step = event.shiftKey ? 10 : 1;
    onMoveRoutePoint(routeId, index, point(p.xMm + direction[0] * step, p.yMm + direction[1] * step));
  }

  if (!hasDrawing) {
    return <p className="engineering-viewer-empty">{plan ? 'Chưa có cấu kiện, thiết bị hoặc tuyến cáp trên mặt bằng.' : 'Chưa có thiết bị hoặc tuyến cáp trong thiết kế.'}</p>;
  }

  const selectedWire = design.routes.find(({ id }) => id === selectedRoute);
  const activeIndex = selection?.kind === 'route' && selection.id === selectedWire?.id ? selection.waypointIndex : undefined;
  const activePoint = activeIndex===undefined ? undefined : selectedWire?.points[activeIndex];
  const focusMarker = activePoint ? layout.coordinates.project(moving && moving.index===activeIndex ? moving.next : activePoint) : undefined;
  const cadWorldDelta = activeCad?.next?.worldDelta;
  const frameCaption = moving ? `P${moving.index} · X ${screenNumber.format(moving.next.xMm)} mm · Y ${screenNumber.format(moving.next.yMm)} mm`
    : cadWorldDelta && activeCad ? 'Đang di chuyển '+activeCad.instance.id+' · ΔX '+screenNumber.format(cadWorldDelta.xMm)+' mm · ΔY '+screenNumber.format(cadWorldDelta.yMm)+' mm'
    : selectedInstance ? selectedInstance.id + ' · X/Y/Z ' + selectedInstance.worldOriginMm.map(value => screenNumber.format(value)).join(' / ') + ' mm · Z ' + screenNumber.format(selectedInstance.worldYawDeg) + '°'
    : zoom > 1 ? 'Kéo vùng trống hoặc dùng phím mũi tên trên bản vẽ để dịch khung.'
      : plan && selectedWire?.points.length ? 'Phím mũi tên dịch điểm 1 mm. Giữ Shift để dịch 10 mm. Escape hủy kéo.'
        : plan ? 'Chọn cấu kiện hoặc tuyến cáp trên mặt bằng.' : 'Chọn đường nối, thiết bị hoặc cổng trên sơ đồ.';

  return <section className="engineering-viewer engineering-viewer-network" aria-label={plan ? 'Mặt bằng CAD' : 'Sơ đồ một sợi'}>
    <header className="engineering-viewer-caption">
      <strong>{plan ? 'Mặt bằng XY' : 'Sơ đồ một sợi'}</strong>
      {plan ? <span>+X phải · +Y lên · mm</span> : <span>Đường đứt nét · đầu nối cần kiểm tra</span>}
      {plan && !!cadInstances.length && cadDraft && <span className="engineering-viewer-drag-hint">Bản xem trước CAD</span>}
      {plan && !!oldFootprints.length && <span>Nét đứt xám · vị trí đã lưu</span>}
      {plan && selectedWire?.points.length ? <span className="engineering-viewer-drag-hint">Kéo điểm neo tròn</span> : null}
      {plan && !!cadInstances.length && <div className="engineering-viewer-cad-tools" role="group" aria-label="Đặt cấu kiện bằng chuột và bàn phím">
        <button type="button" disabled={!canMoveCad} aria-pressed={cadMoveMode} onClick={() => {
          endCadDrag(false);
          setCadMoveMode(value => !value);
        }}>Di chuyển cấu kiện</button>
        {cadMoveMode && <>
          <label className="engineering-viewer-cad-snap"><input type="checkbox" disabled={!canMoveCad} checked={snap}
            onChange={event => setSnap(event.target.checked)} />Bắt lưới</label>
          {snap && <label>Bước lưới (mm)<input type="number" step="any" max={1e9} disabled={!canMoveCad}
            value={gridText} aria-invalid={!validGrid} onChange={event => setGridText(event.target.value)} /></label>}
          {snap && !validGrid && <span role="status">Bước lưới phải lớn hơn 0 và tối đa 1.000.000.000 mm.</span>}
          {selectedInstance?.anchorPortId && <span>XY khóa tại cổng {selectedInstance.anchorPortId}</span>}
          {selectedInstance && cadLocks?.has(selectedInstance.id) && <span>Khóa theo lớp {cadLocks.get(selectedInstance.id)}</span>}
          {!selectedInstance?.anchorPortId && !cadLocks?.has(selectedInstance?.id??'') && <span>Kéo hoặc dùng phím mũi tên · Shift ×10 · Esc hủy kéo</span>}
        </>}
      </div>}
      <div className="engineering-viewer-zoom" role="group" aria-label="Tỷ lệ hiển thị">
        <button type="button" disabled={zoomIndex === 0} aria-label="Thu nhỏ bản vẽ" title="Thu nhỏ bản vẽ"
          onClick={() => setZoomIndex((current) => Math.max(0, current - 1))}>−</button>
        <button type="button" aria-label="Vừa khung bản vẽ" onClick={() => { setFocusedPoints(null); setZoomIndex(0); }}>Vừa khung</button>
        {plan && <button type="button" disabled={!selection} aria-label="Phóng vừa đối tượng đã chọn"
          onClick={() => {
            const footprint = selectionFootprint();
            if (footprint.length) { setFocusedPoints(footprint); setZoomIndex(0); }
          }}>Vừa đối tượng</button>}
        <button type="button" disabled={zoomIndex === zoomSteps.length - 1} aria-label="Phóng to bản vẽ" title="Phóng to bản vẽ"
          onClick={() => setZoomIndex((current) => Math.min(zoomSteps.length - 1, current + 1))}>+</button>
      </div>
    </header>
    <div className="engineering-viewer-stage" ref={stage} data-zoomed={zoom > 1} data-panning={panning}>
    <svg className="engineering-viewer-canvas" viewBox={`0 0 ${sceneWidth} ${sceneHeight}`} ref={svg}
      preserveAspectRatio="xMidYMid meet" tabIndex={zoom > 1 ? 0 : undefined}
      style={{ width: `${zoom * 100}%`, height: `${zoom * 100}%`,
        '--viewer-label-size': labelFontSize + 'px' } as CSSProperties}
      aria-label={plan ? 'Mặt bằng cấu kiện và tuyến cáp theo tọa độ thiết kế' : 'Kết nối thiết bị và terminal'}
      onPointerDown={startPan}
      onPointerMove={moveDrag}
      onPointerUp={(event) => {
        if (cadDrag.current?.pointerId === event.pointerId) moveCadDrag(event, cadDrag.current);
        endCadDrag(true, event.pointerId);
        endPan(false, event.pointerId);
        endDrag(true, event.pointerId);
      }}
      onPointerCancel={(event) => {
        endCadDrag(false, event.pointerId);
        endPan(true, event.pointerId);
        endDrag(false, event.pointerId);
      }}
      onLostPointerCapture={(event) => {
        endCadDrag(false, event.pointerId);
        endPan(false, event.pointerId);
        endDrag(false, event.pointerId);
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && (drag.current || pan.current || cadDrag.current)) {
          event.preventDefault();
          event.stopPropagation();
          endDrag(false);
          endPan(true);
          endCadDrag(false);
        } else if (event.target === event.currentTarget && zoom > 1) {
          const dx = event.key === 'ArrowLeft' ? -30 : event.key === 'ArrowRight' ? 30 : 0;
          const dy = event.key === 'ArrowUp' ? -30 : event.key === 'ArrowDown' ? 30 : 0;
          if (dx || dy) {
            event.preventDefault();
            stage.current?.scrollBy(dx, dy);
          }
        }
      }}>
      <defs><pattern id={gridId} width={snapPixels ?? 20} height={snapPixels ?? 20} patternUnits="userSpaceOnUse"
        x={snapPixels === undefined ? 0 : snapOrigin.xMm - 1} y={snapPixels === undefined ? 0 : snapOrigin.yMm - 1}>
        {(snapPixels === undefined || snapPixels >= 6) && <circle cx="1" cy="1" r="1" className="engineering-viewer-dot" />}
      </pattern></defs>
      <rect width={sceneWidth} height={sceneHeight} fill={`url(#${gridId})`} data-canvas-background="" />
      {oldFootprints.map(item => <polygon key={item.id} className="engineering-viewer-cad-previous"
        points={coordinateList(item.outlineMm.map(vertex => layout.coordinates.project(planPoint(vertex))))} />)}
      {[...cadInstances.filter(item => item.id !== selectedInstance?.id), ...(selectedInstance ? [selectedInstance] : [])].map(item => {
        const origin = layout.coordinates.project(planPoint(item.worldOriginMm));
        const selected = item.id === selectedInstance?.id;
        const label = planLabel(origin, item.id, sceneWidth, labelFontSize);
        const target = cadMoveTarget(item);
        const moving = !!cadWorldDelta && !!activeCad?.movingIds.has(item.id);
        const selectProps = selectable('Cấu kiện CAD ' + item.id, selected, () => onSelect({ kind: 'cad', id: item.id }));
        return <g key={item.id} className="engineering-viewer-cad" data-clash={!moving && clashes.has(item.id)} data-kind={item.kind}
          data-movable={!!target} data-moving={moving}
          transform={moving ? `translate(${cadWorldDelta.xMm * layout.coordinates.scale} ${-cadWorldDelta.yMm * layout.coordinates.scale})` : undefined}
          {...selectProps} aria-keyshortcuts={target ? 'ArrowUp ArrowDown ArrowLeft ArrowRight' : undefined}
          onPointerDown={target ? event => startCadDrag(event, target) : undefined}
          onKeyDown={event => {
            selectProps.onKeyDown(event);
            if (target) nudgeCad(event, target);
          }}>
          <title>{item.id + ' · ' + item.label + (!moving && clashes.has(item.id) ? ' · Va chạm' : '')}</title>
          {item.outlineMm.length
            ? <polygon points={coordinateList(item.outlineMm.map(vertex => layout.coordinates.project(planPoint(vertex))))} />
            : <><circle cx={origin.xMm} cy={origin.yMm} r="7" />
              <path d={`M${origin.xMm - 5} ${origin.yMm}h10m-5 -5v10`} /></>}
          {(selected || item.kind === 'assembly') && <text x={label.x} y={origin.yMm - 8} textAnchor={label.anchor}>{label.text}</text>}
        </g>;
      })}
      {plan && proposedRoute && <polyline className="dw-proposed-route" points={coordinateList(proposedRoute.points.map(layout.coordinates.project))} aria-label={'Tuyến đề xuất · '+proposedRoute.id}><title>{'Tuyến đề xuất · '+proposedRoute.id}</title></polyline>}
      {design.routes.map((route) => {
        const selected = route.id === selectedRoute;
        const ends = portsForRoute(route).map(({ actual, expected, end }) => {
          const actualLocation = layout.portLocations.get(actual);
          const expectedLocation = layout.portLocations.get(expected);
          const fallback = route.points[end === 'from' ? 0 : route.points.length - 1];
          const missing = !actualLocation;
          const p = actualLocation?.p ??
            (plan && fallback && finitePoint(fallback) ? layout.coordinates.project(fallback) :
              expectedLocation ? point(expectedLocation.p.xMm + 24 * expectedLocation.side, expectedLocation.p.yMm) :
                plan ? undefined : point(end === 'from' ? 62 : width - 62, fallbackTop + (openRows.get(route.id) ?? 0) * 45));
          return { p, missing, id: expected || actual, end };
        });
        const from = ends[0].p;
        const to = ends[1].p;
        const midX = from && to ? (from.xMm + to.xMm) / 2 : 0;
        const orthogonal = from && to ? [from, point(midX, from.yMm), point(midX, to.yMm), to] : [];
        const anchors = plan ? route.points.flatMap((p, i) => {
          const active = moving?.routeId === route.id && moving.index === i ? moving.next : p;
          return finitePoint(active) ? [layout.coordinates.project(active)] : [];
        }) : [];
        const wirePoints = plan ? [
          ...(!ends[0].missing && from ? [from] : []),
          ...anchors,
          ...(!ends[1].missing && to ? [to] : []),
        ] : orthogonal;
        const labeled = selected || !plan;
        const labelPoint = wirePoints[Math.floor((wirePoints.length - 1) / 2)];
        const warning = ends.some(({ missing }) => missing)
          || route.fromPortId !== route.expectedFromPortId || route.toPortId !== route.expectedToPortId;
        return <g key={route.id}>
          {wirePoints.length > 1 && <g className="engineering-viewer-wire" data-alert={warning}
            {...selectable('Tuyến ' + route.id, selected, () => onSelect({ kind: 'route', id: route.id }))}>
            <title>{route.id}</title>
            <polyline points={coordinateList(wirePoints)} className="engineering-viewer-wire-hit" />
            <polyline points={coordinateList(wirePoints)} className="engineering-viewer-wire-stroke" />
            {labeled && labelPoint && <text x={labelPoint.xMm} y={labelPoint.yMm - 9} textAnchor="middle">{route.id}</text>}
          </g>}
          {ends.map(({ p, missing, id, end }) => missing && p && <g key={end} className="engineering-viewer-unconnected"
            {...selectable(`Đầu ${end === 'from' ? 'đi' : 'đến'} hở · ${route.id}`,
              selection?.routeId === route.id && selection.end === end,
              () => onSelect(id ? { kind: 'port', id, routeId: route.id, end } : { kind: 'route', id: route.id }))}>
            <title>{id || route.id}</title>
            <circle cx={p.xMm} cy={p.yMm} r="9" />
            <path d={`M${p.xMm - 3} ${p.yMm - 3}l6 6m0 -6l-6 6`} />
          </g>)}
        </g>;
      })}
      {layout.equipment.map(({ item, box, plottedPorts }) => {
        const first = plottedPorts[0];
        const anchor = first && point(Math.min(...plottedPorts.map((p) => p.xMm)), Math.min(...plottedPorts.map((p) => p.yMm)));
        if (plan && !anchor) return null;
        const selected = selection?.kind === 'equipment' && selection.id === item.id;
        const label = anchor && planLabel(anchor, item.id, sceneWidth, labelFontSize);
        return <g key={item.id} className="engineering-viewer-equipment"
          {...selectable('Thiết bị ' + item.id, selected, () => onSelect({ kind: 'equipment', id: item.id }))}>
          <title>{item.id}</title>
          {plan && anchor && label ? <text x={label.x} y={anchor.yMm - 19} textAnchor={label.anchor}>{label.text}</text> :
            <><rect {...box} rx="5" /><text x={box.x + box.width / 2} y={box.y + box.height / 2 + 4} textAnchor="middle">{item.id}</text></>}
        </g>;
      })}
      {Array.from(layout.portLocations, ([id, { p, side }]) => {
        const label = planLabel(p, id, sceneWidth, labelFontSize);
        return <g key={id} className="engineering-viewer-port"
        {...selectable('Cổng ' + id, selection?.kind === 'port' && selection.id === id, () => choosePort(id))}>
        <title>{id}</title>
        <circle cx={p.xMm} cy={p.yMm} r="10" className="engineering-viewer-port-hit" />
        <circle cx={p.xMm} cy={p.yMm} r="5" />
        {(!plan || selection?.kind === 'port' && selection.id === id) &&
          <text x={plan ? label.x : p.xMm + 12 * side} y={p.yMm + 4} textAnchor={plan ? label.anchor : side === 1 ? 'start' : 'end'}>{plan ? label.text : id}</text>}
      </g>;})}
      {plan && selectedWire?.points.map((p, index) => {
        const isMoving = moving?.routeId === selectedWire.id && moving.index === index;
        if (!finitePoint(p)) return null;
        const active = isMoving ? moving.next : p;
        const screen = layout.coordinates.project(active);
        return <circle className="engineering-viewer-anchor" key={index} data-moving={isMoving}
          tabIndex={0} role="button" aria-label={`Điểm neo P${index} · X ${active.xMm} mm · Y ${active.yMm} mm`}
          aria-pressed={activeIndex===index}
          aria-keyshortcuts="ArrowUp ArrowDown ArrowLeft ArrowRight"
          cx={screen.xMm} cy={screen.yMm} r="7"
          onPointerDown={(event) => startDrag(event, selectedWire.id, index, p)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              onSelect({kind:'route',id:selectedWire.id,routeId:selectedWire.id,waypointIndex:index});
            } else moveWithKey(event, selectedWire.id, index, p);
          }}>
          <title>{`P${index} · ${active.xMm}, ${active.yMm} mm`}</title>
        </circle>;
      })}
      {plan&&focusMarker&&<g className="engineering-viewer-selected-vertex" aria-hidden="true" pointerEvents="none">
        <circle cx={focusMarker.xMm} cy={focusMarker.yMm} r="12"/>
        <text x={focusMarker.xMm+(focusMarker.xMm>sceneWidth/2?-14:14)} y={Math.max(15,focusMarker.yMm-12)}
          textAnchor={focusMarker.xMm>sceneWidth/2?'end':'start'}>P{activeIndex}</text>
      </g>}
      {plan && sceneWidth >= 120 && sceneHeight >= 80 && <g className="engineering-viewer-scale" aria-hidden="true"
        transform={`translate(0 ${sceneHeight - planHeight})`}>
        <path d="M22 320v12h70v-7" />
        <text x="22" y="346">{screenNumber.format(70 / layout.coordinates.scale)} mm</text>
      </g>}
    </svg>
    </div>
    <p className="engineering-viewer-context">{frameCaption}</p>
  </section>;
}

function ThermalView({ design, analysis, selection, onSelect }: ViewerProps) {
  const cells = design.cells.map(({ id }) => id);
  const frames = design.frames.map(({ time, temperatures }) => ({
    time,
    cells: cells.flatMap((id) => Number.isFinite(temperatures[id]) ? [{ id, temperature: temperatures[id] }] : []),
  })).filter((frame) => frame.cells.length);
  const selectedCell = selection?.kind === 'cell' ? selection : null;
  const frame = selectedCell?.time ? frames.find(({ time }) => time === selectedCell.time) : frames[0];
  const tmax = analysis?.thermal.tmax;
  const delta = analysis?.thermal.delta;
  const hasCells = (time: string, ids: string[]) => frames.some((item) =>
    item.time === time && ids.every((id) => item.cells.some((cell) => cell.id === id)));
  const showMax = Boolean(tmax && hasCells(tmax.time, [tmax.cellId]));
  const showDelta = Boolean(delta && delta.hotCellId !== delta.coldCellId && hasCells(delta.time, [delta.hotCellId, delta.coldCellId]));
  const highlightMax = selectedCell?.metric === 'tmax' && showMax && tmax?.time === frame?.time;
  const highlightDelta = selectedCell?.metric === 'delta' && showDelta && delta?.time === frame?.time;

  return <section className="engineering-viewer engineering-viewer-thermal" aria-label="Viewer nhiệt">
    <header className="engineering-viewer-caption">
      <strong>Nhiệt theo cell</strong>
      {frame && <span>{frame.time}{design.timeZone ? ' · ' + design.timeZone : ''}</span>}
    </header>
    <div className="engineering-viewer-controls" aria-label="Kết quả nhiệt">
      <button type="button" disabled={!showMax} aria-pressed={Boolean(highlightMax)} onClick={() => {
        if (tmax && showMax) onSelect({ kind: 'cell', id: tmax.cellId, time: tmax.time, metric: 'tmax' });
      }}>Tmax{showMax && tmax ? ' · ' + screenNumber.format(tmax.value) + ' °C' : ''}</button>
      <button type="button" disabled={!showDelta} aria-pressed={Boolean(highlightDelta)} onClick={() => {
        if (delta && showDelta) onSelect({ kind: 'cell', id: delta.hotCellId, time: delta.time, metric: 'delta' });
      }}>ΔT{showDelta && delta ? ' · ' + screenNumber.format(delta.value) + ' K' : ''}</button>
    </div>
    {frames.length > 0 && <label className="engineering-viewer-timeline">
      Khung thời gian
      <select value={frame?.time ?? ''} onChange={(event) => {
        const next = frames.find(({ time }) => time === event.currentTarget.value);
        if (next) onSelect({ kind: 'cell', id: next.cells.find(({ id }) => id === selectedCell?.id)?.id ?? next.cells[0].id, time: next.time });
      }}>
        {!frame && <option value="">Khung được chọn không có dữ liệu</option>}
        {frames.map(({ time }) => <option key={time} value={time}>{time}</option>)}
      </select>
    </label>}
    {frame ? <div className="engineering-viewer-cells" aria-label={`Cell có dữ liệu tại ${frame.time}`}>
      {frame.cells.map(({ id, temperature }) => {
        const tag = highlightMax && id === tmax?.cellId || highlightDelta && id === delta?.hotCellId ? 'Nóng nhất'
          : highlightDelta && id === delta?.coldCellId ? 'Lạnh nhất' : '';
        return <button type="button" key={id} data-extreme={tag || undefined}
          aria-pressed={selectedCell?.id === id || Boolean(tag)}
          onClick={() => onSelect({ kind: 'cell', id, time: frame.time })}>
          <span>{id}</span><strong>{screenNumber.format(temperature)} °C</strong>
          {tag && <small>{tag}</small>}
        </button>;
      })}
    </div> : <p className="engineering-viewer-empty">Chưa có số nhiệt theo cell{selectedCell?.time ? ' tại ' + selectedCell.time : ''}.</p>}
    {frame && selectedCell && !frame.cells.some(({ id }) => id === selectedCell.id) &&
      <p className="engineering-viewer-context">Cell {selectedCell.id} thiếu dữ liệu tại {frame.time}.</p>}
    {highlightDelta && delta && <p className="engineering-viewer-context" aria-live="polite">
      {delta.hotCellId} ↔ {delta.coldCellId} · {delta.time} · {screenNumber.format(delta.value)} K
    </p>}
  </section>;
}

export function EngineeringViewer(props: ViewerProps) {
  return props.mode === 'thermal' ? <ThermalView {...props} /> : <NetworkView key={props.mode} {...props} />;
}
