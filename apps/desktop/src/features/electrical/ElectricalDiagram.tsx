import { Background, BaseEdge, Controls, Handle, MarkerType, Position, ReactFlow, getSmoothStepPath, type Edge, type EdgeProps, type Node, type NodeProps, type ReactFlowInstance, type XYPosition } from '@xyflow/react';
import { BatteryCharging, Cable, Radio, Unplug } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { linkedConnection, selectedPartId, type Operation, type Part, type Port, type Selection, type Snapshot } from '../../desktop';
import type { ElectricalNetlist } from './contracts';
import './electrical.css';

type SymbolPort = Pick<Port, 'id' | 'partId' | 'label' | 'polarity'>;
type SymbolPart = Pick<Part, 'id' | 'label' | 'kind'>;
type SymbolNode = Node<{
  part: SymbolPart | null; ports: SymbolPort[]; selectedPort?: string; choose: (selection: Selection) => void; selected: boolean;
  junctions?: Map<string, string>;
}, 'symbol'>;

function Symbol({ data }: NodeProps<SymbolNode>) {
  const { part, ports, selectedPort, choose, selected, junctions } = data;
  const isPcs = part?.kind.toLowerCase().includes('pcs');
  const Icon = !part ? Unplug : isPcs ? Radio : BatteryCharging;
  return <div className={'electrical-symbol' + (selected ? ' selected' : '')}>
    <div className="symbol-title">{part?.kind === 'cell' ? <svg viewBox="0 0 26 20" width="26" height="20" aria-hidden="true"><path d="M1 10h8m8 0h8M9 2v16m8-13v10" stroke="currentColor" strokeWidth="1.6" fill="none" /></svg> : <Icon size={18} />}<span>{part?.label ?? 'Terminal hở'}</span></div>
    {junctions && <span className="mono subtle symbol-id">{part?.id}</span>}
    {ports.map((port, index) => <div className="symbol-port" key={port.id}>
      <button type="button" className={'nodrag nopan port-control' + (selectedPort === port.id ? ' selected' : '')}
        aria-label={port.label + ' ' + (junctions ? part?.id : part?.label)}
        title={junctions?.get(port.id)} onClick={(event) => { event.stopPropagation(); choose({ kind: 'port', id: port.id }); }}>
        <span className={'port-dot ' + (port.polarity === 'positive' ? 'positive' : '')} />
        {port.label}
      </button>
      <Handle id={port.id + ':from'} className={junctions?.has(port.id) ? 'net-junction' : undefined}
        type="source" position={Position.Right} style={{ top: (junctions ? 73 : 57) + index * 23 }} />
      <Handle id={port.id + ':to'} className={junctions?.has(port.id) ? 'net-junction' : undefined}
        type="target" position={Position.Left} style={{ top: (junctions ? 73 : 57) + index * 23 }} />
    </div>)}
    {!part && <><Handle type="source" position={Position.Right} /><Handle type="target" position={Position.Left} /></>}
  </div>;
}

function ConnectionEdge(props: EdgeProps) {
  const [path, labelX, labelY] = getSmoothStepPath({ ...props, borderRadius: 0, offset: 15 });
  return <>
    <BaseEdge id={props.id} data-testid={'schematic-edge-' + props.id} path={path} markerEnd={props.markerEnd} style={props.style} interactionWidth={24} />
    <text x={labelX} y={labelY - 12} textAnchor="middle" className="wire-label">{props.label}</text>
  </>;
}

const nodeTypes = { symbol: Symbol };
const edgeTypes = { wire: ConnectionEdge };
const fitOptions = { padding: 0.13, maxZoom: 1.35 };
const domainGroups = [['DC', ['dc', 'battery-series']], ['AC', ['ac']], ['Tín hiệu', ['signal']], ['PE', ['pe', 'protective-earth']]] as const;

