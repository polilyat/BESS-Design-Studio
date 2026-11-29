import { useState, type FormEvent } from 'react';
import type { CadDefinition, CadGeometry, CadInstance, CadModel, CadPlaced, CadVector, Equipment } from './contracts';
import { display } from './Results';
import { CadCopyControls } from './CadCopyControls';
import { CadLayers, protectedCadBranches } from './CadLayers';
import './cadAssemblyEditor.css';

export const emptyCadModel: CadModel = { definitions: [], instances: [] };
export const cadOriginLabel = (point: CadVector) => point.map(display).join(' / ') + ' mm';
const kinds = { part: 'Chi tiết', assembly: 'Cụm lắp' };
const axes = ['X', 'Y', 'Z'];
const dimensions = ['Rộng', 'Sâu', 'Cao'];

type Props = {
  model: CadModel;
  savedModel?: CadModel;
  equipment: Equipment[];
  geometry?: CadGeometry;
  savedGeometry?: CadGeometry;
  selectedId?: string;
  locked: boolean;
  canEdit: boolean;
  select: (id: string | undefined) => void;
  stage: (model: CadModel, selectedId?: string) => Promise<boolean>;
};

const field = (data: FormData, name: string) => String(data.get(name) ?? '').trim();
const number = (data: FormData, name: string) => Number(field(data, name));

export function CadAssemblyEditor({ model, savedModel, equipment, geometry, savedGeometry, selectedId, locked, canEdit, select, stage }: Props) {
  const [definitionId, setDefinitionId] = useState('');
  const [libraryOpen, setLibraryOpen] = useState(!model.definitions.length);
  const definition = model.definitions.find(item => item.id === definitionId);
  const instance = model.instances.find(item => item.id === selectedId);
  const placed = geometry?.instances.find(item => item.id === selectedId);
  const saved = savedGeometry?.instances.find(item => item.id === selectedId);
  const definitions = new Map(model.definitions.map(item => [item.id, item]));
  const editDisabled = locked || !canEdit;
  const protectedLayer = instance && protectedCadBranches(model,savedModel).get(instance.id);

  return <section className="dw-editor dw-cad-editor" aria-labelledby="dw-cad-title">
    <h3 id="dw-cad-title">Cụm lắp trên mặt bằng</h3>
    <p>Gốc mỗi chi tiết là góc nhỏ nhất theo XYZ. Góc dương quay ngược chiều kim đồng hồ quanh +Z.</p>
    {!canEdit && <p>Quyền chỉ đọc · Có thể xem vị trí và xuất hồ sơ đã lưu.</p>}
    <CadLayers model={model} saved={savedModel} disabled={editDisabled} stage={next=>stage(next,selectedId)}/>
    <details open={libraryOpen} onToggle={event => setLibraryOpen(event.currentTarget.open)} className="dw-cad-library">
      <summary>Thư viện CAD ({model.definitions.length})</summary>
      <fieldset disabled={editDisabled}>
        {!!model.definitions.length && <label>Định nghĩa đang sửa
          <select value={definitionId} onChange={event => setDefinitionId(event.target.value)}>
            <option value="">Định nghĩa mới</option>
            {model.definitions.map(item => <option key={item.id} value={item.id}>{item.id} · {item.label}</option>)}
          </select>
        </label>}
        <DefinitionForm key={JSON.stringify(definition)} definition={definition} apply={async next => {
          const current = model.definitions.some(item => item.id === next.id);
          if (current && definition?.id !== next.id) return false;
          return stage({ ...model, definitions: definition
            ? model.definitions.map(item => item.id === definition.id ? next : item)
            : [...model.definitions, next] }, selectedId);
        }} existingIds={model.definitions.map(item => item.id)} />
      </fieldset>
    </details>
    {!!model.instances.length && !geometry && <p role="status">Bấm Xem chênh lệch để tính vị trí CAD theo bản nháp hiện tại.</p>}
    {!!model.instances.length && <div className="dw-tablewrap">
      <table aria-label="Cụm lắp trên mặt bằng">
        <thead><tr><th scope="col">Mã instance</th><th scope="col">Định nghĩa</th><th scope="col">Mốc đặt</th>
          <th scope="col">XYZ bản vẽ (mm)</th><th scope="col">Góc Z bản vẽ</th>{!!model.layers?.length&&<th scope="col">Lớp CAD</th>}</tr></thead>
        <tbody>{model.instances.map(item => {
          const world = geometry?.instances.find(candidate => candidate.id === item.id);
          return <tr key={item.id} data-selected={selectedId === item.id}>
            <th scope="row"><button type="button" aria-pressed={selectedId === item.id} onClick={() => select(item.id)}>{item.id}</button></th>
            <td>{definitions.get(item.definitionId)?.label ?? item.definitionId}</td>
            <td>{item.parentId ?? item.anchorPortId ?? 'Mốc bản vẽ'}</td>
            <td className="mono">{world ? world.worldOriginMm.map(display).join(' / ') : '—'}</td>
            <td className="mono">{world ? display(world.worldYawDeg) + '°' : '—'}</td>
            {!!model.layers?.length&&<td>{item.layerId??'—'}</td>}
          </tr>;
        })}</tbody>
      </table>
    </div>}
    {placed && <CadPosition placed={placed} saved={saved} />}
    {protectedLayer&&<p role="status">Vị trí hoặc cấu kiện con thuộc lớp đang khóa <b>{protectedLayer}</b>. Lưu thao tác mở khóa trước khi chỉnh.</p>}
    {instance && <CadCopyControls key={instance.id} model={model} instance={instance} locked={editDisabled||!!protectedLayer} stage={stage}/>}
    {!!model.definitions.length && <fieldset disabled={editDisabled}>
      <div className="dw-fields">
        <h4>{instance ? 'Vị trí ' + instance.id : 'Đặt instance'}</h4>
        {instance && <button type="button" className="button" onClick={() => select(undefined)}>Đặt instance mới</button>}
      </div>
      <fieldset disabled={!!protectedLayer}><InstanceForm key={JSON.stringify(instance)} instance={instance} model={model} savedModel={savedModel} equipment={equipment}
        apply={next => stage({ ...model, instances: instance
          ? model.instances.map(item => item.id === instance.id ? next : item)
          : [...model.instances, next] }, next.id)} /></fieldset>
    </fieldset>}
    {!!geometry?.clashes.length && <section aria-label="Va chạm chi tiết" className="dw-cad-clashes">
      <h4>Va chạm chi tiết ({geometry.clashes.length})</h4>
      <p>Chọn một mã để định vị trên mặt bằng.</p>
      <ul>{geometry.clashes.map(({ firstId, secondId }) => <li key={JSON.stringify([firstId, secondId])}>
        <button type="button" className="button" aria-label={'Định vị va chạm ' + firstId} onClick={() => select(firstId)}>{firstId}</button>
        <span aria-hidden="true"> ↔ </span>
        <button type="button" className="button" aria-label={'Định vị va chạm ' + secondId} onClick={() => select(secondId)}>{secondId}</button>
      </li>)}</ul>
    </section>}
    {!!geometry?.bom.length && <details>
      <summary>Bảng vật tư CAD ({geometry.bom.length})</summary>
      <div className="dw-tablewrap"><table aria-label="Bảng vật tư CAD">
        <thead><tr><th scope="col">Mã định nghĩa</th><th scope="col">Tên</th><th scope="col">Loại</th><th scope="col">Số lượng</th></tr></thead>
        <tbody>{geometry.bom.map(row => <tr key={row.definitionId}>
          <th scope="row">{row.definitionId}</th><td>{row.label}</td><td>{kinds[row.kind]}</td><td>{row.quantity}</td>
        </tr>)}</tbody>
      </table></div>
    </details>}
  </section>;
}

