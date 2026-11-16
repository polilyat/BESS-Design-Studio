import { useState } from 'react';
import { number } from '../../desktop';
import { SimulationResult } from '../simulation';
import type { CabinetControl, PackCooling, PackPipeline, PackRun } from './contracts';

const statusLabels: Record<string, string> = {
  pending: 'Chờ', queued: 'Đã xếp hàng', running: 'Đang chạy', completed: 'Hoàn tất',
  passed: 'Đạt', pass: 'Đạt', failed: 'Có lỗi', error: 'Có lỗi', blocked: 'Thiếu đầu vào',
  insufficient: 'Chưa đủ cơ sở', skipped: 'Đã bỏ qua', cancelled: 'Đã dừng', stale: 'Cần chạy lại',
  waiting: 'Chờ dữ liệu', awaiting_input: 'Chờ trả lời',
};

export function PowerStackProgress({ pipeline }: { pipeline?: PackPipeline }) {
  if (!pipeline?.steps.length) return null;
  return <section className="module-card pack-progress" aria-label="Tiến độ thiết kế">
    <h3>Tiến độ thiết kế</h3>
    <ul>{pipeline.steps.map(({ id, label, status }) => <li key={id}>
      <span>{label}</span><span className={'module-status ' + status}>{statusLabels[status] ?? status}</span>
    </li>)}</ul>
  </section>;
}

export function PowerStackControl({ control }: { control: CabinetControl }) {
  return <section className="module-card pack-controls" aria-label="Điều phối EMS toàn tủ">
    <h3>Điều phối EMS toàn tủ</h3>
    <ul className="simulation-checks">{control.checks.map(({ id, label, status, detail }) =>
      <li key={id} data-status={status}><span className="tag">{statusLabels[status] ?? status}</span>
        <span><strong>{label}</strong><small>{detail}</small></span></li>)}</ul>
    {!!control.scenarios?.length && <table className="data-table">
      <thead><tr><th>Ca kiểm</th><th>Yêu cầu (kW)</th><th>Thực hiện (kW)</th><th>Pack giới hạn</th><th>Kết quả</th></tr></thead>
      <tbody>{control.scenarios.map(({ id, requestW, appliedW, limitingPackId, status }) => <tr key={id}>
        <th>{id === 'charge' ? 'Sạc' : id === 'discharge' ? 'Xả' : `Lỗi ${limitingPackId}`}</th>
        <td>{number(requestW, .001)}</td><td>{number(appliedW, .001)}</td>
        <td>{limitingPackId}</td><td>{statusLabels[status] ?? status}</td>
      </tr>)}</tbody>
    </table>}
  </section>;
}

export function PowerStackResults({ runs, revisionId, draftHash, stale, cht }: {
  runs: PackRun[]; revisionId: string; draftHash?: string | null; stale: boolean; cht?: PackCooling | null;
}) {
  const [selected, setSelected] = useState('');
  const current = runs.find(({ id }) => id === selected) ?? runs.find(({ status }) => status === 'completed') ?? runs[0];
  if (!current) return <p className="module-empty-result">Chưa có kết quả điện–nhiệt cho từng pack.</p>;
  const result = current.result;
  const thermal = result?.heatExchange;
  const thermalSeries = thermal?.parts.map((part) => ({ id: part.partId, label: part.partId, xUnit: 's', yUnit: '°C',
    points: thermal.timeS.map((time, index): [number, number] => [time, part.temperatureC[index]]) }));
  const simscape = result && thermalSeries ? { ...result, series: [...result.series, ...thermalSeries] } : result;
  return <section className="powerstack-results" aria-label="Mô phỏng từng pack">
    <div className="pack-results-toolbar">
      <label>Pack <select aria-label="Pack mô phỏng" value={current.id} onChange={(event) => setSelected(event.currentTarget.value)}>
        {runs.map((run) => <option key={run.id} value={run.id}>
          {run.packId} · {statusLabels[run.status] ?? run.status}
        </option>)}
      </select></label>
      <span className={'module-status ' + (stale ? 'stale' : current.status)} role="status">
        {stale ? 'Cần chạy lại trên revision hiện hành.' : statusLabels[current.status] ?? current.status}
      </span>
    </div>
    {current.error && <p className="module-error" role="alert">{current.error}</p>}
    {simscape && <>
      {simscape.valueBasis && <p className="subtle">{simscape.valueBasis}</p>}
      <SimulationResult key={current.id} result={simscape} runId={current.id} revisionId={revisionId}
        inputSha256={current.inputSha256} draftHash={draftHash} charts="summary" />
      {!!simscape.controls?.scenarios?.length && <details open className="pack-controls">
        <summary>Kiểm tra BMU/BMS và giới hạn EMS</summary>
        <table className="data-table">
          <thead><tr><th>Ca kiểm</th><th>Giới hạn xả / sạc (A)</th><th>Dòng lệnh (A)</th><th>Khóa</th><th>Cell cân bằng</th></tr></thead>
          <tbody>{simscape.controls.scenarios.map((scenario, index) => {
            const [discharge, charge, command, locked, balancing] = simscape.controls?.scans?.[index] ?? [];
            return <tr key={scenario}>
              <th>{scenario}</th><td>{number(discharge)} / {number(charge)}</td><td>{number(command)}</td>
              <td>{locked === undefined ? '—' : locked ? 'Có' : 'Không'}</td><td>{number(balancing)}</td>
            </tr>;
          })}</tbody>
        </table>
      </details>}
    </>}
    {cht?.packId === current.packId && <details open className="pack-controls">
      <summary>Làm mát cold plate · OpenFOAM</summary>
      <dl className="module-cooling-metrics">
        <div><dt>Nhiệt độ chất rắn cao nhất</dt><dd>{number(cht.peakSolidTemperatureC)} °C</dd></div>
        <div><dt>Chênh áp</dt><dd>{number(cht.pressureDropPa)} Pa</dd></div>
        <div><dt>Sai số khối lượng</dt><dd>{number(cht.massResidualFraction, 100)}%</dd></div>
        <div><dt>Sai số năng lượng</dt><dd>{number(cht.energyResidualFraction, 100)}%</dd></div>
      </dl>
      <ul className="module-cooling-checks">{cht.checks?.map(({ id, label, status, detail }) =>
        <li key={id}>{statusLabels[status] ?? status} · {label ? `${label} · ` : ''}{detail}</li>)}</ul>
    </details>}
  </section>;
}
