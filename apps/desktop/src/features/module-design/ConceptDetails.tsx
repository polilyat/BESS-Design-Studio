import { ArrowUpRight, Box, Boxes, Camera, CircuitBoard, Thermometer, Wind } from 'lucide-react';
import { useMemo, useState } from 'react';
import { number, type Part, type Selection } from '../../desktop';
import type { ConceptAnalysis, ConceptDesign } from './contracts';

export const architectureLabels = { cabinet: 'Tủ BESS', container: 'Container BESS', station: 'BESS trong nhà trạm' };
const analysisLabels: Record<string, string> = {
  structuralStatic: 'Ứng suất và biến dạng', thermalSteady: 'Dẫn nhiệt ổn định',
  simscape: 'Simscape điện–nhiệt', openfoam: 'OpenFOAM làm mát',
  visual: 'Đối chiếu ảnh', render: 'Ảnh từ CAD', mujoco: 'Động học MuJoCo',
  matlabControls: 'Điều khiển BMS/EMS trong MATLAB', matlabThermal: 'Lan nhiệt trong MATLAB',
};
const statusLabels: Record<string, string> = {
  queued: 'Đang chờ', running: 'Đang chạy', completed: 'Hoàn tất', failed: 'Lỗi',
  insufficient: 'Chưa đủ cơ sở', pass: 'Đạt', fail: 'Chưa đạt', reference: 'Tham chiếu',
};
const metricOrder: Record<string, string[]> = {
  simscape: ['Điện áp cuối (V)', 'Nhiệt độ cell lớn nhất (°C)', 'Độ tăng nhiệt cell (K)', 'Nhiệt mỗi cell (W)', 'Công suất nhiệt trung bình (W)', 'Dòng tải (A)'],
  openfoam: ['Đỉnh tấm lạnh (°C)', 'Nhiệt độ ra (°C)', 'Chênh áp (Pa)', 'Công suất nhiệt (W)'],
};