function DefinitionForm({ definition, apply, existingIds }: {
  definition?: CadDefinition;
  apply: (definition: CadDefinition) => Promise<boolean>;
  existingIds: string[];
}) {
  const [kind, setKind] = useState<CadDefinition['kind']>(definition?.kind ?? 'part');
  const [error, setError] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const id = field(data, 'id');
    const label = field(data, 'label');
    if (!id || !label || (!definition && existingIds.includes(id))) {
      setError(!id || !label ? 'Nhập mã và tên định nghĩa.' : 'Mã định nghĩa đã có trong thư viện.');
      return;
    }
    setError('');
    const sizeMm: CadVector | null = kind === 'part' ? [number(data, 'size0'), number(data, 'size1'), number(data, 'size2')] : null;
    if (await apply({ id, label, kind, sizeMm, source: field(data, 'source') }) && !definition) {
      form.reset();
      setKind('part');
    }
  }

  return <form onSubmit={event => void submit(event)}>
    <div className="dw-fields">
      <label>Kiểu cấu kiện<select value={kind} disabled={!!definition} onChange={event => setKind(event.target.value as CadDefinition['kind'])}>
        <option value="part">Chi tiết</option><option value="assembly">Cụm lắp</option>
      </select></label>
      <label>Mã định nghĩa<input name="id" required maxLength={120} readOnly={!!definition} defaultValue={definition?.id} /></label>
      <label>Tên định nghĩa<input name="label" required maxLength={240} defaultValue={definition?.label} /></label>
      {kind === 'part' && dimensions.map((label, index) => <label key={label}>{label} (mm)
        <input name={'size' + index} type="number" min="0" step="any" required defaultValue={definition?.sizeMm?.[index]} />
      </label>)}
      <label>Nguồn<input name="source" maxLength={1200} defaultValue={definition?.source} /></label>
      <button className="button">Xem trước định nghĩa</button>
    </div>
    {error && <p role="alert">{error}</p>}
  </form>;
}

