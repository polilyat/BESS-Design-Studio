import { ArrowUpRight, Box, Check, CircleHelp, Download, FileText, Image as ImageIcon, Layers3, ShieldCheck, X } from 'lucide-react';
import { useMemo, useState } from 'react';
import { errorMessage, number, type Selection, type Snapshot } from '../../desktop';
import { ContainerScene } from '../scene';
import { catalogMesh, ComponentThumbnail, isConceptComponent, useVersionGeometry, type ComponentMesh } from './ComponentThumbnail';
import { materialFamily, materialReference } from './componentMaterials';
import type { CadReview, ConceptDesign, ConceptSource, ComponentDefinition } from './contracts';

const verdicts = { pass: 'Đạt', fail: 'Chưa đạt', insufficient: 'Thiếu dữ liệu' };
const sourceKinds: Record<string, string> = { step: 'STEP', product: 'Sản phẩm', image: 'Ảnh hãng', datasheet: 'Datasheet',
  drawing: 'Bản vẽ', standard: 'Tiêu chuẩn' };
const sourceLabels = { assumption: 'Bố trí concept', photo: 'Đối chiếu ảnh', oem: 'Hồ sơ hãng', 'oem-reference': 'Tham khảo hãng', reference: 'Tham khảo' };

type Tab = 'overview' | 'materials' | 'sources';
const tabs: { id: Tab; label: string }[] = [{ id: 'overview', label: 'Chi tiết' }, { id: 'materials', label: 'Vật liệu' }, { id: 'sources', label: 'Hồ sơ' }];
export const dimensions = (item: ComponentDefinition) => item.sizeM.map((size) => number(Math.round(size * 10000) / 10)).join(' × ') + ' mm';

export type LibraryItem = { definition: ComponentDefinition; approved?: boolean; owned?: boolean };
export type Child = LibraryItem & { count: number };

