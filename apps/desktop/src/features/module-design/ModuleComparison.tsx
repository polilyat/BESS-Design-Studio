import { useEffect, useState } from 'react';
import { errorMessage, number, request } from '../../desktop';
import type { ModuleCoolingRun, ModuleWorkflow } from './contracts';

const conditions = ['caseId', 'currentA', 'durationS', 'initialSoc', 'ambientK'] as const;
const heatSourceKind = (source: string) => source.replace(/, SHA-256 [0-9a-f]{64}$/, '');
const sameCooling = (a: ModuleCoolingRun['result'], b: ModuleCoolingRun['result']) =>
  a.case === b.case && a.fluid === b.fluid && a.thermalModel === b.thermalModel && heatSourceKind(a.heatSource) === heatSourceKind(b.heatSource) &&
  a.inletVelocityMS === b.inletVelocityMS && a.inletTemperatureC === b.inletTemperatureC && Math.abs(a.heatW - b.heatW) < 1e-6;
const final = (x: ModuleWorkflow, id: string) => x.result?.series.find((s) => s.id === id)?.points.at(-1)?.[1];
const peakCell = (x: ModuleWorkflow) => {
  const values = x.result?.series.filter((s) => s.yUnit === '°C').flatMap((s) => s.points.map((p) => p[1])) ?? [];
  return values.length ? Math.max(...values) : undefined;
};

export function ModuleComparison({ projectId, baselineId, current, openPrevious }: {
  projectId: string; baselineId: string; current: ModuleWorkflow; openPrevious: () => void;
}) {
  const [previous, setPrevious] = useState<ModuleWorkflow>();
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    void request('studio_get_module', { projectId, workflowId: baselineId }).then(({ workflow }) => {
      if (active && workflow?.id === baselineId) setPrevious(workflow);
    }, (failure) => { if (active) setError(errorMessage(failure)); });
    return () => { active = false; };
  }, [projectId, baselineId]);
  if (!previous) return <p role={error ? 'alert' : 'status'}>{error || 'Đang tải bản thiết kế trước…'}</p>;
  const newCase = current.simulationConditions;
  const oldCase = previous.simulationConditions;
  const sameCase = newCase && oldCase && conditions.every((key) => newCase[key] === oldCase[key]);
  const cooling = current.coolingRuns?.flatMap(({ result: next }) => {
    const old = previous.coolingRuns?.find(({ result }) => sameCooling(next, result))?.result;
    return old ? [{ old, next }] : [];
  })[0];
  const metrics: [string, number | undefined, number | undefined, string][] = [];
  if (sameCase && current.result && previous.result) metrics.push(
    ['Điện áp cuối · Simscape', final(previous, 'module-voltage'), final(current, 'module-voltage'), 'V'],
    ['Nhiệt độ cell cao nhất · Simscape', peakCell(previous), peakCell(current), '°C'],
  );
  if (cooling) metrics.push(
    ['Nhiệt độ cửa ra · OpenFOAM', cooling.old.outletTemperatureC, cooling.next.outletTemperatureC, '°C'],
    ['Nhiệt độ chất lưu cao nhất · OpenFOAM', cooling.old.peakFluidTemperatureC, cooling.next.peakFluidTemperatureC, '°C'],
    ['Chênh áp · OpenFOAM', cooling.old.pressureDropPa, cooling.next.pressureDropPa, 'Pa'],
  );
  const preliminary = [current.result, previous.result, cooling?.old, cooling?.next].some((result) =>
    result?.checks.some(({ status }) => status === 'fail'));
  const value = (n: number, unit: string) => `${number(n)} ${unit}`;
  return <section className="module-comparison" aria-label="So sánh với bản trước">
    <div className="module-cooling-toolbar"><strong>So sánh với bản trước</strong>
      <button type="button" className="button" onClick={openPrevious}>Mở bản trước</button></div>
    {metrics.length > 0 && <table><thead><tr><th scope="col">Chỉ số</th><th scope="col">Bản trước</th>
      <th scope="col">Bản hiện hành</th><th scope="col">Chênh lệch</th></tr></thead>
      <tbody>{metrics.map(([label, old, next, unit]) => old != null && next != null && <tr key={label}>
        <th scope="row">{label}</th><td>{value(old, unit)}</td><td>{value(next, unit)}</td>
        <td>{next - old >= 0.000005 ? '+' : ''}{value(Math.abs(next - old) < 0.000005 ? 0 : next - old, unit)}</td>
      </tr>)}</tbody></table>}
    {!sameCase && <p className="subtle">Chưa có ca Simscape cùng điều kiện để so sánh.</p>}
    {cooling ? <p className="subtle">OpenFOAM: {value(cooling.next.inletVelocityMS, 'm/s')} · {value(cooling.next.inletTemperatureC, '°C')} · {value(cooling.next.heatW, 'W')}.
      Lưới: {number(cooling.old.meshCells)} → {number(cooling.next.meshCells)} ô.</p>
      : <p className="subtle">Chưa có ca OpenFOAM cùng điều kiện để so sánh.</p>}
    {preliminary && <p className="module-status stale">So sánh sơ bộ: có phép kiểm số chưa đạt.</p>}
    {metrics.length > 0 && <p className="subtle">Simscape dùng busbar lý tưởng. Chênh lệch CFD cần được đối chiếu với lưới và số đo độc lập.</p>}
  </section>;
}
