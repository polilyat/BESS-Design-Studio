import { Box, Boxes, ChevronDown, Download, Layers3, ScanLine, Thermometer } from 'lucide-react';
import { useMemo, useState } from 'react';
import { linkedConnection, number, selectedPartId, type CadResult, type Part, type Selection, type Snapshot } from '../../desktop';
import type { ElectricalNetlist } from '../electrical';

export function assemblySelectionId(study: Snapshot, selection: Selection | null) {
  const connection = linkedConnection(study, selection);
  return selectedPartId(study, selection) ?? study.ports.find(({ id }) => id === connection?.fromPortId)?.partId;
}

export function assemblyPackId(byId: ReadonlyMap<string, Part>, partId?: string) {
  let part = partId ? byId.get(partId) : undefined;
  for (let depth = 0; part && depth < 4; depth += 1) {
    if (/^pack-\d+$/.test(part.id)) return part.id;
    part = part.parentId ? byId.get(part.parentId) : undefined;
  }
  return '';
}

export function assemblyScope(study: Snapshot, netlist: ElectricalNetlist | undefined, packId: string, diagram = false) {
  const byId = new Map(study.parts.map((part) => [part.id, part]));
  const parts = packId ? study.parts.filter(({ id }) => assemblyPackId(byId, id) === packId)
    : diagram ? study.parts.filter((part) => !part.parentId || part.parentId === 'powerstack-system') : study.parts;
  const partIds = new Set(parts.map(({ id }) => id));
  const ports = study.ports.filter(({ partId }) => partIds.has(partId));
  const portIds = new Set(ports.map(({ id }) => id));
  const connections = study.connections.filter(({ fromPortId, toPortId }) =>
    (!fromPortId || portIds.has(fromPortId)) && (!toPortId || portIds.has(toPortId)));
  const connectionIds = new Set(connections.map(({ id }) => id));
  const scoped = { ...study, parts, ports, connections, routes: study.routes.filter(({ connectionId }) => connectionIds.has(connectionId)) };
  if (!netlist) return { study: scoped };
  const wires = netlist.wires.filter(({ id }) => connectionIds.has(id));
  const nets = netlist.nets.filter((net) => net.connectionIds.some((id) => connectionIds.has(id)))
    .map((net) => ({ ...net, connectionIds: net.connectionIds.filter((id) => connectionIds.has(id)) }));
  return { study: scoped, netlist: { ...netlist, components: netlist.components.filter(({ id }) => partIds.has(id)),
    terminals: netlist.terminals.filter(({ id }) => portIds.has(id)), wires, nets } };
}

type PartGroup = { title: string; parts: Part[] };

export function AssemblyTree({ parts, activeId, choose }: { parts: Part[]; activeId?: string; choose: (selection: Selection) => void }) {
  const [search, setSearch] = useState('');
  const [expanded, setExpanded] = useState<Partial<Record<string, boolean>>>({});
  const matching = useMemo(() => {
    const query = search.trim().toLocaleLowerCase('vi-VN');
    return parts.filter((part) => !query || `${part.id} ${part.label}`.toLocaleLowerCase('vi-VN').includes(query));
  }, [search, parts]);
  const groups: PartGroup[] = [
    { title: 'Pack', parts: matching.filter(({ id }) => /^pack-\d+$/.test(id)) },
    { title: 'Cell', parts: matching.filter(({ kind }) => kind === 'cell') },
    { title: 'Thiết bị và cơ khí', parts: matching.filter(({ id, kind, parentId }) =>
      kind !== 'cell' && !/^pack-\d+$/.test(id) && (search.trim() || !parentId || !/-cell-\d+$/.test(parentId))) },
  ];
  const children = new Map<string, Part[]>();
  for (const part of parts) {
    if (!part.parentId || !/-cell-\d+$/.test(part.parentId)) continue;
    const siblings = children.get(part.parentId);
    if (siblings) siblings.push(part);
    else children.set(part.parentId, [part]);
  }
  const label = (part: Part) => /^pack-\d+$/.test(part.id) ? 'Pack ' + part.id.slice(5) + ' · 64S1P'
    : part.kind === 'cell' ? 'Cell ' + part.id.split('-').at(-1) : part.label;
  const show = (part: Part) => <button type="button" aria-pressed={activeId === part.id}
    title={part.id + ' · ' + part.label} onClick={() => choose({ kind: 'part', id: part.id })}><Box size={13} aria-hidden="true" />{label(part)}</button>;
  return <aside className="assembly-tree" aria-label="Cây lắp ráp">
    <header><Boxes size={15} /><strong>Cây lắp ráp</strong></header>
    <input type="search" aria-label="Tìm chi tiết" placeholder="Mã hoặc tên chi tiết" value={search}
      onChange={(event) => setSearch(event.currentTarget.value)} />
    {groups.filter(({ parts }) => parts.length).map((group) => <details key={group.title} open>
      <summary><ChevronDown size={12} aria-hidden="true" />{group.title} <small>{group.parts.length}</small></summary>
      <ul>{group.parts.map((part) => {
        const branch = children.get(part.id);
        const open = expanded[part.id] ?? branch?.some(({ id }) => id === activeId);
        return <li key={part.id}>
          {branch ? <>
            <div className="assembly-tree-branch">{show(part)}
              <button type="button" className="assembly-tree-expand" aria-expanded={!!open} aria-label={`Chi tiết ${label(part)}`}
                onClick={() => setExpanded((previous) => ({ ...previous, [part.id]: !open }))}><ChevronDown size={13} /></button></div>
            {open && <ul className="assembly-tree-children">{branch.map((item) => <li key={item.id}>{show(item)}</li>)}</ul>}
          </> : show(part)}
        </li>;
      })}</ul>
    </details>)}
    {!matching.length && <p>Không tìm thấy chi tiết.</p>}
  </aside>;
}