export function ComponentInspector({ item, instances, models, modelId, selectModel, children, checks, sources, step, projectId,
  publishing, canPublish, publish, choose, focus, close, exportDrawing, theme }: {
  item: LibraryItem; instances: Snapshot['parts']; models?: ComponentMesh[]; modelId?: string; selectModel: (id: string) => void;
  children: Child[]; checks: CadReview['checks']; sources: ConceptSource[]; step?: NonNullable<ConceptDesign['oemStepAssets']>[number];
  projectId?: string; publishing: boolean; canPublish: boolean; publish: () => void; choose: (version: string) => void;
  focus: (selection: Selection) => void; close: () => void; exportDrawing?: (format: 'pdf' | 'dxf') => Promise<void>;
  theme: 'graphite' | 'daylight';
}) {
  const [tab, setTab] = useState<Tab>('overview');
  const [interactive, setInteractive] = useState(false);
  const [saving, setSaving] = useState('');
  const [failure, setFailure] = useState('');
  const { definition, approved } = item;
  const stored = useVersionGeometry(projectId, definition, interactive && !instances.length);
  const shapes = useMemo(() => models?.length ? models : stored.mesh ? [catalogMesh(definition, stored.mesh)] : [], [models, stored.mesh, definition]);
  const onClose = () => { setInteractive(false); close(); };
  const part = instances.find(({ id }) => id === modelId) ?? instances[0];
  const ports = definition.interfaces ?? [];
  const grade = materialReference(definition.material);
  const material = materialFamily(definition.material);
  const standards = Array.from(new Set([...ports.map(({ standard }) => standard).filter(Boolean), grade?.standard].filter(Boolean)));
  const materialCounts = new Map<string, number>();
  for (const { definition, count } of children) {
    const name = materialFamily(definition.material);
    if (name) materialCounts.set(name, (materialCounts.get(name) ?? 0) + count);
  }
  const cadStudy = useMemo(() => {
    if (!shapes.length) return;
    const parts = shapes.map(({ part }) => part);
    return { studyId: projectId ?? 'catalog', revisionId: definition.version, title: definition.name,
      revisionNumber: 0, parts, ports: [], connections: [], routes: [], issues: [] } satisfies Snapshot;
  }, [definition, projectId, shapes]);
  const cad = useMemo(() => cadStudy && ({ revisionId: cadStudy.revisionId, cadVersion: 0, assets: [],
    meshes: shapes.map(({ mesh }) => mesh), issues: [], checkedPairs: 0, candidatePairs: 0, cadPairs: 0, contacts: 0 }), [cadStudy, shapes]);
  async function save(format: 'pdf' | 'dxf') {
    if (!exportDrawing || saving) return;
    setSaving(format); setFailure('');
    try { await exportDrawing(format); }
    catch (error) { setFailure(errorMessage(error)); }
    finally { setSaving(''); }
  }
  return <aside className="component-inspector" aria-label={'Chi tiết ' + definition.name}>
    <header className="component-inspector-title">
      <div><h3>{definition.name}</h3><span className="component-code">{definition.code}</span></div>
      <button className="icon-button" type="button" aria-label="Đóng chi tiết" onClick={onClose}><X size={16} /></button>
    </header>
    <div className="component-inspector-stage">
      {interactive && cadStudy ? <ContainerScene key={part?.id ?? definition.version} study={cadStudy} cadResult={cad}
        selection={null} choose={() => {}} proposed={false} theme={theme} provisional={null}
        label={definition.name} modelSpan={Math.max(...definition.sizeM) * 1.2} inspectAssembly conceptView={isConceptComponent(definition)} />
        : <ComponentThumbnail definition={definition} meshes={models} projectId={projectId} />}
      {!interactive && (shapes.length > 0 || !!definition.geometry && !instances.length && !!projectId) && <button className="button component-preview-action" type="button"
        onClick={() => setInteractive(true)}><Box size={15} /> Xem 3D</button>}
      {interactive && !cadStudy && <p className="component-preview-action" role="status">{stored.failed || stored.mesh === null ? 'Chưa mở được hình học 3D' : 'Đang tải CAD…'}</p>}
    </div>
    <div className="component-selection">
      {instances.length > 1 && <select aria-label="Vị trí linh kiện trong bản lắp" value={part?.id}
        onChange={(event) => selectModel(event.target.value)}>{instances.map(({ id, label }) => <option value={id} title={id} key={id}>{label} · {id}</option>)}</select>}
      {part && <button className="button quiet" type="button" onClick={() => focus({ kind: 'part', id: part.id })}>
        <ArrowUpRight size={15} /> Định vị bản lắp</button>}
      {canPublish && item.owned && !approved && <button className="button" type="button" onClick={publish} disabled={publishing}>
        <ShieldCheck size={15} /> {publishing ? 'Đang duyệt…' : 'Duyệt vào kho chung'}</button>}
    </div>
    <nav className="component-inspector-tabs" aria-label="Thông tin linh kiện">
      {tabs.map(({ id, label }) => <button type="button" aria-pressed={tab === id} key={id} onClick={() => setTab(id)}>{label}</button>)}
    </nav>
    <div className="component-inspector-body">
      {tab === 'overview' && <>
        {definition.purpose && <p>{definition.purpose}</p>}
        <dl className="component-data">
          <div><dt>Kích thước X × Y × Z</dt><dd>{dimensions(definition)}</dd></div>
          <div><dt>Trong bản lắp</dt><dd>{instances.length}</dd></div>
          {step && <div><dt>Kích thước đo từ STEP</dt><dd>{step.measuredSizeM.map((size) => number(size, 1000)).join(' × ')} mm</dd></div>}
        </dl>
        {!!children.length && <section className="component-detail-section" aria-label="Chi tiết cấu thành">
          <h4><Layers3 size={15} /> Chi tiết cấu thành</h4>
          <ul className="component-link-list">{children.map(({ definition, count }) => <li key={definition.version}>
            <button type="button" onClick={() => choose(definition.version)}><span>{definition.name}</span><span>×{count} <ArrowUpRight size={13} /></span></button>
          </li>)}</ul>
        </section>}
        {!!ports.length && <section className="component-detail-section" aria-label="Giao diện kết nối"><h4>Giao diện kết nối</h4>
          <ul className="component-link-list">{ports.map((port) => <li className="component-label-row" key={port.id ?? port.label ?? port.name}>
            <span>{port.label || port.name || port.id}</span><span>{port.standard || port.domain || port.kind}</span></li>)}</ul>
        </section>}
        {!!checks.length && <section className="component-detail-section" aria-label="Kết quả kiểm định"><h4>Kết quả kiểm định</h4>
          <ul className="component-check-list">{checks.map(({ id, label, status, detail }) => <li key={id}>
            <details><summary><span>{label}</span><span className={'component-verdict ' + status}>
              {status === 'pass' ? <Check size={13} /> : status === 'fail' ? <X size={13} /> : <CircleHelp size={13} />}{verdicts[status]}</span>
            </summary><p>{detail}</p></details>
          </li>)}</ul>
        </section>}
      </>}
      {tab === 'materials' && <>
        <dl className="component-data">
          <div><dt>Vật liệu thiết kế</dt><dd>{material ?? 'Chưa xác nhận'}</dd></div>
          <div><dt>Mác vật liệu</dt><dd>{grade?.grade ?? 'Chưa xác nhận'}</dd></div>
        </dl>
        {grade && <section className="component-detail-section" aria-label="Đặc tính vật liệu"><h4>Đặc tính tham khảo</h4>
          <dl className="component-data">{grade.properties.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
          <a className="component-source-link" href={grade.url} target="_blank" rel="noreferrer"><span>{grade.publisher}<small>{grade.basis}</small></span><ArrowUpRight size={15} /></a>
        </section>}
        {!!materialCounts.size && <section className="component-detail-section" aria-label="Vật liệu cấu thành"><h4>Vật liệu cấu thành</h4>
          <dl className="component-data">{Array.from(materialCounts, ([label, count]) => <div key={label}>
            <dt>{label}</dt><dd>{count} chi tiết</dd></div>)}</dl>
        </section>}
      </>}
      {tab === 'sources' && <>
        <dl className="component-data">
          <div><dt>Phiên bản</dt><dd><code title={definition.version}>{definition.version.slice(0, 12)}</code></dd></div>
          {approved != null && <div><dt>Phạm vi</dt><dd>{approved ? 'Kho chung' : 'Bản nháp dự án'}</dd></div>}
          <div><dt>Cơ sở dữ liệu</dt><dd>{sourceLabels[definition.provenance.kind]}</dd></div>
          {definition.provenance.dimensionBasis && <div><dt>Cơ sở kích thước</dt><dd>{definition.provenance.dimensionBasis}</dd></div>}
        </dl>
        {!!standards.length && <section className="component-detail-section"><h4>Tiêu chuẩn tham chiếu</h4>
          <ul className="component-tags">{standards.map((label) => <li key={label}>{label}</li>)}</ul></section>}
        <section className="component-detail-section" aria-label="Tài liệu và bản vẽ"><h4>Tài liệu và bản vẽ</h4>
          {step && <div className="component-source-row"><span><Box size={15} />{step.fileName}</span><code title={step.sha256}>{step.sha256.slice(0, 12)}</code></div>}
          {definition.provenance.url?.startsWith('https://') && !sources.some(({ url }) => url === definition.provenance.url) &&
            <a className="component-source-link" href={definition.provenance.url} target="_blank" rel="noreferrer">
              <span>{definition.provenance.name ?? 'Nguồn linh kiện'}</span><ArrowUpRight size={15} /></a>}
          {sources.map(({ id, kind, title, page, sha256, url, status, candidateKinds }) => url.startsWith('https://') && <a key={id} className="component-source-link"
            href={url} target="_blank" rel="noreferrer"><span>{kind === 'image' ? <ImageIcon size={15} /> : <FileText size={15} />}
              <span>{title}<small>{[candidateKinds?.length ? 'Tham chiếu theo nhóm' : kind && sourceKinds[kind], page && 'Trang ' + page,
                status === 'discovered' ? 'Chờ kiểm chứng' : sha256?.slice(0, 12)].filter(Boolean).join(' · ')}</small></span>
            </span><ArrowUpRight size={15} /></a>)}
          {exportDrawing && part && <div className="component-selection" aria-label="Xuất bản vẽ bản lắp">
            {(['pdf', 'dxf'] as const).map((format) => <button key={format} type="button" className="button" disabled={!!saving}
              onClick={() => { void save(format); }}><Download size={15} /> {saving === format ? 'Đang xuất…' : `Bản lắp ${format.toUpperCase()}`}</button>)}
          </div>}
          {!sources.length && !step && !definition.provenance.url && !exportDrawing && <p className="component-empty">Chưa có hồ sơ đính kèm.</p>}
          {failure && <p className="module-error" role="alert">{failure}</p>}
        </section>
      </>}
    </div>
  </aside>;
}