export function ConceptDetails({ concept, preview, focus, openModel }: {
  concept: ConceptDesign; preview?: string; focus: (selection: Selection) => void; openModel: () => void;
}) {
  const { brief, assumptions, variants, selectedVariant, selectionReason, layout } = concept;
  const cooling = { liquid: 'Chất lỏng', air: 'Không khí' };
  const facts = [
    ['Công suất', brief.powerKw != null ? number(brief.powerKw) + ' kW' : null],
    ['Dung lượng', brief.capacityKwh != null ? number(brief.capacityKwh) + ' kWh' : null],
    ['Công nghệ lưu trữ', brief.chemistry],
    ['Cấu hình pin', brief.batteryFormat === 'prismatic-cells' ? 'Cell lăng trụ' : brief.batteryFormat === 'oem-pack' ? 'Cụm pin OEM' : null],
    ['Làm mát pin', brief.batteryCooling && cooling[brief.batteryCooling]],
    ['Làm mát điều khiển', brief.controlsCooling && cooling[brief.controlsCooling]],
    ['Điều khiển', brief.controls?.map((name) => name.toUpperCase()).join(' · ')],
    ['Kiểu container', brief.containerFormat?.toUpperCase()],
    ['Kích thước khu vực', brief.availableSizeM?.length ? brief.availableSizeM.map((value) => number(value)).join(' × ') + ' m' : null],
    ['Thiết bị yêu cầu', brief.oem],
    ['Chế độ vận hành', brief.operatingMode],
    ['Địa điểm', brief.site || [brief.administrativeArea, brief.country].filter(Boolean).join(', ')],
  ];
  return <>
    <div className={preview ? 'concept-overview-preview' : undefined}>
      {preview && <button type="button" className="concept-model-preview" onClick={openModel}>
        <img src={'data:image/png;base64,' + preview} alt="" />
        <span><Box size={15} /> Mở bản lắp 3D <ArrowUpRight size={14} /></span>
      </button>}
      <dl className="concept-key-metrics" aria-label="Yêu cầu thiết kế">
        {facts.filter(([, value]) => value).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
    </div>
    {!!assumptions.length && <details className="module-review concept-source-facts">
      <summary>Giả định thiết kế</summary>
      <ul>{assumptions.map((item) => <li key={item}>{item}</li>)}</ul>
    </details>}
    {!!concept.oemStepAssets?.length && <details className="module-review concept-source-facts">
      <summary>STEP OEM đã gắn</summary>
      <ul>{concept.oemStepAssets.map((asset) => <li key={asset.partId}>
        <button type="button" className="button quiet" onClick={() => focus({ kind: 'part', id: asset.partId })}>{asset.fileName}</button>
        <span> {asset.measuredSizeM.map((value) => number(value * 1000)).join(' × ')} mm · SHA-256 <code>{asset.sha256}</code></span>
      </li>)}</ul>
    </details>}
    {concept.refinement && <details open className="module-review">
      <summary>CAD đã sửa và kiểm lại theo ảnh</summary>
      <ul>{concept.refinement.changes.map((change) => <li key={change.partId}>
        <button type="button" className="button quiet" onClick={() => focus({ kind: 'part', id: change.partId })}>{change.partId}</button>
        <span> {change.referenceName} · {change.beforePositionM.map((value) => number(value, 1000)).join(', ')} →
        {' '}{change.afterPositionM.map((value) => number(value, 1000)).join(', ')} mm</span>
      </li>)}</ul>
    </details>}
    {!!variants.length && <section className="concept-layout-options" aria-label="So sánh phương án">
      <h3>Phương án bố trí</h3>
      {selectionReason && <p>{selectionReason}</p>}
      {variants.map((variant) => <details key={variant.id} open={variant.id === selectedVariant}>
        <summary>{variant.label}{variant.id === selectedVariant && ' · Đã chọn'}</summary>
        {variant.reason && <p>{variant.reason}</p>}
        {variant.requiredSizeM && <p>Không gian cần: {variant.requiredSizeM.map((value) => number(value)).join(' × ')} m
          {variant.fits !== undefined && (variant.fits ? ' · Đủ chỗ' : ' · Thiếu chỗ')}
          {variant.footprintM2 != null && ' · ' + number(variant.footprintM2) + ' m²'}</p>}
        {variant.checks?.length ? <ul>{variant.checks.map(({ id, label, status, detail }) =>
          <li key={id}>{label} · {status === 'pass' ? 'Đạt' : status === 'fail' ? 'Chưa đạt' : 'Chưa đủ cơ sở'}. {detail}</li>)}</ul> : null}
      </details>)}
    </section>}
    {!!layout?.installation.length && <details className="module-review">
      <summary>Trình tự đưa thiết bị vào vị trí</summary>
      <ol>{layout.installation.map((step) => <li key={step.id}>
        <button type="button" className="button quiet" onClick={() => focus({ kind: 'part', id: step.partId })}>{step.label}</button>
        <span> {step.waypoints.map((position) => '[' + position.map((value) => number(value)).join(', ') + ']').join(' → ')} m</span>
      </li>)}</ol>
    </details>}
  </>;
}

export function ConceptResults({ analyses, parts, focus }: {
  analyses?: ConceptAnalysis[]; parts?: Part[]; focus: (selection: Selection) => void;
}) {
  const [activeId, setActive] = useState('');
  if (!analyses?.length) return <p className="module-empty-result">Chưa có kết quả mô phỏng hoặc đối chiếu ảnh cho bản concept này.</p>;
  const active = analyses.find((item) => item.id === activeId) ?? analyses.find((item) => item.status === 'failed') ?? analyses[0];
  const part = parts?.find(({ id }) => id === active.partId);
  const metrics = Object.entries(active.metrics ?? {});
  const preference = metricOrder[active.type];
  const headline = preference ? preference.flatMap((key) => metrics.filter(([label]) => label === key)).slice(0, 3) :
    active.type === 'visual' ? [] : metrics.slice(0, 3);
  const extra = metrics.filter(([label]) => !headline.some(([key]) => key === label));
  const label = active.label ?? analysisLabels[active.type] ?? active.type;
  return <div className="concept-results-layout">
    <div className="concept-run-list" role="group" aria-label="Ca mô phỏng và ảnh">
      {analyses.map((item) => {
        const Icon = item.type === 'visual' ? Camera : item.type === 'openfoam' ? Wind : item.type === 'mujoco' ? Box
          : ['simscape', 'matlabControls'].includes(item.type) ? CircuitBoard : Thermometer;
        const subject = parts?.find(({ id }) => id === item.partId)?.label;
        const warning = item.status === 'reference' && item.checks?.some(({ status }) => status === 'fail');
        return <button type="button" key={item.id} aria-pressed={item.id === active.id} onClick={() => setActive(item.id)}>
          <Icon size={17} /><span><strong>{item.label ?? analysisLabels[item.type] ?? item.type}</strong>{subject && <small>{subject}</small>}</span>
          <span className="concept-verdict" data-status={warning ? 'insufficient' : item.status}>
            {warning ? 'Có cảnh báo' : statusLabels[item.status] ?? item.status}</span>
        </button>;
      })}
    </div>
    <article className="concept-run-detail">
      <header><h3>{label}</h3>{part && <button type="button" className="button quiet"
        onClick={() => focus({ kind: 'part', id: part.id })}><ArrowUpRight size={15} />Mở trong 3D</button>}</header>
      {active.basis && <p className="subtle">{active.basis}</p>}
      {active.error && <p className="module-error" role="alert">{active.error}</p>}
      {!!headline.length && <dl className="concept-key-metrics">{headline.map(([key, value]) =>
        <div key={key}><dt>{key}</dt><dd>{number(value)}</dd></div>)}</dl>}
      {active.preview && <img className="concept-run-preview" src={'data:image/png;base64,' + active.preview}
        alt={part ? `${label} của ${part.label}` : `${label} bản lắp`} />}
      {!!active.checks?.length && <div className="concept-check-list">{[...active.checks].sort((a, b) =>
        Number(a.status === 'pass') - Number(b.status === 'pass')).map(({ id, label, status, detail }) =>
        <details key={id} open={status !== 'pass' || undefined}><summary>{label}
          <span className="concept-verdict" data-status={status}>{statusLabels[status]}</span></summary><p>{detail}</p></details>)}</div>}
      {!!extra.length && <details className="module-review concept-source-facts"><summary>Thông số khác</summary>
        <dl className="module-input-summary">{extra.map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{number(value)}</dd></div>)}</dl>
      </details>}
      {active.evidenceSha256 && <details className="module-review concept-source-facts"><summary>Dấu vết mô phỏng</summary>
        <p>SHA-256 đầu vào <code>{active.inputSha256}</code></p>
        <p>SHA-256 kết quả nguồn <code>{active.evidenceSha256}</code></p>
      </details>}
    </article>
  </div>;
}

