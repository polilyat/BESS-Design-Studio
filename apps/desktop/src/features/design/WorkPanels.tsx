import { AlertCircle, AlertTriangle, Battery, Box, Cable, CircleHelp, ExternalLink, FileCheck2, Info, Network, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { entitySelection, errorMessage, geometryLabel, linkedConnection, number, request, selectedPartId, type Issue, type RegulationReference, type Selection, type Snapshot, type Standard } from '../../desktop';
import './problems-regulation.css';
import { ElectricalRules } from '../electrical';

type PanelProps = { study: Snapshot; selection: Selection | null; choose: (selection: Selection | null) => void };

export function Explorer({ study, selection, choose }: PanelProps) {
  const activePartId = selectedPartId(study, selection);
  const connection = linkedConnection(study, selection);
  const [showPacks, setShowPacks] = useState(false);
  const packCount = study.parts.filter((part) => part.kind.toLowerCase() === 'pack').length;
  return <div className="panel-scroll explorer">
    <div className="explorer-title"><Box size={19} /><div><strong>Concept 40HC</strong><small>{study.parts.length} đối tượng hình học</small></div></div>
    <h2>THIẾT BỊ</h2>
    {study.parts.filter((part) => showPacks || part.kind.toLowerCase() !== 'pack').map((part) => {
      const isBattery = part.kind.toLowerCase().includes('rack') || part.kind.toLowerCase().includes('pack');
      const Icon = isBattery ? Battery : Box;
      return <button type="button" className={'tree-row' + (activePartId === part.id ? ' selected' : '')} key={part.id} aria-pressed={activePartId === part.id}
        onClick={() => choose({ kind: 'part', id: part.id })}><Icon size={15} /><span>{part.label}</span></button>;
    })}
    {packCount > 0 && <button type="button" className="tree-row show-packs" aria-expanded={showPacks} onClick={() => setShowPacks(!showPacks)}>{showPacks ? 'Ẩn pack' : `Hiện ${packCount} pack`}</button>}
    <h2>KẾT NỐI</h2>
    {study.connections.map((item) => <button type="button" key={item.id} aria-pressed={connection?.id === item.id}
      className={'tree-row' + (connection?.id === item.id ? ' selected' : '')} onClick={() => choose({ kind: 'connection', id: item.id })}>
      <Network size={14} /><span>{item.label}</span><small>{item.domain.toUpperCase()}</small></button>)}
  </div>;
}

export function CableTable({ study, selection, choose, openC1 }: PanelProps & { openC1?:(asset:string)=>void }) {
  const connection = linkedConnection(study, selection);
  return <div className="panel-scroll">
    <table className="data-table">
      <thead><tr><th>Cáp</th><th>Chiều dài</th><th>Điện trở</th><th>Sụt áp</th><th>Tổn hao</th></tr></thead>
      <tbody>{study.routes.map((route) => <tr key={route.id} className={connection?.id === route.connectionId ? 'selected' : ''}>
        <th scope="row"><button type="button" className="table-button" onClick={() => choose({ kind: 'route', id: route.id })}><Cable size={14} /> {route.label}</button></th>
        <td>{number(route.lengthM)} m</td><td>{number(route.resistanceOhm, 1000)} mΩ</td><td>{number(route.voltageDropV)} V</td><td>{number(route.lossW)} W
          {route.id==='dc-route-01'&&openC1&&<button className="button" onClick={()=>openC1(route.id)}>Sửa tuyến trên bản C1 →</button>}</td>
      </tr>)}</tbody>
    </table>
    {!study.routes.length && <p className="empty-copy">Phiên bản này chưa có tuyến cáp.</p>}
  </div>;
}

const issueStatus = { fail: 'Không đạt', insufficient: 'Chưa đủ cơ sở', pass: 'Đạt' };
const severityIcon = { error: AlertCircle, warning: AlertTriangle, info: Info };

export function Problems({ study, selection, choose, proposed, previewing, onMechanicalFocus, onCadFocus, readOnly }: PanelProps & {
  proposed: boolean; previewing: boolean; onMechanicalFocus?: (issue: Issue) => void; onCadFocus?: () => void; readOnly?: boolean;
}) {
  const [filter, setFilter] = useState<'all' | 'error' | 'warning' | 'info'>('all');
  const [sourceError, setSourceError] = useState('');
  const visible = study.issues.filter((item) => filter === 'all' || item.severity === filter);
  const connection = linkedConnection(study, selection);

  async function openRegulation({ dossierId, sourceId }: RegulationReference) {
    setSourceError('');
    try { await request('open_research_source', { dossierId, sourceId }); }
    catch (failure) { setSourceError(errorMessage(failure)); }
  }

  return <div className="panel-scroll problems">
    <ElectricalRules rules={study.electricalRules} />
    <div className="problems-toolbar">
      <span className="issues-total"><AlertCircle size={15} /> {study.issues.length} mục</span>
      {previewing ? <span className="tag" role="status">ĐANG KIỂM · KẾT QUẢ ĐÃ LƯU</span> : proposed && <span className="tag preview">XEM TRƯỚC</span>}
      <label>Mức độ <select value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}>
        <option value="all">Tất cả</option><option value="error">Lỗi</option><option value="warning">Cảnh báo</option><option value="info">Thông tin</option>
      </select></label>
    </div>
    {sourceError && <p className="problem-source-error" role="alert">{sourceError}</p>}
    {visible.map((issue) => {
      const Icon = severityIcon[issue.severity];
      const target = entitySelection(study, issue.portId ?? issue.entityId) ?? entitySelection(study, issue.entityId);
      const active = selection?.id === target?.id || connection?.id === issue.entityId;
      const regulation = issue.regulation;
      const cad = issue.cad;
      const mechanical = issue.mechanical;
      return <div className="problem-record" key={issue.id}>
        <button type="button" className={'issue-row ' + issue.severity + (active ? ' selected' : '')} disabled={readOnly} onClick={() => {
          if (target) choose(target);
          if (issue.mechanical) onMechanicalFocus?.(issue);
          if (issue.cad) onCadFocus?.();
        }}>
          <Icon size={17} /><span><strong>{issue.message}</strong><small>{issue.ruleId} · {issue.entityId} · {issue.source}</small></span>
          <span className="issue-verdict"><strong>{issueStatus[issue.verdict]}</strong><small>{issue.revisionId}</small></span>
        </button>
        {cad && <div className="problem-regulation">
          <span>Thể tích giao {number(cad.volumeM3, 1000)} L</span>
          <button className="button quiet" type="button" disabled={readOnly} onClick={() => {
            const obstacle = entitySelection(study, cad.obstacleId);
            if (obstacle) choose(obstacle);
            onCadFocus?.();
          }}>{study.parts.find((part) => part.id === cad.obstacleId)?.label ?? cad.obstacleId}</button>
        </div>}
        {mechanical && (mechanical.obstacleIds.length > 0 || mechanical.geometry || mechanical.contact || mechanical.overlapM3 != null) && <div className="problem-regulation problem-mechanical">
          <span>{[
            geometryLabel(mechanical.geometry),
            mechanical.contact && `Tiếp xúc đầu tiên · đoạn ${mechanical.contact.segmentIndex + 1} · ${number(mechanical.contact.fraction * 100)}%`,
            mechanical.overlapM3 != null && mechanical.overlapM3 > 0 && `Thể tích giao ${number(mechanical.overlapM3, 1000)} L`,
            !!mechanical.obstacleIds.length && 'Vật cản',
          ].filter(Boolean).join(' · ')}</span>
          {mechanical.obstacleIds.map((id) => <button className="button quiet" type="button" key={id} disabled={readOnly} onClick={() => {
            const obstacle = entitySelection(study, id);
            if (obstacle) choose(obstacle);
            onMechanicalFocus?.(issue);
          }}>{study.parts.find((part) => part.id === id)?.label ?? id}</button>)}
        </div>}
        {regulation && <div className="problem-regulation">
          <div><strong>{regulation.clause}</strong> · {regulation.sourceTitle}
            {regulation.authority && <> · {regulation.authority}</>}
            {regulation.sourcePage != null && <> · trang {regulation.sourcePage}</>}
            <small>Hồ sơ v{regulation.dossierVersion} · Phép kiểm v{regulation.ruleVersion}</small>
          </div>
          <button className="button quiet" type="button" title={regulation.sourceUrl}
            aria-label={`Mở nguồn ${regulation.clause} · ${regulation.sourceTitle}`} onClick={() => { void openRegulation(regulation); }}>
            <ExternalLink size={12} /> Mở nguồn
          </button>
        </div>}
      </div>;
    })}
    {!visible.length && <p className="empty-copy">Không có mục nào trong bộ lọc này.</p>}
  </div>;
}

export function Standards({ records, loading, error, refresh }: { records: Standard[]; loading: boolean; error: string; refresh: () => void }) {
  return <div className="panel-scroll standards">
    <div className="standards-heading"><ShieldCheck size={19} /><div><h2>Nguồn yêu cầu</h2><p>Phạm vi tham chiếu và bằng chứng cần đối chiếu theo dự án.</p></div></div>
    {loading && <p className="empty-copy" role="status">Đang tải nguồn yêu cầu…</p>}
    {error && <div className="empty-copy" role="alert"><CircleHelp size={16} /> {error} <button className="button" type="button" onClick={refresh}>Tải lại</button></div>}
    {records.map((item) => <article className="standard-record" key={item.id}>
      <div><span className="tag">{item.category}</span><strong>{item.title}</strong></div>
      <p>{item.authority} · {item.edition}</p><p>{item.scope}</p>
      <p><FileCheck2 size={14} /> {item.evidence}</p>
      <code title={item.url}>{item.url}</code>
    </article>)}
    {!loading && !error && !records.length && <p className="empty-copy">Chưa có nguồn yêu cầu trong workspace.</p>}
  </div>;
}
