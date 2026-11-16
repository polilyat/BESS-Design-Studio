import { useEffect, useRef, useState } from 'react';
import { AmbientLight, Box3, DirectionalLight, Mesh, PerspectiveCamera, Raycaster, Scene, Texture, Vector2, Vector3, WebGLRenderer } from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader, type GLTF } from 'three/addons/loaders/GLTFLoader.js';
import type { Selection } from '../../desktop';

type Identity = { projectId: string; revisionId: string; workflowId: string; draftHash: string; partIds: ReadonlySet<string> };
type Artifact = { model: GLTF; parts: number };

function release(model: GLTF) {
  model.scene.traverse((child) => {
    if (!(child instanceof Mesh)) return;
    child.geometry.dispose();
    for (const material of [child.material].flat()) {
      for (const value of Object.values(material)) if (value instanceof Texture) value.dispose();
      material.dispose();
    }
  });
}

async function load(files: File[], identity: Identity): Promise<Artifact> {
  const glb = files.find(({ name }) => name === 'powerstack.glb');
  const receipt = files.find(({ name }) => name === 'render.json');
  if (!glb || !receipt || glb.size > 80_000_000 || receipt.size > 500_000) throw Error('Chọn cùng lúc powerstack.glb và render.json từ một lượt render.');
  const data = JSON.parse(await receipt.text());
  const bytes = await glb.arrayBuffer();
  const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
    (byte) => byte.toString(16).padStart(2, '0')).join('');
  if (data.projectId !== identity.projectId || data.revisionId !== identity.revisionId || data.workflowId !== identity.workflowId
      || data.draftHash !== identity.draftHash || data.artifacts?.[glb.name] !== hash) throw Error('Tệp render không khớp bản nháp đang mở.');
  if (!Array.isArray(data.partIds) || !data.partIds.length || data.partIds.some((id: string) => !identity.partIds.has(id))) {
    throw Error('Tệp render chứa mã linh kiện không thuộc bản nháp.');
  }
  const header = new DataView(bytes);
  if (bytes.byteLength < 20 || header.getUint32(0, true) !== 0x46546c67 || header.getUint32(4, true) !== 2
      || header.getUint32(8, true) !== bytes.byteLength || header.getUint32(16, true) !== 0x4e4f534a) throw Error('GLB không hợp lệ.');
  const jsonLength = header.getUint32(12, true);
  if (jsonLength > bytes.byteLength - 20) throw Error('GLB thiếu dữ liệu.');
  const index = JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 20, jsonLength)));
  if ([...(index.buffers ?? []), ...(index.images ?? [])].some((item) => Object.hasOwn(item, 'uri'))) {
    throw Error('GLB phải chứa sẵn tất cả hình học và texture.');
  }
  const nodeIds: string[] = (index.nodes ?? []).flatMap((node: { extras?: { partId?: string } }) =>
    node.extras?.partId ? [node.extras.partId] : []);
  const actualIds = new Set(nodeIds);
  if (actualIds.size !== nodeIds.length || actualIds.size !== data.partIds.length ||
      data.partIds.some((id: string) => !actualIds.has(id))) throw Error('Mã linh kiện trong GLB không khớp biên nhận.');
  return { model: await new GLTFLoader().parseAsync(bytes, ''), parts: actualIds.size };
}

