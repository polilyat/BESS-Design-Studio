import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { Background, Controls, Handle, Position, ReactFlow, type Edge, type Node, type NodeProps, type ReactFlowInstance } from '@xyflow/react';
import { Focus, Network, RotateCw, Search } from 'lucide-react';
import { errorMessage, request } from '../../desktop';
import type { DraftKnowledgeScope, KnowledgeKind, KnowledgeNode, KnowledgeSnapshot } from './contracts';
import { kinds, layout, localNodes, matches } from './graphView';
import { KnowledgeDetails } from './KnowledgeDetails';
import './knowledge.css';

type DotData = { label: string; color: string; radius: number; selected: boolean; select: () => void };
type Dot = Node<DotData, 'knowledge'>;

function KnowledgeDot({ data }: NodeProps<Dot>) {
  return <div className={'knowledge-dot' + (data.selected ? ' marked' : '')}
    style={{ '--node-color': data.color, '--node-size': data.radius * 2 + 'px' } as CSSProperties}>
    <Handle type="target" position={Position.Top} />
    <Handle type="source" position={Position.Top} />
    <button type="button" className="nopan nodrag" aria-label={data.label} aria-pressed={data.selected} title={data.label}
      onClick={(event) => { event.stopPropagation(); data.select(); }} />
    <span aria-hidden="true">{data.label}</span>
  </div>;
}

const nodeTypes = { knowledge: KnowledgeDot };
const origin: [number, number] = [0.5, 0.5];
const fitOptions = { padding: '14%' as const, maxZoom: 1.45 };

