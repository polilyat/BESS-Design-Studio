import { Box, FileDown, FileUp, RefreshCw, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { number, selectedPartId, type CadReportFormat, type CadResult, type Selection, type Snapshot } from '../../desktop';
import './cad.css';

export type CadAction = { kind: 'import'; partId: string; rotationDeg: number }
  | { kind: 'fixture'; variant: 'clash' | 'clear' }
  | { kind: 'remove'; partId: string }
  | { kind: 'export'; format: CadReportFormat };

export type CadControls = {
  result: CadResult | null;
  pending: boolean;
  locked: boolean;
  error: string;
  notice: string;
  refresh: () => void;
  cancelDesignPreview?: () => void;
  act: (action: CadAction) => void;
};

const exportNames = { pdf: 'Xuất PDF', dxf: 'Xuất DXF', csv: 'Xuất BOM CSV' };

export function CadReportButton({ controls, format }: { controls: CadControls; format: CadReportFormat }) {
  return <button type="button" className="button" disabled={!controls.result || controls.pending || controls.locked}
    onClick={() => controls.act({ kind: 'export', format })}><FileDown size={14} /> {exportNames[format]}</button>;
}

export function CadFeedback({ controls }: { controls: CadControls }) {
  return <>
    {controls.pending && <p className="cad-note" role="status">Đang xử lý CAD…</p>}
    {controls.notice && <p className="cad-note cad-notice" role="status">{controls.notice}</p>}
    {controls.error && <p className="cad-note cad-error" role="alert">{controls.error}</p>}
  </>;
}

export function CadPanel({ study, selection, choose, controls }: {
  study: Snapshot; selection: Selection | null; choose: (selection: Selection) => void; controls: CadControls;
}) {
  const { result, pending, locked, refresh, act } = controls;
  const selected = study.parts.find(({ id }) => id === selectedPartId(study, selection));
  const asset = result?.assets.find(({ partId }) => partId === selected?.id);
  const [rotation, setRotation] = useState('0');
  const angle = Number(rotation.replace(',', '.'));
  const validAngle = rotation.trim() !== '' && Number.isFinite(angle) && angle >= -360 && angle <= 360;
  const canWrite = !!result && !pending && !locked;

  useEffect(() => { setRotation(String(asset?.rotationDeg ?? 0)); }, [selected?.id, asset?.rotationDeg]);

  return <section className="cad-panel" aria-label="Mô hình CAD STEP">
    <header className="cad-heading">
      <h3><Box size={15} /> Mô hình CAD STEP</h3>
      <button type="button" className="icon-button" disabled={pending || locked} aria-label="Làm mới CAD" title="Làm mới CAD" onClick={refresh}><RefreshCw size={14} /></button>
    </header>
    <CadFeedback controls={controls} />
    {controls.cancelDesignPreview && <div className="cad-actions">
      <p className="cad-note">Đang xem trước thiết kế.</p>
      <button type="button" className="button" onClick={controls.cancelDesignPreview}>Hủy xem trước</button>
    </div>}
    <div className="cad-actions">
      <button className="button" type="button" disabled={!canWrite} onClick={() => act({ kind: 'fixture', variant: 'clash' })}>Nạp mẫu có giao nhau</button>
      <button className="button" type="button" disabled={!canWrite} onClick={() => act({ kind: 'fixture', variant: 'clear' })}>Nạp mẫu không giao nhau</button>
    </div>
    <p className="cad-note">Mẫu tổng hợp 40HC gắn STEP vào khoang phụ trợ và PCS. Tệp đã nhập được giữ nguyên khi nạp mẫu.</p>
    <div className="cad-import">
      <label>Vị trí gắn STEP
        <select value={selected?.id ?? ''} disabled={pending || locked} onChange={(event) => {
          if (event.target.value) choose({ kind: 'part', id: event.target.value });
        }}>
          <option value="" disabled>Chọn một vị trí</option>
          {study.parts.map((part) => <option value={part.id} key={part.id}>{part.label} · {part.id}</option>)}
        </select>
      </label>
      <label>Yaw quanh Y (°)
        <input type="number" step="any" min={-360} max={360} value={rotation} onChange={(event) => setRotation(event.target.value)}
          disabled={pending || locked} />
      </label>
    </div>
    <p className="cad-note">Căn tâm hộp bao STEP vào tâm vị trí sau khi xoay quanh trục Y. Kích thước nguồn được giữ theo đơn vị STEP.</p>
    <div className="cad-actions">
      <button type="button" className="button primary" disabled={!canWrite || !selected || !validAngle} onClick={() => {
        if (selected) act({ kind: 'import', partId: selected.id, rotationDeg: angle });
      }}><FileUp size={14} /> Nhập STEP</button>
      <button type="button" className="button quiet" disabled={!canWrite || !asset} onClick={() => {
        if (asset) act({ kind: 'remove', partId: asset.partId });
      }}><Trash2 size={14} /> Gỡ STEP</button>
    </div>
    {result && <div className="cad-evidence">
      <p><strong>{result.assets.length} vị trí STEP</strong> · CAD v{result.cadVersion}
        {result.checkedPairs > 0 && <> · {result.checkedPairs} cặp xét</>}</p>
      {result.checkedPairs > 0 && <p className="cad-note">{result.candidatePairs} phép kiểm giao khối OCCT · {result.cadPairs} cặp STEP–STEP · {result.contacts} tiếp xúc</p>}
      {result.checkedPairs > 0 && <p className="cad-note">Kiểm hình học tĩnh. Các vị trí chưa gắn STEP dùng khối hộp concept trong phép kiểm.</p>}
      {result.checkedPairs > 0 && result.issues.length === 0 && <p className="cad-notice">Không phát hiện giao thể tích trong các cặp đã xét.</p>}
      {result.issues.length > 0 && <ul className="cad-issues">
        {result.issues.map((issue) => <li key={issue.id}>
          <button className="button quiet" type="button" onClick={() => choose({ kind: 'part', id: issue.entityId })}>{issue.message}</button>
          {issue.cad && <span>{number(issue.cad.volumeM3, 1000)} L giao nhau</span>}
        </li>)}
      </ul>}
      {!!result.assets.length && <details className="cad-provenance" open={!!asset || undefined}>
        <summary>Nguồn hình học</summary>
        <ul>{result.assets.map((item) => <li className={item.partId === selected?.id ? 'selected' : ''} key={item.partId}>
          <button type="button" className="button quiet" title={item.partId} onClick={() => choose({ kind: 'part', id: item.partId })}>{item.fileName}</button>
          <span className="cad-note">{item.partId} · {number(item.rotationDeg)}°{item.fixture ? ' · Mẫu tổng hợp' : ''}</span>
          <code title={item.sha256}>SHA-256 {item.sha256}</code>
        </li>)}</ul>
      </details>}
    </div>}
    <div className="cad-actions cad-reports"><CadReportButton controls={controls} format="pdf" /><CadReportButton controls={controls} format="dxf" /></div>
  </section>;
}
