import { ArrowUpRight, Check, CircleHelp, TriangleAlert } from 'lucide-react';
import { useState } from 'react';
import type { Part, Route, Selection } from '../../desktop';
import type { CadReview } from './contracts';

const filters = [
  { id: 'fail', label: 'Chưa đạt', Icon: TriangleAlert },
  { id: 'insufficient', label: 'Cần xác minh', Icon: CircleHelp },
  { id: 'pass', label: 'Đạt', Icon: Check },
] as const;

export function ConceptChecks({ checks, parts, routes, focus }: {
  checks: CadReview['checks']; parts?: Part[]; routes?: Route[]; focus: (selection: Selection) => void;
}) {
  const [filter, setFilter] = useState<typeof filters[number]['id']>();
  const stats = filters.map((item) => ({ ...item, count: checks.filter(({ status }) => status === item.id).length }));
  const active = filter ?? stats.find(({ count }) => count > 0)?.id ?? 'fail';
  const byId = new Map(parts?.map((part) => [part.id, part.label]));
  const routeLabels = new Map(routes?.map((route) => [route.id, route.label]));
  const visible = checks.filter(({ status }) => status === active);

  return <>
    <h2 className="concept-page-title">Kiểm tra thiết kế</h2>
    <div className="concept-check-filters" role="group" aria-label="Trạng thái kiểm tra">
      {stats.map(({ id, label, count, Icon }) => <button key={id} type="button" aria-pressed={active === id}
        data-status={id} onClick={() => setFilter(id)}><Icon size={16} /><strong>{count}</strong><span>{label}</span></button>)}
    </div>
    <div className="concept-check-list">
      {visible.map(({ id, label, detail, source, partIds, routeIds }) => <details key={id} open={active !== 'pass' || undefined}>
        <summary>{label}<span>{partIds.length > 0 ? `${partIds.length} chi tiết` : ''}</span></summary>
        <p>{detail}</p>
        {(partIds.length > 0 || !!routeIds?.length || source?.startsWith('https://')) && <div className="concept-check-links">
          {partIds.map((partId) => <button type="button" className="button quiet" key={partId}
            onClick={() => focus({ id: partId, kind: 'part' })}><ArrowUpRight size={13} />{byId.get(partId) ?? partId}</button>)}
          {routeIds?.map((routeId) => <button type="button" className="button quiet" key={routeId}
            onClick={() => focus({ id: routeId, kind: 'route' })}><ArrowUpRight size={13} />{routeLabels.get(routeId) ?? routeId}</button>)}
          {source?.startsWith('https://') && <a href={source} target="_blank" rel="noreferrer">Tài liệu nguồn</a>}
        </div>}
      </details>)}
      {!visible.length && <p className="module-empty-result">Không có mục trong nhóm này.</p>}
    </div>
  </>;
}