export function PowerStackRender({ identity, choose, close }: {
  identity: Identity; choose: (selection: Selection) => void; close: () => void;
}) {
  const [artifact, setArtifact] = useState<Artifact>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [inside, setInside] = useState(false);
  const viewport = useRef<HTMLDivElement>(null);
  const redraw = useRef<() => void>(null);
  const latestChoose = useRef(choose);
  const alive = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  useEffect(() => { latestChoose.current = choose; }, [choose]);

  useEffect(() => {
    if (!artifact || !viewport.current) return;
    const host = viewport.current;
    const model = artifact.model;
    let renderer: WebGLRenderer;
    try { renderer = new WebGLRenderer({ antialias: true, alpha: true }); }
    catch { setError('WebGL không khả dụng để mở bản render.'); release(model); return; }
    const scene = new Scene();
    scene.add(model.scene, new AmbientLight(0xcad9ed, 2.4));
    const key = new DirectionalLight(0xe4edff, 3.0);
    key.position.set(1, 4, 3);
    scene.add(key);
    const bounds = new Box3().setFromObject(model.scene);
    const center = bounds.getCenter(new Vector3());
    const width = Math.max(0.03, bounds.getSize(new Vector3()).length());
    const camera = new PerspectiveCamera(36, 1, width / 90, width * 9);
    camera.position.copy(center).addScaledVector(new Vector3(.75, .48, 1), width * 1.28);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(center);
    controls.update();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.domElement.setAttribute('aria-hidden', 'true');
    host.append(renderer.domElement);
    const draw = () => renderer.render(scene, camera);
    redraw.current = draw;
    const resize = new ResizeObserver(() => {
      if (!host.clientWidth || !host.clientHeight) return;
      camera.aspect = host.clientWidth / host.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(host.clientWidth, host.clientHeight);
      draw();
    });
    resize.observe(host);
    controls.addEventListener('change', draw);
    const ray = new Raycaster();
    let down: Vector2 | undefined;
    const pressed = (event: PointerEvent) => { down = new Vector2(event.clientX, event.clientY); };
    const released = (event: PointerEvent) => {
      if (event.button !== 0 || !down || down.distanceTo(new Vector2(event.clientX, event.clientY)) > 5) return;
      const rect = renderer.domElement.getBoundingClientRect();
      ray.setFromCamera(new Vector2((event.clientX - rect.left) / rect.width * 2 - 1,
        -(event.clientY - rect.top) / rect.height * 2 + 1), camera);
      for (const hit of ray.intersectObject(model.scene, true)) {
        let visible = true;
        let target = hit.object;
        for (let node = hit.object; node; node = node.parent!) {
          if (!node.visible) visible = false;
          if (node.userData.partId && !target.userData.partId) target = node;
        }
        if (visible && typeof target.userData.partId === 'string' && identity.partIds.has(target.userData.partId)) {
          latestChoose.current({ kind: 'part', id: target.userData.partId });
          break;
        }
      }
    };
    renderer.domElement.addEventListener('pointerdown', pressed);
    renderer.domElement.addEventListener('pointerup', released);
    return () => {
      redraw.current = null;
      resize.disconnect();
      controls.dispose();
      renderer.domElement.remove();
      renderer.dispose();
      release(model);
    };
  }, [artifact, identity.partIds]);

  useEffect(() => {
    artifact?.model.scene.traverse((object) => {
      if (object.userData.partId?.match(/^(front-door|wall-right|pack-\d+-lid)$/)) object.visible = !inside;
    });
    redraw.current?.();
  }, [artifact, inside]);

  return <section className="graphic-panel rendered-pack" aria-label="Bản render Blender">
    <div className="module-view-toolbar assembly-toolbar">
      <button type="button" className="button quiet" onClick={close}>Về mô hình CAD</button>
      <label>Chọn tệp GLB và biên nhận
        <input aria-label="Tệp render Blender" type="file" accept=".glb,.json" multiple disabled={busy} onChange={async (event) => {
          const files = Array.from(event.currentTarget.files ?? []);
          event.currentTarget.value = '';
          setError('');
          setBusy(true);
          try {
            const next = await load(files, identity);
            if (alive.current) setArtifact(next);
            else release(next.model);
          } catch (error) { if (alive.current) setError(error instanceof Error ? error.message : 'Không mở được bản render.'); }
          finally { if (alive.current) setBusy(false); }
        }} />
      </label>
      {artifact && <><button type="button" className="button quiet" aria-pressed={inside}
        onClick={() => setInside(!inside)}>Xem bên trong</button><span>{artifact.parts} chi tiết · PBR</span></>}
    </div>
    {error && <p className="module-error" role="alert">{error}</p>}
    {busy && <p role="status">Đang kiểm và đọc bản render…</p>}
    <div className="scene-stage" ref={viewport} />
  </section>;
}