export function ElectricalDiagram({ study, selection, choose, provisional, netlist, layout, sheet, domainTabs }: {
  study: Snapshot; selection: Selection | null; choose: (selection: Selection | null) => void; provisional: Operation | null;
  netlist?: ElectricalNetlist;
  layout?: 'split' | 'model' | 'diagram';
  sheet?: 'pack';
  domainTabs?: boolean;
}) {
  const selected = linkedConnection(study, selection);
  const partId = selectedPartId(study, selection);
  const topology = provisional?.kind === 'set_endpoint' ? undefined : netlist;
  const selectedNet = topology?.wires.find(({ id }) => id === selected?.id)?.netId
    ?? (selection?.kind === 'port' ? topology?.terminals.find(({ id }) => id === selection.id)?.netId : undefined)
    ?? study.parts.find(({ id }) => id === partId)?.cad?.netId;
  const [sheetPositions, setSheetPositions] = useState<Record<string, XYPosition>>({});
  const [chosenDomain, chooseDomain] = useState<string>();
  const domains = domainTabs ? domainGroups.filter(([, members]) =>
    study.connections.some(({ domain }) => members.some((member) => member === domain))) : [];
  const domain = chosenDomain ?? domains[0]?.[0] ?? '';
  const activeDomains: readonly string[] | undefined = domains.find(([key]) => key === domain)?.[1];
  const visibleKey = activeDomains?.join(',') ?? '';
  const stage = useRef<HTMLDivElement>(null);
  const [flow, setFlow] = useState<ReactFlowInstance<SymbolNode, Edge>>();
  useEffect(() => {
    const element = stage.current;
    if (!flow || !element || !layout) return;
    const resize = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0 && entry.contentRect.height > 0) void flow.fitView(fitOptions);
    });
    resize.observe(element);
    return () => resize.disconnect();
  }, [flow, layout, visibleKey]);
  const { nodes, edges } = useMemo(() => {
    const terminalRows = topology?.terminals.map((terminal) => ({ ...terminal, partId: terminal.componentId })) ?? study.ports;
    const ports = new Map(terminalRows.map((port) => [port.id, port]));
    const connections = (topology?.wires ?? study.connections).filter(({ domain }) => !activeDomains || activeDomains.includes(domain));
    const shownPorts = activeDomains ? new Set(connections.flatMap(({ fromPortId, toPortId }) => [fromPortId, toPortId])) : undefined;
    const visibleTerminals = shownPorts ? terminalRows.filter(({ id }) => shownPorts.has(id)) : terminalRows;
    const nodes: SymbolNode[] = [];
    const edges: Edge[] = [];
    const terminalPartIds = new Set(visibleTerminals.map(({ partId }) => partId));
    const symbolParts = (topology?.components ?? study.parts).filter((part) => terminalPartIds.has(part.id));
    const netsById = new Map(topology?.nets.map((net) => [net.id, net]));
    const incidents = new Map<string, number>();
    for (const wire of topology?.wires ?? []) {
      if (!netsById.get(wire.netId)?.complete) continue;
      for (const id of [wire.fromPortId, wire.toPortId]) {
        if (id) incidents.set(id, (incidents.get(id) ?? 0) + 1);
      }
    }
    const junctions = topology && new Map(topology.terminals.filter(({ id }) => (incidents.get(id) ?? 0) > 1)
      .map(({ id, netId }) => [id, 'Điểm nối · ' + (netId ?? '')]));
    const cellColumns = [...new Set(symbolParts.filter(({ kind }) => kind === 'cell').map(({ position }) => position[0]))].sort((a, b) => a - b);
    const cellRows = [...new Set(symbolParts.filter(({ kind }) => kind === 'cell').map(({ position }) => position[2]))].sort((a, b) => a - b);
    const stacks = [...new Set(symbolParts.filter(({ kind }) => kind === 'cell').map(({ position }) => position[1]))].sort((a, b) => a - b);
    let auxiliary = 0;
    const terminalCount = new Map<string, number>();
    for (const { partId: id } of visibleTerminals) terminalCount.set(id, (terminalCount.get(id) ?? 0) + 1);
    const columns = domainTabs ? 3 : 2;
    let rowY = 0;
    for (const [index, part] of symbolParts.entries()) {
      if (domainTabs && index > 0 && index % columns === 0) {
        rowY += Math.max(150, ...symbolParts.slice(index - columns, index)
          .map(({ id }) => 112 + 23 * (terminalCount.get(id) ?? 0)));
      }
      const stackOffset = stacks.indexOf(part.position[1]) * (cellRows.length * 166 + 110);
      const position = topology && cellColumns.length ? (part.kind === 'cell'
        ? { x: cellColumns.indexOf(part.position[0]) * 245, y: cellRows.indexOf(part.position[2]) * 166 + stackOffset }
        : { x: -325, y: auxiliary++ * 190 + (sheet === 'pack' ? 0 : (cellRows.length - 1) * 83) })
        : { x: (index % columns) * 350, y: domainTabs ? rowY : Math.floor(index / 2) * 180 };
      nodes.push({
        id: part.id, type: 'symbol', position: sheetPositions[part.id] ?? position,
        ariaLabel: topology ? part.id + ' · ' + part.label : part.label, selected: partId === part.id,
        data: { part, ports: visibleTerminals.filter((port) => port.partId === part.id), selected: partId === part.id,
          selectedPort: selection?.kind === 'port' ? selection.id : undefined, choose, junctions },
      });
    }
    for (const [index, original] of connections.entries()) {
      const isProvisional = provisional?.kind === 'set_endpoint' && provisional.connectionId === original.id;
      const connection = isProvisional ? { ...original, [provisional.end === 'from' ? 'fromPortId' : 'toPortId']: provisional.portId } : original;
      const from = connection.fromPortId ? ports.get(connection.fromPortId) : undefined;
      const to = connection.toPortId ? ports.get(connection.toPortId) : undefined;
      const net = 'netId' in original && typeof original.netId === 'string' ? netsById.get(original.netId) : undefined;
      if (!from) nodes.push({ id: connection.id + ':open-from', type: 'symbol', position: { x: -240, y: index * 100 }, selectable: false, draggable: false, data: { part: null, ports: [], selected: false, choose } });
      if (!to) nodes.push({ id: connection.id + ':open-to', type: 'symbol', position: { x: 650, y: index * 100 }, selectable: false, draggable: false, data: { part: null, ports: [], selected: false, choose } });
      const highlighted = selected?.id === connection.id || (selectedNet != null && (selectedNet === net?.id || selectedNet === connection.id));
      const color = highlighted ? 'var(--accent)' : !from || !to || net?.complete === false ? 'var(--warning)'
        : domainTabs && connection.domain === 'pe' ? '#9cb94f' : domainTabs && connection.domain === 'signal' ? '#32bfc6'
        : domainTabs && connection.domain === 'battery-series' ? '#e78657' : 'var(--ink-muted)';
      edges.push({
        id: connection.id, type: 'wire', label: net && net.connectionIds[0] !== connection.id ? undefined : net?.label ?? connection.label,
        ariaLabel: net ? net.label + ' · ' + connection.id : connection.label, selected: selected?.id === connection.id,
        source: from?.partId ?? connection.id + ':open-from', sourceHandle: from ? from.id + ':from' : undefined,
        target: to?.partId ?? connection.id + ':open-to', targetHandle: to ? to.id + ':to' : undefined,
        style: { stroke: isProvisional ? 'var(--preview)' : color, strokeWidth: highlighted ? 3 : 2, strokeDasharray: isProvisional ? '5 4' : undefined },
        markerEnd: connection.domain === 'signal' ? { type: MarkerType.ArrowClosed, color } : undefined,
      });
    }
    return { nodes, edges };
  }, [study, topology, selected?.id, selectedNet, partId, selection, choose, provisional, sheetPositions, sheet, activeDomains, domainTabs]);

  useEffect(() => {
    if (sheet !== 'pack' || !flow || !partId) return;
    const node = flow.getNode(partId);
    if (!node || !node.measured?.width || !node.measured?.height) return;
    void flow.setCenter(node.position.x + node.measured.width / 2, node.position.y + node.measured.height / 2,
      { zoom: Math.max(0.7, flow.getZoom()), duration: 160 });
  }, [flow, partId, sheet]);

  return <section className="graphic-panel">
    <div className="panel-caption"><span><Cable size={14} /> Sơ đồ một sợi</span><span className="mono subtle">
      {topology ? topology.nets.length + ' NET · ' + topology.wires.length + ' NHÁNH' : study.connections.length + ' KẾT NỐI'}</span></div>
    {!!domains.length && <div className="electrical-domain-tabs" role="group" aria-label="Miền sơ đồ">
      {[...domains.map(([key]) => key), ''].map((key) => <button key={key} type="button" className="button quiet"
        aria-pressed={domain === key} onClick={() => { setSheetPositions({}); chooseDomain(key); choose(null); }}>
        {key || 'Tất cả'}</button>)}
    </div>}
    <div className="graphic-stage" ref={stage}>
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} fitView fitViewOptions={fitOptions} onInit={setFlow}
        minZoom={layout ? 0.05 : undefined}
        nodesConnectable={false} edgesReconnectable={false} deleteKeyCode={null}
        onNodeClick={(_, node) => { if (node.data.part) choose({ kind: 'part', id: node.id }); }}
        onEdgeClick={(_, edge) => choose({ kind: 'connection', id: edge.id })} onPaneClick={() => choose(null)}
        onNodesChange={(changes) => {
          for (const change of changes) {
            if (change.type === 'position' && change.position) {
              const { id, position } = change;
              setSheetPositions((previous) => ({ ...previous, [id]: position }));
            }
            if (change.type === 'select' && change.selected && study.parts.some(({ id }) => id === change.id)) choose({ kind: 'part', id: change.id });
          }
        }}
        onEdgesChange={(changes) => { const item = changes.find((change) => change.type === 'select' && change.selected); if (item && 'id' in item) choose({ kind: 'connection', id: item.id }); }}>
        <Background gap={21} size={1} color="var(--grid-dot)" />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </div>
  </section>;
}