function InstanceForm({ instance, model, savedModel, equipment, apply }: {
  instance?: CadInstance; model: CadModel; savedModel?: CadModel; equipment: Equipment[]; apply: (instance: CadInstance) => Promise<boolean>;
}) {
  const [binding, setBinding] = useState(instance?.anchorPortId ? 'port' : instance?.parentId ? 'assembly' : 'world');
  const [error, setError] = useState('');
  const assemblies = new Set(model.definitions.filter(item => item.kind === 'assembly').map(item => item.id));
  const parents = model.instances.filter(item => assemblies.has(item.definitionId) && item.id !== instance?.id);
  const ports = equipment.flatMap(item => item.ports.map(port => ({ id: port.id, equipmentId: item.id })));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const id = field(data, 'id');
    if (!id || (!instance && model.instances.some(item => item.id === id))) {
      setError(!id ? 'Nhập mã instance.' : 'Mã instance đã có trên mặt bằng.');
      return;
    }
    setError('');
    void apply({
      id, definitionId: field(data, 'definition'), yawDeg: number(data, 'yaw'),
      ...(model.layers?.length || instance?.layerId ? {layerId: field(data,'layer') || null} : {}),
      positionMm: binding === 'port' ? [0, 0, number(data, 'axis2')] : [number(data, 'axis0'), number(data, 'axis1'), number(data, 'axis2')],
      parentId: binding === 'assembly' ? field(data, 'parent') : null,
      anchorPortId: binding === 'port' ? field(data, 'port') : null,
    });
  }
  return <form onSubmit={submit}>
    <div className="dw-fields">
      <label>Định nghĩa<select name="definition" required defaultValue={instance?.definitionId ?? ''}>
        <option value="" disabled>Chọn định nghĩa</option>
        {model.definitions.map(item => <option key={item.id} value={item.id}>{item.id} · {item.label}</option>)}
      </select></label>
      <label>Mã instance<input name="id" required maxLength={120} readOnly={!!instance} defaultValue={instance?.id} /></label>
      {!!model.layers?.length&&<label>Lớp của cấu kiện<select name="layer" defaultValue={instance?.layerId??''}>
        <option value="">Chưa gán lớp</option>
        {model.layers.map(layer=><option key={layer.id} value={layer.id}
          disabled={layer.locked||savedModel?.layers?.some(saved=>saved.id===layer.id&&saved.locked)}>{layer.label} · {layer.id}</option>)}
      </select></label>}
      <label>Mốc đặt<select value={binding} onChange={event => setBinding(event.target.value)}>
        <option value="world">Mốc bản vẽ</option><option value="assembly" disabled={!parents.length}>Cụm cha</option>
        <option value="port" disabled={!ports.length}>Cổng khảo sát</option>
      </select></label>
      {binding === 'assembly' && <label>Cụm cha<select name="parent" required defaultValue={instance?.parentId ?? ''}>
        <option value="" disabled>Chọn cụm cha</option>{parents.map(item => <option key={item.id}>{item.id}</option>)}
      </select></label>}
      {binding === 'port' && <label>Cổng khảo sát<select name="port" required defaultValue={instance?.anchorPortId ?? ''}>
        <option value="" disabled>Chọn cổng</option>
        {ports.map(item => <option key={item.id} value={item.id}>{item.id} · {item.equipmentId}</option>)}
      </select></label>}
      {axes.map((axis, index) => {
        const anchored = index < 2 && binding === 'port';
        return <label key={axis + anchored}>{axis} cục bộ (mm)
          <input name={'axis' + index} type="number" step="any" required readOnly={anchored}
            defaultValue={anchored ? 0 : instance?.positionMm[index] ?? 0} />
        </label>;
      })}
      <label>Góc quay Z (°)<input name="yaw" type="number" step="any" required defaultValue={instance?.yawDeg ?? 0} /></label>
      <button className="button">Xem trước vị trí</button>
    </div>
    {binding === 'port' && <p>X và Y trùng tọa độ cổng khảo sát. Z đo từ mốc cao độ của bản vẽ.</p>}
    {error && <p role="alert">{error}</p>}
  </form>;
}

function CadPosition({ placed, saved }: { placed: CadPlaced; saved?: CadPlaced }) {
  const changed = saved && (saved.worldYawDeg !== placed.worldYawDeg
    || saved.worldOriginMm.some((value, index) => value !== placed.worldOriginMm[index]));

  return <div className="dw-cad-inspection">
    <p><strong>{placed.id}</strong> · Tọa độ bản vẽ {cadOriginLabel(placed.worldOriginMm)} · Góc Z {display(placed.worldYawDeg)}°</p>
    {changed && <p>Bản đã lưu {cadOriginLabel(saved.worldOriginMm)} · Góc Z {display(saved.worldYawDeg)}°</p>}
  </div>;
}
