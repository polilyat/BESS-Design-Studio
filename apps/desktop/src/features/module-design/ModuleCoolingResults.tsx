import { useEffect, useRef, useState } from 'react';
import { errorMessage, number, request, type CadResult, type Snapshot } from '../../desktop';
import { ContainerScene } from '../scene';
import type { ModuleCoolingRun } from './contracts';

const verdict = { pass: 'Đạt', fail: 'Không đạt', insufficient: 'Chưa đủ cơ sở' };
const models: Record<string, string> = {
  'cell-box-convection': 'Gió qua bao hộp của cell',
  'ideal-heated-wall': 'Kênh nước với mặt gia nhiệt lý tưởng',
  'cad-air-convection': 'OpenFOAM · Đối lưu gió trên bề mặt CAD',
};

export function ModuleCoolingResults({ projectId, workflowId, runs, runId, stale, draft, revisionId, theme }: {
  projectId: string; workflowId: string; runs?: ModuleCoolingRun[]; runId?: string; stale?: boolean;
  draft?: Snapshot; revisionId: string; theme: 'graphite' | 'daylight';
}) {
  const [selected, setSelected] = useState('');
  const [fetched, setFetched] = useState<ModuleCoolingRun>();
  const [error, setError] = useState('');
  const [showField, setShowField] = useState(false);
  const [retry, setRetry] = useState(0);
  const [published, setPublished] = useState<Snapshot>();
  const [cad, setCad] = useState<CadResult>();
  const thermalViewport = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setSelected(runId ?? '');
    if (runId) setShowField(true);
  }, [runId]);
  const selectedId = selected || runs?.[0]?.id;
  const recent = runs?.find(({ id }) => id === selectedId);
  const cached = fetched?.id === selectedId ? fetched : undefined;
  useEffect(() => {
    if (!selectedId || cached || (recent && !showField)) return;
    let active = true;
    void request('studio_get_cooling', { projectId, runId: selectedId }).then(
      (result) => {
        if (!active) return;
        if (result.workflowId !== workflowId) {
          setError('Kết quả thuộc hồ sơ thiết kế khác.');
        } else {
          setFetched(result);
          setError('');
        }
      },
      (failure) => { if (active) setError(errorMessage(failure)); },
    );
    return () => { active = false; };
  }, [projectId, workflowId, selectedId, recent?.id, cached?.id, showField, retry]);
  const shown = cached ?? recent;
  const result = shown?.result;
  const useCad = result?.thermalModel === 'cad-air-convection';
  useEffect(() => {
    if (!showField || draft) return;
    let active = true;
    void request('get_revision', { projectId, revisionId }).then(
      (value) => { if (active && value.revisionId === revisionId) setPublished(value); },
      (failure) => { if (active) setError(errorMessage(failure)); },
    );
    return () => { active = false; };
  }, [draft, showField, projectId, revisionId, retry]);
  useEffect(() => {
    if (!showField || !useCad) return;
    let active = true;
    void request('get_cad', { projectId, workflowId, expectedRevisionId: revisionId }).then(
      (value) => { if (active && value.revisionId === revisionId) setCad(value); },
      (failure) => { if (active) setError(errorMessage(failure)); },
    );
    return () => { active = false; };
  }, [projectId, workflowId, revisionId, showField, useCad, retry]);
  const study = draft ?? (published?.revisionId === revisionId ? published : undefined);
  const bounds = result?.geometry?.boundsM;
  const span = bounds ? Math.max(...bounds[1].map((value, a) => value - bounds[0][a])) * 1.5 : 0.2;
  const sampledTemperatures = result?.fieldSamples?.map(({ temperatureC }) => temperatureC) ?? [];
  const fieldVisible = showField && !!cached && !!study && (!useCad || !!cad) && sampledTemperatures.length > 0;
  useEffect(() => {
    if (fieldVisible) thermalViewport.current?.scrollIntoView({ block: 'nearest' });
  }, [fieldVisible]);
  return <div className="module-cooling">
    {stale && result && <p className="module-status stale" role="status">Kết quả thuộc một thiết kế đã thay đổi. Hãy chạy lại trên bản hiện hành.</p>}
    <div className="module-cooling-toolbar">
      {selectedId && <label>Ca làm mát
        <select value={selectedId} onChange={(event) => { setSelected(event.target.value); setError(''); }}>
          {!recent && <option value={selectedId}>Lượt từ Chat</option>}
          {runs?.map((run) => <option key={run.id} value={run.id}>
            {run.result.fluid === 'air' ? 'Gió' : 'Nước'} · {number(run.result.inletVelocityMS)} m/s · {number(run.result.inletTemperatureC)} °C
          </option>)}
        </select>
      </label>}
      {result?.geometry && <button type="button" className="button" aria-expanded={showField}
        onClick={() => { setError(''); setShowField(!showField); }}>
        {showField ? 'Ẩn trường nhiệt 3D' : 'Xem trường nhiệt 3D'}
      </button>}
    </div>
    {error ? <div className="module-cooling-toolbar"><p role="alert" className="module-error">{error}</p>
      <button type="button" className="button" onClick={() => { setError(''); setRetry((value) => value + 1); }}>Thử lại</button></div>
      : !result ? <p role="status" className="module-empty-result">{selectedId ? 'Đang tải kết quả…' : 'Chưa có kết quả làm mát OpenFOAM.'}</p>
        : showField && (!cached || !study || (useCad && !cad)) && <p role="status">Đang tải trường nhiệt 3D…</p>}
    {result && <>
      <p className="subtle module-thermal-legend">{models[result.thermalModel] ?? result.thermalModel}</p>
      {result.checks.some((check) => check.status === 'fail') &&
        <p role="status" className="module-status stale">Kết quả sơ bộ. Có phép kiểm số chưa đạt.</p>}
      {showField && cached && study && (!useCad || cad) && (sampledTemperatures.length ? <>
          <div className="module-view" ref={thermalViewport}>
            <ContainerScene study={study} selection={null} choose={() => {}} proposed={false} theme={theme} provisional={null}
              label="Nhiệt độ chất lưu · 3D" modelSpan={span} cadResult={useCad ? cad : undefined}
              rectangularCells={result.thermalModel === 'cell-box-convection'}
              thermalPoints={result.fieldSamples} viewBounds={bounds} />
          </div>
          <p className="subtle module-thermal-legend">Điểm mẫu trên lưới · xanh {number(Math.min(...sampledTemperatures))} °C · đỏ {number(Math.max(...sampledTemperatures))} °C</p>
        </> : <p role="status">Ca này chưa có điểm mẫu để hiển thị trường nhiệt.</p>)}
      <dl className="module-cooling-metrics">
        <div><dt>Nhiệt độ cửa ra</dt><dd>{number(result.outletTemperatureC)} °C</dd></div>
        <div><dt>Nhiệt độ chất lưu cao nhất</dt><dd>{number(result.peakFluidTemperatureC)} °C</dd></div>
        <div><dt>Chênh áp</dt><dd>{number(result.pressureDropPa)} Pa</dd></div>
        <div><dt>Lưu lượng khối lượng cửa ra</dt><dd>{number(result.outletMassKgS * 1000)} g/s</dd></div>
        <div><dt>Tổng công suất nhiệt</dt><dd>{number(result.heatW)} W</dd></div>
      </dl>
      <details><summary>Kiểm tra mô phỏng</summary>
        <p>{result.meshCells} ô lưới</p>
        {useCad && <p>{result.geometry?.cadParts?.length} chi tiết từ CAD · {result.heatSource}</p>}
        <p>Sai số cân bằng khối lượng {number(result.massResidualFraction, 100)}% · năng lượng {number(result.energyResidualFraction, 100)}%</p>
        <ul className="module-cooling-checks">{result.checks.map((check) => <li key={check.id}>{verdict[check.status]} · {check.detail}</li>)}</ul>
        {useCad && <details><summary>Thông tin đối chiếu</summary>
          <dl className="module-input-summary">
            <div><dt>SHA-256 bản nháp</dt><dd><code>{result.draftHash}</code></dd></div>
            <div><dt>SHA-256 bề mặt CAD</dt><dd><code>{result.geometry?.cadSha256}</code></dd></div>
          </dl>
        </details>}
      </details>
    </>}
  </div>;
}