export function KnowledgePanel({ revisionId, contextVersion, focus, openTarget, draft }: {
  revisionId: string; contextVersion?: string; focus?: { id: string; sequence: number };
  openTarget: (target: NonNullable<KnowledgeNode['target']>) => void;
  draft?: DraftKnowledgeScope;
}) {
  const [graph, setGraph] = useState<KnowledgeSnapshot>();
  const activeGraph = draft ? graph?.revisionId === revisionId && graph.workflowId === draft.workflowId
    && graph.draftHash === draft.draftHash ? graph : undefined : graph?.workflowId ? undefined : graph;
  const [failure, setFailure] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(true);
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState<KnowledgeKind | ''>('');
  const [selected, setSelected] = useState('');
  const [depth, setDepth] = useState(0);
  const canvas = useRef<HTMLDivElement>(null);
  const [flow, setFlow] = useState<ReactFlowInstance<Dot, Edge>>();

  useEffect(() => {
    let live = true;
    setBusy(true);
    setFailure('');
    const load = draft ? request('studio_concept_knowledge', draft) : request('get_knowledge', {});
    void load.then((data) => {
      if (!live) return;
      if (draft && (data.revisionId !== draft.expectedRevisionId || data.workflowId !== draft.workflowId || data.draftHash !== draft.draftHash)) {
        setFailure('Đồ thị trả về thuộc bản nháp khác. Hãy tải lại.');
        return;
      }
      setGraph(data);
    },
      (error) => { if (live) setFailure(errorMessage(error)); }).finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [revisionId, contextVersion, refresh, draft?.projectId, draft?.workflowId, draft?.draftHash]);

  const current = activeGraph?.nodes.find(({ id }) => id === selected);
  const positions = useMemo(() => activeGraph ? layout(activeGraph) : new Map<string, { x: number; y: number }>(), [activeGraph]);
  const degrees = useMemo(() => {
    const result = new Map<string, number>();
    activeGraph?.edges.forEach(({ source, target }) => {
      result.set(source, (result.get(source) ?? 0) + 1);
      result.set(target, (result.get(target) ?? 0) + 1);
    });
    return result;
  }, [activeGraph]);
  useEffect(() => {
    if (!focus || !activeGraph?.nodes.some(({ id }) => id === focus.id)) return;
    setQuery('');
    setKind('');
    setSelected(focus.id);
    setDepth(1);
  }, [focus, activeGraph]);
  const nearbyId = depth ? current?.id : undefined;
  const filteredSelection = current && (kind && current.kind !== kind || query && !matches(current, query)) ? current.id : undefined;
  const visibleNodes = useMemo(() => {
    if (!activeGraph) return [];
    const nearby = nearbyId ? localNodes(activeGraph, nearbyId, depth) : undefined;
    return activeGraph.nodes.filter((node) => (!nearby || nearby.has(node.id))
      && ((!kind || node.kind === kind) && (!query || matches(node, query)) || filteredSelection === node.id));
  }, [activeGraph, nearbyId, depth, kind, query, filteredSelection]);

  const data = useMemo(() => {
    if (!activeGraph) return { nodes: [], edges: [] };
    const visible = new Set(visibleNodes.map(({ id }) => id));
    const neighbors = current ? localNodes(activeGraph, current.id, 1) : undefined;
    const nodes = visibleNodes.map((node): Dot => ({
      id: node.id, type: 'knowledge', position: positions.get(node.id)!, focusable: false,
      className: neighbors && !neighbors.has(node.id) ? 'knowledge-muted' : undefined,
      data: { label: node.label, color: kinds[node.kind][1], radius: Math.min(14, 5 + Math.sqrt(degrees.get(node.id) ?? 0)),
        selected: node.id === current?.id, select: () => setSelected(node.id) },
    }));
    const edges = activeGraph.edges.filter(({ source, target }) => visible.has(source) && visible.has(target)).map((edge): Edge => ({
      id: edge.id, source: edge.source, target: edge.target, type: 'straight',
      className: edge.source === current?.id || edge.target === current?.id ? 'knowledge-link active' : 'knowledge-link',
      ariaLabel: edge.label,
    }));
    return { nodes, edges };
  }, [activeGraph, visibleNodes, positions, current, degrees]);

  useEffect(() => {
    if (!canvas.current || !flow || !visibleNodes.length) return;
    const observer = new ResizeObserver(([{ contentRect }]) => {
      if (contentRect.width > 0 && contentRect.height > 0) void flow.fitView(fitOptions);
    });
    observer.observe(canvas.current);
    return () => observer.disconnect();
  }, [flow, visibleNodes]);

  function choose(id: string) {
    if (kind || query) { setKind(''); setQuery(''); }
    setSelected(id);
  }

  return <section className="knowledge-panel" aria-label="Đồ thị tri thức">
    <header>
      <strong><Network size={16} /> Tri thức dự án</strong>
      <span>{data.nodes.length} nút · {data.edges.length} liên kết</span>
      <button className="icon-button" type="button" aria-label="Làm mới đồ thị" title="Làm mới đồ thị"
        disabled={busy} onClick={() => setRefresh((value) => value + 1)}><RotateCw size={15} /></button>
    </header>
    <div className="knowledge-toolbar">
      <label><Search size={14} /><input aria-label="Tìm trong đồ thị" placeholder="Tên, số hiệu, mã linh kiện…" type="search"
        value={query} onChange={(event) => setQuery(event.target.value)} /></label>
      <select aria-label="Loại nút" value={kind} onChange={(event) => setKind(event.target.value as KnowledgeKind | '')}>
        <option value="">Tất cả loại nút</option>
        {Object.entries(kinds).map(([key, [name]]) => <option key={key} value={key}>{name}</option>)}
      </select>
      <select aria-label="Phạm vi đồ thị" value={depth} onChange={(event) => setDepth(Number(event.target.value))}
        disabled={!current}>
        <option value={0}>Toàn dự án</option><option value={1}>Liên kết trực tiếp</option>
        <option value={2}>Hai bước</option><option value={3}>Ba bước</option>
      </select>
    </div>
    {failure && <p className="knowledge-status" role="alert">{failure}</p>}
    {!activeGraph && !failure && <p className="knowledge-status" role="status">Đang nạp tri thức dự án…</p>}
    {activeGraph && <div className="knowledge-body">
      <div className="knowledge-canvas" ref={canvas}>
        <ReactFlow<Dot, Edge> nodes={data.nodes} edges={data.edges} nodeTypes={nodeTypes} nodeOrigin={origin}
          onInit={setFlow} minZoom={0.12} maxZoom={2.8} nodesDraggable={false} nodesConnectable={false}
          elementsSelectable={false} edgesFocusable={false} deleteKeyCode={null} zoomOnDoubleClick={false}
          proOptions={{ hideAttribution: true }}>
          <Background gap={22} size={1} color="var(--kg-grid)" />
          <Controls showInteractive={false} fitViewOptions={fitOptions} />
        </ReactFlow>
        {data.nodes.length === 0 && <p className="knowledge-empty">Không có nút khớp với bộ lọc.</p>}
      </div>
      {current ? <KnowledgeDetails key={current.id} graph={activeGraph} node={current} select={choose} draft={!!draft}
        openTarget={(target) => openTarget(draft ? { ...target, workflowId: draft.workflowId } : target)} />
        : <div className="knowledge-details knowledge-details-empty"><Focus size={17} />Chọn nút để xem nguồn và liên kết.</div>}
    </div>}
  </section>;
}