export function ConceptAssemblyTree({ parts, activeId, choose }: {
  parts: Part[]; activeId?: string; choose: (selection: Selection) => void;
}) {
  const [query, setQuery] = useState('');
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const { byId, children } = useMemo(() => {
    const byId = new Map(parts.map((part) => [part.id, part]));
    const children = new Map<string, Part[]>();
    for (const part of parts) {
      const parent = part.parentId && byId.has(part.parentId) ? part.parentId : '';
      const group = children.get(parent);
      if (group) group.push(part);
      else children.set(parent, [part]);
    }
    return { byId, children };
  }, [parts]);
  const ancestors = new Set<string>();
  let parentId = activeId ? byId.get(activeId)?.parentId : undefined;
  while (parentId && !ancestors.has(parentId)) {
    ancestors.add(parentId);
    parentId = byId.get(parentId)?.parentId;
  }
  const search = query.trim().toLocaleLowerCase('vi');
  const roots = search ? parts.filter(({ id, label }) => `${id} ${label}`.toLocaleLowerCase('vi').includes(search))
    : children.get('') ?? [];
  function branch(part: Part) {
    const items = search ? undefined : children.get(part.id);
    const open = expanded[part.id] ?? (!!items && (ancestors.has(part.id) || !part.parentId));
    return <li key={part.id}>
      <div className="assembly-tree-branch">
        <button type="button" aria-pressed={activeId === part.id} title={part.id}
          onClick={() => choose({ kind: 'part', id: part.id })}><Box size={13} aria-hidden="true" />{part.label}</button>
        {items && <button type="button" className="assembly-tree-expand" aria-expanded={open}
          aria-label={'Chi tiết của ' + part.label}
          onClick={() => setExpanded((previous) => ({ ...previous, [part.id]: !open }))}>{open ? '−' : '+'}</button>}
      </div>
      {open && items && <ul className="assembly-tree-children">{items.map(branch)}</ul>}
    </li>;
  }
  return <aside className="assembly-tree" aria-label="Cây lắp ráp">
    <header><Boxes size={15} aria-hidden="true" /><strong>Cây lắp ráp</strong></header>
    <input type="search" aria-label="Tìm chi tiết" placeholder="Mã hoặc tên chi tiết" value={query}
      onChange={(event) => setQuery(event.target.value)} />
    {roots.length ? <ul>{roots.map(branch)}</ul> : <p className="subtle">Không tìm thấy chi tiết phù hợp.</p>}
  </aside>;
}