export function PowerStackToolbar({ scope, packs, scopeChanged, inside, toggleInside, exploded, toggleExploded,
  sectionX, sectionBounds, sectionChanged, thermal, thermalChanged, time, timeChanged, times, temperatures,
  exportModel, exportStep, exportingStep, openRender, cfdTemperatures, cfdVisible, toggleCfd }: {
  scope: string; packs: Part[]; scopeChanged: (id: string) => void;
  inside: boolean; toggleInside: () => void; exploded: boolean; toggleExploded: () => void;
  sectionX?: number; sectionBounds: [number, number]; sectionChanged: (x?: number) => void;
  thermal: boolean; thermalChanged: () => void; time: number; timeChanged: (time: number) => void;
  times: number[]; temperatures?: ReadonlyMap<string, number>;
  exportModel?: () => void;
  exportStep?: () => void;
  exportingStep: boolean;
  openRender?: () => void;
  cfdTemperatures?: number[]; cfdVisible: boolean; toggleCfd: () => void;
}) {
  const values = cfdVisible ? cfdTemperatures ?? [] : temperatures ? [...temperatures.values()] : [];
  const low = values.length ? Math.min(...values) : 0;
  const high = values.length ? Math.max(...values) : 0;
  return <div className="module-view-toolbar assembly-toolbar">
    <select aria-label="Cụm lắp ráp" value={scope} onChange={(event) => scopeChanged(event.currentTarget.value)}>
      <option value="">Toàn bộ tủ</option>
      {packs.map(({ id }) => <option value={id} key={id}>Pack {id.slice(5)} · 64S1P</option>)}
    </select>
    <button type="button" className="button quiet" aria-pressed={inside} onClick={toggleInside}>
      {scope ? 'Mở nắp pack' : 'Xem bên trong tủ'}
    </button>
    <button type="button" className="button quiet" aria-pressed={exploded} onClick={toggleExploded}><Layers3 size={15} /> Tách lớp</button>
    <button type="button" className="button quiet" aria-pressed={sectionX !== undefined}
      onClick={() => sectionChanged(sectionX === undefined ? (sectionBounds[0] + sectionBounds[1]) / 2 : undefined)}>
      <ScanLine size={15} /> Mặt cắt
    </button>
    {sectionX !== undefined && <input type="range" aria-label="Vị trí mặt cắt" min={sectionBounds[0]}
      max={sectionBounds[1]} step="0.002" value={sectionX} onChange={(event) => sectionChanged(Number(event.currentTarget.value))} />}
    {!!times.length && <button type="button" className="button quiet" aria-pressed={thermal}
      onClick={thermalChanged}><Thermometer size={15} /> Nhiệt độ cell</button>}
    {!!cfdTemperatures?.length && <button type="button" className="button quiet" aria-pressed={cfdVisible}
      onClick={toggleCfd}><Thermometer size={15} /> Trường nhiệt CFD</button>}
    {thermal && !!times.length && <label className="assembly-temperature">Thời điểm {number(times[time])} s
      <input type="range" aria-label="Thời điểm trường nhiệt" min={0} max={times.length - 1} value={time}
        onChange={(event) => timeChanged(Number(event.currentTarget.value))} /></label>}
    {values.length > 0 && <span className="assembly-temperature-legend"
      title={cfdVisible ? 'Nhiệt độ điểm lấy mẫu trên lưới CFD' : `Chênh nhiệt cell ${number(high - low)} K · thang màu tối thiểu 0,1 K`}>
      {cfdVisible ? 'Mẫu CFD' : 'Cell'} · {number(low)}–{number(cfdVisible ? high : Math.max(high, low + 0.1))} °C
    </span>}
    {exportModel && <button type="button" className="button quiet"
      onClick={exportModel}><Download size={15} /> Dữ liệu CAD</button>}
    {exportStep && <button type="button" className="button quiet" disabled={exportingStep}
      onClick={exportStep}><Download size={15} /> {exportingStep ? 'Đang xuất STEP…' : 'STEP'}</button>}
    {openRender && <button type="button" className="button quiet" onClick={openRender}>Mở bản render</button>}
  </div>;
}

export function downloadAssemblyArtifact(data: Blob, filename: string) {
  const url = URL.createObjectURL(data);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function exportPowerStack(study: Snapshot, cad: CadResult, projectId: string, workflowId: string, draftHash: string) {
  const manifest = { schemaVersion: 1, projectId, revisionId: study.revisionId, workflowId, draftHash,
    parts: study.parts.map(({ id, label, parentId, kind, cad: detail }) => ({ id, label, parentId, kind, material: detail?.material })),
    meshes: cad.meshes };
  downloadAssemblyArtifact(new Blob([JSON.stringify(manifest)], { type: 'application/json' }), `powerstack-${draftHash.slice(0, 12)}.json`);
}

