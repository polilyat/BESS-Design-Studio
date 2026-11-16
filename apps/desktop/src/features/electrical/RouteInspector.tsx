import { ArrowUp, Check, CircleAlert, Crosshair, GitPullRequest, Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { linkedConnection, number, selectedPartId, type Connection, type Operation, type Point, type Port, type Route, type Selection, type Snapshot } from '../../desktop';

function EndpointEditor({ study, connection, previewConnection, busy, apply, preview, cancelPreview }: {
  study: Snapshot; connection: Connection; previewConnection?: Connection; busy: boolean;
  apply: (operation: Operation) => Promise<void>; preview: (operation: Operation) => void; cancelPreview: () => void;
}) {
  const [from, setFrom] = useState((previewConnection ?? connection).fromPortId ?? '');
  const [to, setTo] = useState((previewConnection ?? connection).toPortId ?? '');
  return <div className="inspector-section">
    <div className="section-title"><GitPullRequest size={15} /> Đầu nối điện</div>
    {(['from', 'to'] as const).map((end) => {
      const current = end === 'from' ? from : to;
      const initial = end === 'from' ? connection.fromPortId : connection.toPortId;
      const verified = end === 'from' ? previewConnection?.fromPortId : previewConnection?.toPortId;
      const operation = { kind: 'set_endpoint', connectionId: connection.id, end, portId: current || null } as const;
      return <div className="endpoint-row" key={end}>
        <label><span>{end === 'from' ? 'Đầu đi' : 'Đầu đến'}</span>
          <select value={current} disabled={busy} onChange={(event) => {
            const portId = event.target.value || null;
            if (end === 'from') { setFrom(portId ?? ''); setTo(connection.toPortId ?? ''); }
            else { setTo(portId ?? ''); setFrom(connection.fromPortId ?? ''); }
            if (portId === initial) cancelPreview();
            else preview({ ...operation, portId });
          }}>
            <option value="">Terminal hở</option>
            {study.ports.map((port) => <option value={port.id} key={port.id}>
              {study.parts.find((part) => part.id === port.partId)?.label ?? port.partId} · {port.label}
            </option>)}
          </select>
        </label>
        <button type="button" className="icon-button" aria-label={end === 'from' ? 'Lưu đầu đi' : 'Lưu đầu đến'} title="Lưu đầu nối" disabled={busy || current === (initial ?? '') || verified !== operation.portId}
          onClick={() => { void apply(operation); }}><Check size={15} /></button>
      </div>;
    })}
  </div>;
}

const toInputs = (points: Point[]) => points.map((point) => point.map(String));

function WaypointEditor({ route, start, finish, busy, preview, apply, cancelPreview, confirmedWaypoints }: {
  route: Route; start: Port; finish: Port; busy: boolean; preview: (operation: Operation) => void;
  apply: (operation: Operation) => Promise<void>; cancelPreview: () => void; confirmedWaypoints?: Point[];
}) {
  const [values, setValues] = useState(() => toInputs(confirmedWaypoints?.slice(1, -1) ?? (route.needsReroute ? [] : route.points.slice(1, -1))));
  const parse = (rows: string[][]) => rows.map((row) => row.map((cell) => cell.trim() === '' ? NaN : Number(cell.replace(',', '.'))) as Point);
  const points = parse(values);
  const valid = points.every((point) => point.every(Number.isFinite));
  const waypoints = [start.position, ...points, finish.position];
  const previewed = !!confirmedWaypoints && JSON.stringify(waypoints) === JSON.stringify(confirmedWaypoints);
  const change = (next: string[][]) => {
    setValues(next);
    const parsed = parse(next);
    if (parsed.every((point) => point.every(Number.isFinite))) preview({ kind: 'reroute', routeId: route.id, waypoints: [start.position, ...parsed, finish.position] });
    else cancelPreview();
  };
  const add = () => {
    const previous = points.at(-1) ?? start.position;
    if (previous.every(Number.isFinite)) change([...values, previous.map((coordinate, index) => String((coordinate + finish.position[index]) / 2))]);
  };
  const detour = () => {
    const elevated = (point: Point): Point => [point[0], point[1] + 0.5, point[2]];
    change(toInputs([elevated(start.position), elevated(finish.position)]));
  };
  return <div className="inspector-section">
    <div className="section-title"><Crosshair size={15} /> Điểm dẫn hướng <span className="subtle mono">m</span></div>
    <div className="anchor-line"><span className="anchor-dot" /> {start.label}<span className="mono">{start.position.map((value) => number(value)).join(' · ')}</span></div>
    {!!values.length && <div className="axis-labels" aria-hidden="true"><span>X</span><span>Y</span><span>Z</span><span /></div>}
    {values.map((row, index) => <div className="coordinate-row" key={index}>
      {row.map((value, axis) => <input key={axis} value={value} inputMode="decimal" disabled={busy}
        aria-label={`Điểm ${index + 1}, ${['X', 'Y', 'Z'][axis]}`}
        onChange={(event) => change(values.map((item, rowIndex) => rowIndex === index ? item.map((cell, axisIndex) => axisIndex === axis ? event.target.value : cell) : item))} />)}
      <button type="button" className="icon-button" disabled={busy} aria-label={`Xóa điểm ${index + 1}`} onClick={() => change(values.filter((_, rowIndex) => rowIndex !== index))}><Trash2 size={14} /></button>
    </div>)}
    <div className="anchor-line"><span className="anchor-dot" /> {finish.label}<span className="mono">{finish.position.map((value) => number(value)).join(' · ')}</span></div>
    <div className="button-row">
      <button type="button" className="button quiet" disabled={busy || !valid} onClick={add}><Plus size={14} /> Thêm điểm</button>
      <button type="button" className="button quiet" disabled={busy} onClick={detour}><ArrowUp size={14} /> Nâng tuyến 0,5 m</button>
    </div>
    {!valid && <p className="inline-message" role="alert">Nhập tọa độ hữu hạn cho cả ba trục.</p>}
    <div className="button-row actions">
      <button type="button" className="button" disabled={busy || !valid} onClick={() => preview({ kind: 'reroute', routeId: route.id, waypoints })}>Xem trước</button>
      <button type="button" className="button primary" disabled={busy || !valid || !previewed} onClick={() => { void apply({ kind: 'reroute', routeId: route.id, waypoints }); }}><Check size={14} /> Áp dụng</button>
    </div>
  </div>;
}

export function RouteInspector({ study, candidate, selection, busy, preview, apply, cancelPreview, previewing, validated }: {
  study: Snapshot; candidate: Snapshot | null; selection: Selection | null; busy: boolean;
  preview: (operation: Operation) => void; apply: (operation: Operation) => Promise<void>; cancelPreview: () => void; previewing: boolean; validated: Operation | null;
}) {
  const connection = linkedConnection(study, selection);
  const route = selection?.kind === 'route'
    ? study.routes.find((item) => item.id === selection.id)
    : study.routes.find((item) => item.connectionId === connection?.id);
  const calculated = candidate?.routes.find((item) => item.id === route?.id);
  const proposedConnection = validated?.kind === 'set_endpoint' ? candidate?.connections.find((item) => item.id === connection?.id) : undefined;
  const part = study.parts.find((item) => item.id === selectedPartId(study, selection));
  const port = selection?.kind === 'port' ? study.ports.find((item) => item.id === selection.id) : undefined;
  const start = study.ports.find((item) => item.id === connection?.fromPortId);
  const finish = study.ports.find((item) => item.id === connection?.toPortId);
  const shown = calculated ?? route;
  return <div className="panel-scroll inspector">
    <div className="inspector-heading"><div className="eyebrow">ĐỐI TƯỢNG ĐANG CHỌN</div><h2>{route?.label ?? connection?.label ?? port?.label ?? part?.label ?? 'Chi tiết thiết kế'}</h2>
      {selection && <span className="mono subtle">{selection.id}</span>}
    </div>
    {!selection && <p className="empty-copy">Chọn một dây trên sơ đồ, trong bảng cáp hoặc ở chế độ 3D để xem thông số và chỉnh tuyến.</p>}
    {shown && <div className="inspector-section">
      <div className="section-title">Thông số điện {previewing ? <span className="tag">ĐANG KIỂM</span> : calculated && <span className="tag preview">XEM TRƯỚC</span>}</div>
      {route?.needsReroute && !calculated && <p className="inline-message"><CircleAlert size={14} /> Tuyến cũ không còn hiệu lực.</p>}
      <dl className="metrics">
        <div><dt>Chiều dài</dt><dd>{number(shown.lengthM)} <small>m</small></dd></div>
        <div><dt>Điện trở</dt><dd>{number(shown.resistanceOhm, 1000)} <small>mΩ</small></dd></div>
        <div><dt>Sụt áp</dt><dd>{number(shown.voltageDropV)} <small>V</small></dd></div>
        <div><dt>Tổn hao</dt><dd>{number(shown.lossW)} <small>W</small></dd></div>
      </dl>
    </div>}
    {route && start && finish && <WaypointEditor key={study.revisionId + ':' + route.id} route={route} start={start} finish={finish} busy={busy}
      confirmedWaypoints={validated?.kind === 'reroute' && validated.routeId === route.id ? validated.waypoints : undefined}
      preview={preview} cancelPreview={cancelPreview} apply={apply} />}
    {route && (!start || !finish) && <p className="inline-message"><CircleAlert size={14} /> Nối đủ hai terminal trước khi sửa tuyến.</p>}
    {connection && <EndpointEditor key={study.revisionId + ':' + connection.id} study={study} connection={connection} previewConnection={proposedConnection}
      busy={busy} apply={apply} preview={preview} cancelPreview={cancelPreview} />}
    {part && <div className="inspector-section"><div className="section-title">Hình học concept</div><dl className="compact-list">
      <div><dt>Vị trí (m)</dt><dd>{part.position.map((value) => number(value)).join(' · ')}</dd></div>
      <div><dt>Kích thước (m)</dt><dd>{part.size.map((value) => number(value)).join(' × ')}</dd></div>
      {port && <div><dt>Miền / cực</dt><dd>{port.domain} / {port.polarity}</dd></div>}
    </dl></div>}
  </div>;
}
