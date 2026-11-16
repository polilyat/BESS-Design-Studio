import { Box } from 'lucide-react';
import { useEffect, useRef, useState, type RefObject } from 'react';
import { request, type CadMesh, type Part } from '../../desktop';
import { assemblyMaterial, conceptColor } from '../scene';
import type { ComponentDefinition } from './contracts';

export type ComponentMesh = { part: Part; mesh: CadMesh };

export function useVersionGeometry(projectId: string | undefined, item: ComponentDefinition, active: boolean) {
  const [loaded, setGeometry] = useState<{ key: string; mesh?: CadMesh | null; failed?: boolean }>();
  const key = projectId + ':' + item.version;
  const available = active && !!projectId && !!item.geometry;
  const current = loaded?.key === key ? loaded : undefined;
  useEffect(() => {
    if (!available || current || !projectId) return;
    let live = true;
    void request('studio_component_geometry', { projectId, version: item.version }).then(
      ({ mesh }) => { if (live) setGeometry({ key, mesh }); },
      () => { if (live) setGeometry({ key, failed: true }); },
    );
    return () => { live = false; };
  }, [available, key, current, projectId, item.version]);
  return { ...current, pending: available && !current };
}

export function catalogMesh(part: ComponentDefinition, mesh: CadMesh): ComponentMesh {
  return { mesh, part: { id: mesh.partId, label: part.name, kind: part.kind, size: part.sizeM, position: [0, 0, 0],
    cad: { material: part.material, source: part.provenance.url ?? '' } } };
}

export const isConceptComponent = (item: ComponentDefinition) =>
  item.provenance.kind === 'assumption' || item.provenance.kind === 'photo' || item.provenance.kind === 'oem';

const width = 336;
const height = 208;
const right = [.88, 0, -.47];
const up = [-.22, .89, -.41];
const facing = [.42, .46, .78];
const dot = (a: number[], x: number, y: number, z: number) => a[0] * x + a[1] * y + a[2] * z;

function paint(canvas: HTMLCanvasElement, parts: ComponentMesh[], concept: boolean) {
  const context = canvas.getContext('2d');
  if (!context) return;
  const triangles: { points: number[][]; distance: number; color: string }[] = [];
  let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
  const ratio = Math.max(1, Math.ceil(parts.reduce((sum, { mesh }) => sum + mesh.indices.length / 3, 0) / 16000));
  for (const { part, mesh } of parts) {
    const material = concept ? undefined : assemblyMaterial(part, 0x7d91a7);
    const color = material?.color.getHex() ?? conceptColor(part);
    material?.dispose();
    const rgb = [color >> 16, (color >> 8) & 255, color & 255];
    const vertices = [];
    for (let i = 0; i < mesh.positions.length; i += 3) {
      const [x, y, z] = [mesh.positions[i], mesh.positions[i + 1], mesh.positions[i + 2]];
      const px = dot(right, x, y, z);
      const py = dot(up, x, y, z);
      xMin = Math.min(xMin, px); xMax = Math.max(xMax, px);
      yMin = Math.min(yMin, py); yMax = Math.max(yMax, py);
      vertices.push([px, py, dot(facing, x, y, z), x, y, z]);
    }
    // Keep large assemblies legible at thumbnail size by thinning dense tessellations.
    for (let i = 0; i < mesh.indices.length; i += 3 * ratio) {
      const a = vertices[mesh.indices[i]], b = vertices[mesh.indices[i + 1]], c = vertices[mesh.indices[i + 2]];
      if (!(a && b && c)) continue;
      const [ux, uy, uz] = [b[3] - a[3], b[4] - a[4], b[5] - a[5]];
      const [vx, vy, vz] = [c[3] - a[3], c[4] - a[4], c[5] - a[5]];
      const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
      if (dot(facing, nx, ny, nz) <= 0) continue;
      const light = Math.max(0, (-.25 * nx + .81 * ny + .53 * nz) / Math.hypot(nx, ny, nz));
      const tint = rgb.map((channel) => Math.round(channel * (.65 + .35 * light) + 17 * light));
      triangles.push({ points: [a, b, c], distance: a[2] + b[2] + c[2], color: `rgb(${tint.join(',')})` });
    }
  }
  context.clearRect(0, 0, width, height);
  const scale = Math.min((width - 65) / (xMax - xMin), (height - 42) / (yMax - yMin));
  if (!Number.isFinite(scale)) return;
  const cx = (xMax + xMin) / 2, cy = (yMax + yMin) / 2;
  context.lineWidth = .65;
  context.lineJoin = 'round';
  for (const { points, color } of triangles.sort((a, b) => a.distance - b.distance)) {
    context.beginPath();
    for (const [x, y] of points) context.lineTo(width / 2 + (x - cx) * scale, height / 2 - (y - cy) * scale);
    context.closePath();
    context.fillStyle = context.strokeStyle = color;
    context.fill();
    context.stroke();
  }
}

function useNearViewport(ref: RefObject<HTMLSpanElement | null>) {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    if (visible || !ref.current) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setVisible(true); observer.disconnect(); }
    });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref, visible]);
  return visible;
}

export function ComponentThumbnail({ definition, meshes, projectId }: {
  definition: ComponentDefinition; meshes?: ComponentMesh[]; projectId?: string;
}) {
  const host = useRef<HTMLSpanElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const active = useNearViewport(host);
  const { mesh } = useVersionGeometry(projectId, definition, active && !meshes?.length);
  const hasGeometry = !!(meshes?.length || mesh);
  useEffect(() => {
    if (active && canvas.current) paint(canvas.current, meshes?.length ? meshes : mesh ? [catalogMesh(definition, mesh)] : [], isConceptComponent(definition));
  }, [active, definition, mesh, meshes]);
  return <span className="component-thumbnail" ref={host}>
    {active && hasGeometry ? <canvas ref={canvas} width={width} height={height} aria-hidden="true" />
      : <Box size={29} strokeWidth={1.2} aria-hidden="true" />}
  </span>;
}
