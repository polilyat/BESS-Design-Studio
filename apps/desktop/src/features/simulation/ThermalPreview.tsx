import { useEffect, useState, useRef } from 'react';
import { AmbientLight, Box3, BoxGeometry, Color, CylinderGeometry, DirectionalLight, Mesh, MeshStandardMaterial, PerspectiveCamera, Scene, Vector3, WebGLRenderer } from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { SolverResult } from '../../desktop';

export function ThermalPreview({ cells, series, cylindricalCells, title = 'Truyền nhiệt giữa các cell' }: {
  cells: NonNullable<SolverResult['thermalCells']>;
  series: SolverResult['series'];
  cylindricalCells: boolean;
  title?: string;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const materials = useRef(new Map<string, MeshStandardMaterial>());
  const [index, setIndex] = useState(0);
  const [unavailable, setUnavailable] = useState(false);
  const end = (series[0]?.points.length ?? 1) - 1;
  const temperatures = new Map(series.map((line) => [line.id, line.points[index]?.[1]]));
  const values = series.flatMap((line) => line.points.map((point) => point[1]));
  const min = Math.min(...values), max = Math.max(...values);

  useEffect(() => {
    const host = viewport.current;
    if (!host) return;
    let renderer;
    try { renderer = new WebGLRenderer({ antialias: true }); }
    catch {
      setUnavailable(true);
      return;
    }
    const scene = new Scene();
    scene.background = new Color(0x20242f);
    const camera = new PerspectiveCamera(36, 1, 0.01, 20);
    const controls = new OrbitControls(camera, renderer.domElement);
    scene.add(new AmbientLight(0xffffff, 1.9));
    const key = new DirectionalLight(0xffffff, 2.0);
    key.position.set(0.1, 0.4, 0.3);
    scene.add(key);
    const meshes = cells.map((cell) => {
      const material = new MeshStandardMaterial({ color: 0x428dff, roughness: 0.65 });
      const [width, height, depth] = cell.size;
      const radius = Math.min(width, depth) * 0.5;
      const mesh = new Mesh(cylindricalCells ? new CylinderGeometry(radius, radius, height, 32) : new BoxGeometry(...cell.size), material);
      mesh.position.set(...cell.position);
      materials.current.set(cell.id, material);
      scene.add(mesh);
      return mesh;
    });
    const bounds = new Box3();
    meshes.forEach((mesh) => bounds.expandByObject(mesh));
    bounds.getCenter(controls.target);
    const span = bounds.getSize(new Vector3()).length();
    camera.near = span / 80;
    camera.far = span * 50;
    camera.position.copy(controls.target).addScaledVector(new Vector3(0.65, 0.36, 0.8), span * 1.7);
    controls.update();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    host.append(renderer.domElement);
    const observer = new ResizeObserver(() => {
      if (!host.clientWidth || !host.clientHeight) return;
      camera.aspect = host.clientWidth / host.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(host.clientWidth, host.clientHeight);
    });
    observer.observe(host);
    renderer.setAnimationLoop(() => renderer.render(scene, camera));
    return () => {
      renderer.setAnimationLoop(null);
      observer.disconnect();
      controls.dispose();
      meshes.forEach((mesh) => { mesh.geometry.dispose(); mesh.material.dispose(); });
      materials.current.clear();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [cells, cylindricalCells]);

  useEffect(() => {
    for (const line of series) {
      const value = line.points[index]?.[1] ?? min;
      const fraction = max > min ? Math.max(0, Math.min(1, (value - min) / (max - min))) : 0;
      materials.current.get(line.id)?.color.setHSL(0.62 * (1 - fraction), 0.83, 0.53);
    }
  }, [series, index, min, max]);

  return <section className="thermal-preview" aria-label="Nhiệt độ cell 3D">
    <h3>{title}</h3>
    <div ref={viewport} className="thermal-viewport" aria-label={`Bố trí 3D của ${cells.length} cell`} />
    {unavailable && <p>WebGL không khả dụng. Chuỗi nhiệt vẫn xem được bên dưới.</p>}
    <label>Thời điểm <strong>{series[0]?.points[index]?.[0] ?? 0} s</strong>
      <input type="range" min={0} max={end} value={index} onChange={(event) => setIndex(Number(event.target.value))} /></label>
    <ul>{cells.map(({ id, label }) => {
      const value = temperatures.get(id);
      return <li key={id}>{label} <strong>{value === undefined ? '—' : value.toFixed(2) + ' °C'}</strong></li>;
    })}</ul>
  </section>;
}
