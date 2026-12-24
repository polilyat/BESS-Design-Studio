import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Download, Play, RefreshCw, Square } from 'lucide-react';
import { SimulationResult } from './SimulationResult';
import type { JobExportFormat, SolverCase, SolverJob, SolverJobCall } from './solverJobContracts';
import './simulations.css';

const cases: Record<SolverCase, string> = {
  illustrative: 'Dữ liệu minh họa · hai cell',
  simscape: 'Simscape · mạng nhiệt ba cell',
  openfoam: 'OpenFOAM · dòng Poiseuille',
  'scipy-thermal': 'SciPy · truyền nhiệt khối hộp',
  'scipy-structural': 'SciPy · biến dạng khối hộp',
  'scipy-3cell': 'SciPy · mạng nhiệt ba cell',
  'scipy-coldplate': 'SciPy · tấm làm mát',
  'scipy-64s1p': 'SciPy · mô-đun 64S1P',
  'ngspice-3s2p': 'ngspice · mạch 3S2P',
  'ngspice-4s2p': 'ngspice · mạch 4S2P',
  'pybamm-2s1p': 'PyBaMM · hai cell 2S1P',
  'ngspice-openfoam': 'ngspice → OpenFOAM · tải nhiệt 3S2P',
  import: 'Nhập kết quả JSON',
};
const states = { queued: 'Đang chờ', running: 'Đang chạy', succeeded: 'Có kết quả', failed: 'Lỗi', cancelled: 'Đã hủy' };
const sourceLabel = {
  synthetic: 'Dữ liệu minh họa · chưa chạy solver',
  calculated: 'Ca kiểm solver tham chiếu',
  imported: 'Kết quả nhập · nguồn do người nhập khai báo',
};
const active = (job?: SolverJob) => job?.state === 'queued' || job?.state === 'running';
const message = (error: unknown) => error instanceof Error ? error.message
  : typeof error === 'object' && error && 'message' in error ? String(error.message) : String(error);

async function digest(value: string) {
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value)));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

