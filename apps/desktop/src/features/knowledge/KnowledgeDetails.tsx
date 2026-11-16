import { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, BookOpenText, X } from 'lucide-react';
import { errorMessage, request } from '../../desktop';
import type { KnowledgeDocument, KnowledgeNode, KnowledgeSnapshot } from './contracts';
import { kinds } from './graphView';

const statusText: Record<string, string> = {
  fixture: 'Dữ liệu fixture', reference: 'Tài liệu tham khảo', catalog: 'Thông tin danh mục',
  approved: 'Đã duyệt', applied: 'Đã áp dụng', rejected: 'Từ chối', reviewable: 'Chờ rà soát',
  active: 'Đang bật', suspended: 'Tạm dừng', available: 'Có thể bật', completed: 'Hoàn thành',
  failed: 'Thất bại', insufficient: 'Chưa đủ cơ sở', fail: 'Không đạt', pass: 'Đạt',
};
const measures: Record<string, [string, string]> = {
  lengthM: ['Chiều dài', 'm'], resistanceOhm: ['Điện trở', 'Ω'],
  voltageDropV: ['Sụt áp', 'V'], lossW: ['Tổn hao', 'W'],
};

export function KnowledgeDetails({ graph, node, select, openTarget, draft }: {
  graph: KnowledgeSnapshot; node: KnowledgeNode; select: (id: string) => void;
  openTarget: (target: NonNullable<KnowledgeNode['target']>) => void;
  draft?: boolean;
}) {
  const [document, setDocument] = useState<KnowledgeDocument>();
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!document) return;
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, [document]);
  async function action(open: () => Promise<void>) {
    setBusy(true);
    setNotice('');
    try { await open(); } catch (failure) { setNotice(errorMessage(failure)); } finally { setBusy(false); }
  }
  const byId = new Map(graph.nodes.map((item) => [item.id, item]));
  const links = graph.edges.filter(({ source, target }) => source === node.id || target === node.id);
  const facts: [string, string | null | undefined][] = [
    ['Trạng thái', node.status && (statusText[node.status] || node.status)],
    ['Ấn bản', node.edition], ['Cơ quan', node.authority], ['Điều khoản', node.clause],
    ['Trang nguồn', node.page == null ? undefined : String(node.page)],
    ['Cần bằng chứng', node.evidence], ['Nguồn dữ liệu', node.provenance], ['SHA-256', node.sha256],
    ['Tọa độ X/Y/Z', node.coordinates && node.coordinates.join(' × ') + ' m'],
    ['Kích thước', node.size && node.size.join(' × ') + ' m'], ['Mã BOM', node.partCode], ['Vật liệu', node.material],
    ...Object.entries(node.measurements ?? {}).map(([name, value]): [string, string] => {
      const [label, unit] = measures[name] ?? [name, ''];
      return [label, value.toLocaleString('vi', { maximumSignificantDigits: 8 }) + ' ' + unit];
    }),
  ];
  return <aside className="knowledge-details" aria-label="Chi tiết nút">
    <small style={{ color: kinds[node.kind][1] }}>{kinds[node.kind][0]}</small>
    <h3>{node.label}</h3>
    {node.detail && <p>{node.detail}</p>}
    <dl>{facts.filter(([, value]) => value).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    <div className="knowledge-actions">
      {node.target && node.target.type !== 'source' && <button className="button" type="button" onClick={() => openTarget(node.target!)}>
        <ArrowUpRight size={14} />Mở trong Studio</button>}
      {draft && node.url?.startsWith('https://') && <a className="button" href={node.url} target="_blank" rel="noreferrer">
        <ArrowUpRight size={14} />Mở nguồn</a>}
      {!draft && node.url && <button className="button" type="button" disabled={busy}
        onClick={() => void action(() => request('open_knowledge_source', { nodeId: node.id }))}><ArrowUpRight size={14} />Mở nguồn</button>}
      {node.kind === 'document' && node.provenance && <button className="button" type="button" disabled={busy}
        onClick={() => void action(async () => setDocument(await request('get_knowledge_document', { nodeId: node.id })))}>
        <BookOpenText size={14} />Đọc tài liệu</button>}
    </div>
    {notice && <p role="alert">{notice}</p>}
    <h4>Liên kết <span>{links.length}</span></h4>
    <ul>{links.map((edge) => {
      const other = byId.get(edge.source === node.id ? edge.target : edge.source);
      if (!other) return null;
      return <li key={edge.id}><button type="button" onClick={() => select(other.id)}>
        <span>{other.label}</span><small>{edge.source === node.id ? '→ ' : '← '}{edge.label}</small>
      </button></li>;
    })}</ul>
    {document && <dialog ref={dialogRef} className="bess-knowledge-document" onClose={() => setDocument(undefined)}>
      <header><h3>{node.label}</h3><button type="button" className="icon-button" onClick={() => setDocument(undefined)} aria-label="Đóng tài liệu"><X size={17} /></button></header>
      <pre>{document.text}</pre>
      {document.truncated && <p>Đang hiển thị 24.000 ký tự đầu.</p>}
    </dialog>}
  </aside>;
}