export function SolverJobsPanel({ call, designRevision, cadRevision, editable, projectId }: {
  call: SolverJobCall; designRevision: number; cadRevision: number; editable: boolean; projectId: string;
}) {
  const [runs, setRuns] = useState<SolverJob[]>([]);
  const [selectedId, select] = useState('');
  const [caseId, setCase] = useState<SolverCase>('illustrative');
  const [timeoutSeconds, setTimeoutSeconds] = useState(120);
  const [file, setFile] = useState<File>();
  const [sourceLocator, setSource] = useState('');
  const [measurementBoundary, setBoundary] = useState('');
  const [timeBasis, setTimeBasis] = useState('');
  const [coverage, setCoverage] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [refresh, reload] = useState(0);
  const pending = useRef(false);
  const lastRequest = useRef({ input: '', id: '' });
  const polling = runs.some(active);
  const job = runs.find(run => run.runId === selectedId) ?? runs[0];

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const list = await call('list_solver_jobs', {});
        if (!live) return;
        setRuns(list.filter(run => run.projectId === projectId));
        setLoaded(true);
        if (list.some(active)) timer = setTimeout(read, 600);
      } catch (error) {
        if (live) setProblem(message(error));
      }
    }
    void read();
    return () => { live = false; clearTimeout(timer); };
  }, [call, projectId, designRevision, cadRevision, refresh]);

  async function perform(action: () => Promise<void>) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setProblem('');
    try { await action(); }
    catch (error) { setProblem(message(error)); }
    finally { pending.current = false; setBusy(false); }
  }

  function accept(run: SolverJob) {
    if (run.projectId !== projectId) throw Error('Lượt tính thuộc một dự án khác.');
    setRuns(previous => [run, ...previous.filter(item => item.runId !== run.runId)]);
    select(run.runId);
    lastRequest.current = { input: '', id: '' };
    reload(value => value + 1);
  }

  function requestId(input: unknown) {
    const serialized = JSON.stringify(input);
    if (lastRequest.current.input !== serialized) lastRequest.current = { input: serialized, id: crypto.randomUUID() };
    return lastRequest.current.id;
  }

  function start(event: FormEvent) {
    event.preventDefault();
    void perform(async () => {
      const request = { caseId, designRevision, cadRevision, timeoutSeconds };
      if (caseId === 'import') {
        if (!file || file.size > 1_600_000) throw Error('Chọn một tệp kết quả UTF-8 tối đa 1,6 MB.');
        const resultJson = await file.text();
        if (resultJson.length > 400_000) throw Error('Tệp kết quả vượt 400.000 ký tự.');
        const resultSha256 = await digest(resultJson);
        const imported = { schemaVersion: 1 as const, sourceLocator, measurementBoundary, timeBasis, coverage, resultSha256, resultJson };
        accept(await call('start_solver_job', { ...request, imported, requestId: requestId([request, resultSha256, sourceLocator, measurementBoundary, timeBasis, coverage]) }));
      } else {
        accept(await call('start_solver_job', { ...request, requestId: requestId(request) }));
      }
    });
  }

  function download(runId: string, format: JobExportFormat) {
    void perform(async () => {
      const file = await call('export_solver_job', { runId, format });
      if (await digest(file.content) !== file.sha256) throw Error('SHA-256 của dữ liệu tải về không khớp.');
      const url = URL.createObjectURL(new Blob([file.content], { type: format === 'csv' ? 'text/csv' : 'application/json' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = file.filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  return <section className="solver-jobs simulation-panel" aria-label="Lượt tính điện và nhiệt">
    <div className="simulation-intro"><div><h2>Lượt tính và dữ liệu nhập</h2>
      <p>Thiết kế {designRevision} · CAD {cadRevision} · Ca tham chiếu độc lập với hình học công trình.</p></div>
      <button className="button" onClick={() => reload(value => value + 1)} type="button"><RefreshCw size={14} /> Làm mới</button>
    </div>
    <form className="solver-job-form" onSubmit={start}>
      <label>Ca tính<select value={caseId} onChange={event => setCase(event.target.value as SolverCase)}>
        {Object.entries(cases).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select></label>
      <label>Thời gian chờ (s)<input required type="number" value={timeoutSeconds} min="1" max="240"
        onChange={event => setTimeoutSeconds(event.target.valueAsNumber)} /></label>
      {caseId === 'import' && <fieldset className="solver-job-import">
        <legend>Nguồn kết quả</legend>
        <p>Chọn JSON kết quả theo định dạng Studio. Có thể xuất JSON dữ liệu từ một lượt đã có.</p>
        <label>Tệp kết quả<input required type="file" accept=".json,application/json" onChange={event => setFile(event.target.files?.[0])} /></label>
        <label>Tài liệu hoặc đường dẫn nguồn<input required value={sourceLocator} maxLength={500} onChange={event => setSource(event.target.value)} /></label>
        <label>Đối tượng và ranh giới đo<input required value={measurementBoundary} maxLength={500} onChange={event => setBoundary(event.target.value)} /></label>
        <label>Mốc thời gian hoặc trục độc lập<input required value={timeBasis} maxLength={500} onChange={event => setTimeBasis(event.target.value)} /></label>
        <label>Độ phủ và phần thiếu<input required value={coverage} maxLength={500} onChange={event => setCoverage(event.target.value)} /></label>
      </fieldset>}
      <button className="button primary" type="submit" disabled={busy || !editable}><Play size={14} />
        {caseId === 'import' ? 'Nhập kết quả' : 'Chạy ca đã chọn'}
      </button>
    </form>
    {problem && <p className="simulation-message failed" role="alert">{problem}</p>}
    {polling && <p className="simulation-message" role="status">Đang cập nhật lượt tính…</p>}
    <label className="solver-job-select">Lịch sử lượt tính<select value={job?.runId ?? ''} onChange={event => select(event.target.value)}>
      {!job && <option value="">{loaded ? 'Chưa có lượt tính trong dự án' : 'Đang mở lịch sử'}</option>}
      {runs.map(run => <option key={run.runId} value={run.runId}>
        {run.title} · {states[run.state]} · {new Date(run.createdAt).toLocaleTimeString('vi-VN')}
      </option>)}
    </select></label>
    {job && <div className="solver-job-details" aria-label={'Lượt tính ' + job.runId}>
      <p><strong>{states[job.state]}</strong> · {sourceLabel[job.sourceKind]}{job.stale && ' · Kết quả của phiên bản cũ'}</p>
      <p>Thiết kế {job.snapshot.designRevision} · CAD {job.snapshot.cadRevision} · <code>{job.runId}</code></p>
      {job.executionMode === 'external-worker' && <p>Hàng đợi máy chủ{job.workerId && <> · Worker <code>{job.workerId}</code></>}</p>}
      {job.retryOf && <p>Chạy lại từ <code>{job.retryOf}</code></p>}
      {job.error && <p role="alert" className="simulation-message failed">{job.error.message} · <code>{job.error.code}</code></p>}
      <div className="solver-job-actions">
        {active(job) && <button className="button" type="button" disabled={busy || !editable} onClick={() =>
          void perform(async () => accept(await call('cancel_solver_job', { runId: job.runId })))}>
          <Square size={14} /> Hủy lượt tính
        </button>}
        {(job.state === 'failed' || job.state === 'cancelled') && <button className="button" type="button" disabled={job.stale || busy || !editable}
          onClick={() => void perform(async () => {
            const request = { runId: job.runId, timeoutSeconds };
            accept(await call('retry_solver_job', { ...request, requestId: requestId(request) }));
          })}><RefreshCw size={14} /> Chạy lại ca
        </button>}
        {job.result && <>
          <button type="button" className="button" disabled={busy} onClick={() => download(job.runId, 'package')}><Download size={14} /> Hồ sơ kết quả</button>
          <button type="button" className="button" disabled={busy} onClick={() => download(job.runId, 'json')}>JSON dữ liệu</button>
          <button type="button" className="button" disabled={busy} onClick={() => download(job.runId, 'csv')}>CSV chuỗi</button>
        </>}
      </div>
      {job.result && <>
        <dl className="simulation-run-trace">
          <div><dt>Nguồn</dt><dd>{job.sourceLocator}</dd></div>
          <div><dt>Ranh giới</dt><dd>{job.measurementBoundary}</dd></div>
          <div><dt>Trục kết quả</dt><dd>{job.timeBasis}</dd></div>
          <div><dt>Độ phủ</dt><dd>{job.coverage}</dd></div>
        </dl>
        <SimulationResult result={job.result} runId={job.runId} revisionId={job.snapshot.designRevision + ' / CAD ' + job.snapshot.cadRevision}
          inputSha256={job.inputSha256} statusLabel={sourceLabel[job.sourceKind]} />
        <details><summary>Mã SHA-256 của tệp</summary>
          <ul>{job.artifactManifest?.map(artifact => <li key={artifact.name}>{artifact.name} ({artifact.bytes} B) · <code>{artifact.sha256}</code></li>)}</ul>
        </details>
      </>}
    </div>}
  </section>;
}
