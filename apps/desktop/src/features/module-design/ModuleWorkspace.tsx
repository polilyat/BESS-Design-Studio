import { FlaskConical, Play, RotateCcw, ShieldCheck } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { errorMessage, number, request, type Selection } from '../../desktop';
import type { StudioProject } from '../account';
import type { DraftKnowledgeScope } from '../knowledge/contracts';
import { SimulationResult } from '../simulation';
import { useModuleDesignViews } from './ModuleDesignViews';
import { ModuleControls } from './ModuleControls';
import { ModuleComparison } from './ModuleComparison';
import { ModuleCoolingResults } from './ModuleCoolingResults';
import { ComponentLibrary } from './ComponentLibrary';
import { architectureLabels, ConceptDetails, ConceptResults } from './ConceptDetails';
import { ConceptChecks } from './ConceptChecks';
import { useElectricalSample } from './ElectricalSample';
import { ModuleRequirementsForm } from './ModuleRequirementsForm';
import { PowerStackControl, PowerStackProgress, PowerStackResults } from './PowerStackResults';
import type { ModuleChange, ModuleState, SampleEndpointEdit } from './contracts';
import './module-design.css';
import './concept-workspace.css';

const labels: Record<string, string> = {
  proposed: 'Chờ duyệt thiết kế', approved: 'Đã duyệt', queued: 'Đang chờ MATLAB trên máy Windows',
  running: 'Simscape đang mô phỏng', completed: 'Simscape hoàn thành', failed: 'Chạy Simscape thất bại',
};
const checkStatus = { pass: 'Đạt', fail: 'Chưa đạt', insufficient: 'Chưa đủ cơ sở' };
const coolingFailed = (workflow: ModuleState['workflow']) => workflow?.coolingRuns?.[0]?.result.checks.some((check) => check.status === 'fail');

export type ModuleTarget = { sequence: number; workflowId?: string; coolingRunId?: string; selection?: Selection };
export type ModulePanels = Record<'scene' | 'diagram' | 'bom' | 'components' | 'explorer' | 'problems' | 'simulations' | 'inspector', ReactNode>;

export function ModuleWorkspace({ project, theme, target, onRevision, openModel, openDiagram, openChat, children }: {
  project: StudioProject; theme: 'graphite' | 'daylight'; target?: ModuleTarget; onRevision: (revisionId: string) => void;
  openModel: () => void; openDiagram: () => void; openChat?: () => void; children: (panels: ModulePanels, knowledgeScope?: DraftKnowledgeScope) => ReactNode;
}) {
  const projectId = project.id;
  const [state, setState] = useState<ModuleState>();
  const [loadingError, setLoadingError] = useState('');
  const [actionError, setActionError] = useState('');
  const [working, setWorking] = useState(false);
  const [edit, setEdit] = useState(false);
  const [historicalId, setHistoricalId] = useState('');
  const [historical, setHistorical] = useState<ModuleState>();
  const [historyError, setHistoryError] = useState('');
  const version = useRef(0);
  const writing = useRef(false);
  const canApprove = ['owner', 'reviewer'].includes(project.role);
  const canEdit = canApprove || project.role === 'editor';

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const current = version.current;
      let delay = 3200;
      try {
        if (!writing.current && document.visibilityState === 'visible') {
          const next = await request('studio_get_module', { projectId });
          if (active && current === version.current && !writing.current) { setState(next); setLoadingError(''); }
          if (next.workflow?.status === 'queued' || next.workflow?.status === 'running' ||
              next.workflow?.packRuns?.some(({ status }) => status === 'queued' || status === 'running') ||
              next.workflow?.conceptAnalysis?.some(({ status }) => status === 'queued' || status === 'running')) delay = 1000;
        }
      } catch (failure) {
        if (active && current === version.current) setLoadingError(errorMessage(failure));
      } finally {
        if (active) timer = setTimeout(poll, delay);
      }
    }
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [projectId]);

  const revision = state?.revisionId;
  useEffect(() => { if (revision) onRevision(revision); }, [revision, onRevision]);

  useEffect(() => {
    if (!target) return;
    setHistoricalId(target.workflowId ?? '');
  }, [target]);

  useEffect(() => {
    let active = true;
    setHistorical(undefined);
    setHistoryError('');
    if (historicalId && historicalId !== state?.workflow?.id) void request('studio_get_module', { projectId, workflowId: historicalId })
      .then((next) => { if (active) setHistorical(next); },
        (failure) => { if (active) setHistoryError(errorMessage(failure)); });
    return () => { active = false; };
  }, [projectId, historicalId, state?.workflow?.id]);

  async function change(update: ModuleChange) {
    if (writing.current) return;
    writing.current = true;
    version.current++;
    setWorking(true);
    setActionError('');
    try {
      const next = await request('studio_change_module', { projectId, ...update });
      setState((previous) => ({ ...next, history: next.history ?? previous?.history,
        comparisonWorkflowId: next.comparisonWorkflowId ?? previous?.comparisonWorkflowId }));
      if (update.action === 'propose') setEdit(false);
    } catch (failure) { setActionError(errorMessage(failure)); }
    finally { writing.current = false; setWorking(false); }
  }

  const workflow = state?.workflow;
  const status = workflow?.status;
  const isCurrent = workflow?.revisionId === state?.revisionId;
  const requirements = workflow?.kind !== 'pack' && workflow?.kind !== 'electrical-sample' ? workflow?.requirements : undefined;
  const shown = historicalId && historicalId !== workflow?.id
    ? historical?.workflow?.id === historicalId ? historical.workflow : undefined : workflow;
  async function saveSample(update: SampleEndpointEdit) {
    writing.current = true;
    version.current++;
    try {
      const next = await request('studio_apply_sample_endpoint', update);
      setState(next);
      return next;
    } finally { writing.current = false; }
  }
  async function createSample(expectedRevisionId: string) {
    if (writing.current) return;
    writing.current = true;
    version.current++;
    setWorking(true);
    setActionError('');
    try {
      setState(await request('studio_create_electrical_sample', { projectId, expectedRevisionId }));
      openDiagram();
    } catch (failure) { setActionError(errorMessage(failure)); }
    finally { setWorking(false); writing.current = false; }
  }
  const sample = useElectricalSample({ projectId, workflow: shown, editable: canEdit && shown?.id === workflow?.id
    && shown?.revisionId === revision, openDiagram, save: saveSample });
  const simscape = shown?.result;
  const pack = shown?.kind === 'pack' && !('layout' in shown.requirements) ? shown.requirements : undefined;
  const layout = shown?.kind === 'pack' && 'layout' in shown.requirements ? shown.requirements.layout : undefined;
  const rack = layout === 'rack-pack-photo';
  const powerstack = layout === 'st255cs-2h';
  const concept = shown?.concept;
  const zoneData = concept?.layout;
  const zones = useMemo(() => zoneData ? [...(zoneData.maintenance ?? []), ...(zoneData.access ? [zoneData.access] : [])] : undefined, [zoneData]);
  const selfCheck = shown?.selfCheck;
  const cadChecks = selfCheck?.checks ?? concept?.checks ?? shown?.review?.checks;
  const insulation = cadChecks?.find(({ id }) => id === 'standards.insulation');
  const cadFailed = [...(workflow?.review?.checks ?? []), ...(workflow?.selfCheck?.checks ?? []),
    ...(workflow?.concept?.checks ?? [])].some(({ status }) => status === 'fail');
  const baselineId = state?.comparisonWorkflowId;
  const designHistory = state?.history ?? [];
  const chatFirst = project.kind === 'design';
  const displayDesign = !!shown && (shown.status !== 'proposed' || !!shown.snapshot);
  const design = useModuleDesignViews({ projectId, revisionId: displayDesign && !sample ? shown?.revisionId : undefined, theme,
    draft: sample ? undefined : shown?.snapshot, draftHash: shown?.draftHash, netlist: shown?.netlist, bomCsv: shown?.bomCsv,
    workflowId: shown?.snapshot || concept ? shown?.id : undefined,
    checks: cadChecks, openModel, openChat: canEdit ? openChat : undefined, rack, powerstack, concept: !!concept, zones, packRuns: shown?.packRuns, cht: shown?.cht,
    analyses: shown?.conceptAnalysis, visualMotion: concept?.layout?.visualMotion, schematicPartIds: concept?.schematicPartIds,
    target: target?.selection && (!target.workflowId || target.workflowId === shown?.id)
      ? { sequence: target.sequence, selection: target.selection } : undefined });
  const emptyDesign = <div className="module-model-empty" role="status">{loadingError || (historicalId && !shown
    ? historyError || 'Đang tải bản thiết kế…' : !state ? 'Đang tải dự án…' : 'Chưa có bản thiết kế. Mở Chat để nêu yêu cầu BESS.')}</div>;
  const historyPicker = (designHistory.length > 0 || historicalId) && <label className="module-history">Hồ sơ thiết kế
    <select value={historicalId} onChange={(event) => setHistoricalId(event.target.value)}>
      <option value="">Lượt mới nhất</option>
      {historicalId && !designHistory.some(({ id }) => id === historicalId) && <option value={historicalId}>Lượt từ Chat</option>}
      {designHistory.map((item) => <option key={item.id} value={item.id}>{item.revisionId} · {new Date(item.updatedAt).toLocaleString('vi-VN')}</option>)}
    </select>
  </label>;
  const overview = <div className={'module-workspace' + (concept ? ' concept-page' : '')}>
    <div className="module-workspace-header">
      <div>{concept ? <h2>{concept.brief.architecture ? architectureLabels[concept.brief.architecture] : 'Thiết kế BESS'}</h2>
        : powerstack ? <><h2>PowerStack ST255CS-2H</h2><p>Hệ BESS C&I · 125 kW / 257 kWh · Tham chiếu OEM</p></>
        : rack ? <><h2>Pack pin dạng rack</h2><p>Bản nháp cơ khí theo ảnh · Chờ xác nhận cấu hình điện</p></> : pack
        ? <><h2>Module {pack.seriesCells}S{pack.parallelCells}P</h2><p>{pack.cellLabel}</p></>
        : chatFirst ? <h2>Thiết kế BESS</h2> : <><h2>Thiết kế module 2S1P</h2><p>LG M50 tham chiếu · Simscape Battery + Simscape Electrical</p></>}</div>
      {state && <span className="revision-label" title={shown?.revisionId ?? state.revisionId}>
        <span className="status-dot" />{shown?.isDraft ? 'Bản nháp' : 'Revision ' + (shown?.revisionId ?? state.revisionId).slice(0, 8)}
      </span>}
    </div>
    {loadingError && <p role="alert" className="module-error">{loadingError}</p>}
    {!state && !loadingError && <p role="status" className="subtle">Đang tải hồ sơ module…</p>}
    {historyPicker}
    {historyError && <p role="alert" className="module-error">{historyError}</p>}
    <PowerStackProgress pipeline={shown?.pipeline} />
    {concept && <ConceptDetails concept={concept} focus={design.focus} openModel={openModel}
      preview={shown?.conceptAnalysis?.find((analysis) => analysis.type === 'visual' && analysis.partId === 'concept-site')?.preview} />}
    {!!shown?.facts?.length && <details className="module-review concept-source-facts" open={!concept || undefined}><summary>Tài liệu và dữ liệu nguồn</summary>
      <dl className="module-input-summary" aria-label="Thông số và nguồn">
      {shown.facts.map((fact) => <div key={fact.name + ':' + fact.url}><dt>{fact.name} {fact.basis && <small>· {fact.basis}</small>}</dt>
        <dd>{fact.value} {fact.url?.startsWith('https://') && <a href={fact.url} target="_blank" rel="noreferrer">Nguồn</a>}</dd></div>)}
    </dl></details>}
    {state && <section className="module-card module-overview" aria-label="Yêu cầu và phê duyệt">
        <p role="status" className={'module-status ' + (shown?.status ?? 'draft')}>
          {shown?.status ? labels[shown.status] ?? shown.status : 'Chưa có đề xuất'}
        </p>
        {actionError && <p role="alert" className="module-error">{actionError}</p>}
        {chatFirst && canEdit && !workflow && <button type="button" className="button" disabled={working}
          onClick={() => { void createSample(state.revisionId); }}>Tạo sơ đồ điện BESS mẫu</button>}
        {sample && <p>{shown?.snapshot?.title} · Bản nháp kiểm tra đấu nối</p>}
        {shown?.error && <p role="alert" className="module-error">{shown.error}</p>}
        {canEdit && !chatFirst && (!workflow || edit) ? <ModuleRequirementsForm initial={requirements} pending={working}
          propose={(input) => { void change({ action: 'propose', expectedRevisionId: state.revisionId, requirements: input }); }} />
          : pack ? <dl className="module-specs">
            <div><dt>Hình dạng cell</dt><dd>{pack.cellShape === 'cylinder' ? 'Trụ tham chiếu' : 'Bao hộp'}</dd></div>
            <div><dt>Kích thước cell</dt><dd>{pack.cellSizeMm.join(' × ')} mm</dd></div>
            {pack.dimensionSource && <div><dt>Nguồn kích thước</dt><dd>
              <a href={pack.dimensionSource} target="_blank" rel="noreferrer">Xem tài liệu</a>
            </dd></div>}
            <div><dt>Khe giữa cell</dt><dd>{number(pack.gapMm)} mm</dd></div>
            {pack.assembly && <div><dt>Bản lắp</dt><dd>Khay · Busbar · Cách điện</dd></div>}
          </dl> : shown && shown.kind !== 'pack' && shown.kind !== 'electrical-sample' && <dl className="module-specs">
            <div><dt>SOC ban đầu</dt><dd>{number(shown.requirements.initialSoc, 100)}%</dd></div>
            <div><dt>Dòng xả</dt><dd>{number(shown.requirements.dischargeCurrentA)} A</dd></div>
            <div><dt>Nhiệt độ môi trường</dt><dd>{number(shown.requirements.ambientTemperatureC)} °C</dd></div>
            <div><dt>Thời gian xả</dt><dd>{number(shown.requirements.durationS)} s</dd></div>
          </dl>}
        {workflow && !isCurrent && status !== 'proposed' && <p className="module-status stale" role="status">Cần chạy lại trên revision hiện hành.</p>}
        {workflow && !sample && (!historicalId || historicalId === workflow.id) && <div className="module-actions">
          {(!layout || concept) && !edit && isCurrent && status === 'proposed' && canApprove &&
            !cadFailed && <button type="button" className="button primary" disabled={working}
            onClick={() => { void change({ action: 'approve', expectedRevisionId: state.revisionId, workflowId: workflow.id,
              draftHash: workflow.draftHash ?? undefined }); }}><ShieldCheck size={15} /> {workflow.kind === 'pack' ? 'Phát hành revision' : 'Duyệt thiết kế'}</button>}
          {(!layout || concept) && isCurrent && status === 'completed' && workflow.isDraft && canApprove &&
            !cadFailed &&
            !(workflow.kind === 'pack' && workflow.requirements.assembly && coolingFailed(workflow)) &&
            !workflow.result?.checks.some(({ status }) => status === 'fail') && <button type="button" className="button primary" disabled={working}
            onClick={() => { void change({ action: 'approve', expectedRevisionId: state.revisionId, workflowId: workflow.id, draftHash: workflow.draftHash ?? undefined }); }}><ShieldCheck size={15} /> Phát hành revision</button>}
          {!chatFirst && !edit && isCurrent && (status === 'approved' || status === 'failed') && canEdit && <button type="button" className="button primary" disabled={working}
            onClick={() => { void change({ action: 'run', expectedRevisionId: state.revisionId, workflowId: workflow.id }); }}><Play size={15} /> {status === 'failed' ? 'Chạy lại Simscape' : 'Chạy Simscape'}</button>}
          {!chatFirst && canEdit && status !== 'running' && status !== 'queued' && <button type="button" className="button quiet" disabled={working}
            onClick={() => setEdit(!edit)}><RotateCcw size={14} /> {edit ? 'Hủy sửa yêu cầu' : 'Sửa yêu cầu'}</button>}
        </div>}
    </section>}
  </div>;
  const checks = <section className={'module-workspace module-problems' + (concept ? ' concept-page' : '')} aria-label="Vấn đề và kiểm tra CAD">
        {design.electricalRules}
        {concept && <ConceptChecks key={shown?.id} checks={cadChecks ?? []} parts={shown?.snapshot?.parts}
          routes={shown?.snapshot?.routes} focus={design.focus} />}
        {insulation && <section aria-label="Phối hợp cách điện" className="module-insulation">
          <strong><ShieldCheck size={16} /> Phối hợp cách điện <span className={'module-status ' +
            (insulation.status === 'insufficient' ? 'stale' : insulation.status === 'fail' ? 'failed' : 'completed')}>
            · {checkStatus[insulation.status]}</span></strong>
          <p>{insulation.detail} {insulation.source && <a href={insulation.source} target="_blank" rel="noreferrer">Nguồn tiêu chuẩn</a>}</p>
        </section>}
        {!concept && cadChecks && <details className="module-review" open={!!selfCheck}>
          <summary>{selfCheck ? 'Tự kiểm CAD · ' : 'Kiểm tra bản CAD · '}{cadChecks.filter(({ status }) => status === 'pass').length} đạt</summary>
          {selfCheck ? <p>{selfCheck.description}</p> : !concept && (shown?.review?.attempts.length ?? 0) > 1 &&
            <p>Studio đã thử nâng tuyến dây khỏi mặt cell và kiểm tra lại.</p>}
          <dl className="module-input-summary">{cadChecks.filter((check) => check !== insulation).map((check) => <div key={check.id}>
            <dt>{check.label} <strong>· {checkStatus[check.status]}</strong></dt>
            <dd>{check.detail} {check.source?.startsWith('https://') && <a href={check.source} target="_blank" rel="noreferrer">Nguồn</a>}
            </dd>
          </div>)}</dl>
        </details>}
        {concept && design.issues ? <details className="module-review concept-source-facts"><summary>Chi tiết kỹ thuật</summary>{design.issues}</details> : design.issues}
        {shown?.cht?.checks?.some(({ status }) => status === 'fail') && <section aria-label="Vấn đề mô phỏng OpenFOAM" className="module-insulation">
          <strong>OpenFOAM · {shown.cht.packId.toUpperCase()}</strong>
          <ul>{shown.cht.checks.filter(({ status }) => status === 'fail').map(({ id, label, detail }) =>
            <li key={id}>{label ?? id} · {detail}</li>)}</ul>
        </section>}
        {!cadChecks && !design.issues && <p className="module-empty-result">Chưa có kết quả kiểm tra CAD.</p>}
  </section>;
  const results = <section className={'module-workspace' + (concept ? ' concept-page' : '')} aria-label="Kết quả mô phỏng">
        <div className={concept ? 'concept-result-page' : 'module-card module-results'}>
        {concept ? <h2 className="concept-page-title">Mô phỏng</h2> : <h3><FlaskConical size={17} /> Kết quả mô phỏng</h3>}
        {historyPicker}
        {historyError && <p role="alert" className="module-error">{historyError}</p>}
        {concept && <ConceptResults key={shown?.id} analyses={shown?.conceptAnalysis} parts={shown?.snapshot?.parts} focus={design.focus} />}
        {!historyError && shown?.result && (shown.stale || shown.revisionId !== revision) && <p role="status" className="module-status stale">Kết quả thuộc revision {shown.revisionId}. Chạy lại để đánh giá revision hiện hành.</p>}
        {shown && shown.id === workflow?.id && baselineId && <ModuleComparison
          key={baselineId} projectId={projectId} baselineId={baselineId} current={shown}
          openPrevious={() => setHistoricalId(baselineId)} />}
        {!concept && !historyError && (shown?.kind !== 'pack' || shown.requirements.assembly) && (simscape ? <SimulationResult result={simscape} runId={shown.simulationRunId ?? shown.id} revisionId={shown.baseRevisionId ?? shown.revisionId}
          inputSha256={shown.simulationSha256 ?? shown.caseHash} draftHash={shown.kind === 'pack' ? shown.draftHash : undefined} cylindricalCells />
          : <p className="module-empty-result">{historicalId ? 'Đang tải lượt chạy…' : status === 'queued' || status === 'running'
            ? 'Studio sẽ cập nhật kết quả khi máy Windows hoàn tất ca chạy.' : 'Chưa có kết quả mô phỏng.'}</p>)}
        {shown?.heatAudit && <details open>
          <summary>OpenFOAM · cân bằng nguồn nhiệt cách nhiệt</summary>
          <p className="subtle">{shown.heatAudit.solverVersion} · Revision {shown.heatAudit.baseRevisionId} · SHA-256 <code>{shown.heatAudit.heatSha256}</code></p>
          <table><thead><tr><th>Cell</th><th>Bước (s)</th><th>Nhiệt độ trung bình (K)</th><th>Năng lượng (J)</th></tr></thead>
            <tbody>{shown.heatAudit.checks.map((scan) => <tr key={scan.partId + scan.stepS}>
              <td>{scan.partId}</td><td>{number(scan.stepS)}</td><td>{number(scan.meanK)}</td><td>{number(scan.energyJ)}</td>
            </tr>)}</tbody></table>
        </details>}
        {powerstack && shown?.packRuns ? <PowerStackResults key={shown.id} runs={shown.packRuns} revisionId={shown.revisionId} draftHash={shown.draftHash}
          cht={shown.cht} stale={!!shown.stale || shown.id !== workflow?.id} />
          : layout && !concept && <p className="subtle">Cần tham số cell, dữ liệu tải và miền làm mát đã xác nhận để chạy mô phỏng cho bản lắp này.</p>}
        {shown?.cabinetControl && <PowerStackControl control={shown.cabinetControl} />}
        {!layout && shown && (shown.kind === 'pack' || shown.snapshot || shown.status !== 'proposed') &&
          <ModuleCoolingResults key={shown.id} projectId={projectId} workflowId={shown.id} runs={shown.coolingRuns}
            runId={target?.workflowId === shown.id ? target.coolingRunId : undefined}
            stale={shown.stale || shown.id !== workflow?.id} draft={shown.snapshot} revisionId={shown.revisionId}
            theme={theme} />}
        </div>
  </section>;
  return children({
    explorer: overview,
    scene: sample ? <p className="module-empty-result">Sơ đồ điện BESS mẫu có trong tab Sơ đồ điện.</p> : displayDesign ? design.scene : emptyDesign,
    diagram: sample?.diagram ?? (displayDesign ? design.diagram : emptyDesign),
    bom: sample?.bom ?? (displayDesign ? <div className="module-workspace">{design.bom}</div> : emptyDesign),
    components: <ComponentLibrary entries={concept ? shown?.components : historicalId && shown?.id !== workflow?.id
      ? shown?.components : state?.componentLibrary ?? shown?.components} parts={design.parts} checks={cadChecks} focus={design.focus}
      projectId={chatFirst ? projectId : undefined} workflowId={shown?.id} canApprove={canApprove} theme={theme}
      cad={design.cad} stepAssets={concept?.oemStepAssets} sources={concept?.sources} exportDrawing={design.exportDrawing} />,
    problems: sample ? <section className="module-workspace" aria-label="Vấn đề sơ đồ điện">{sample.issues}</section> : checks,
    simulations: sample ? <p className="module-empty-result">Bản mẫu sơ đồ điện dùng để kiểm tra đấu nối.</p> : results,
    inspector: <div className={'module-workspace' + (concept ? ' concept-control-page' : '')}>{concept ? <>
      <h2 className="concept-page-title">Điều khiển BMS/EMS</h2>
      <ConceptResults analyses={shown?.conceptAnalysis?.filter(({ type }) => type === 'matlabControls')}
        parts={shown?.snapshot?.parts} focus={design.focus} />
    </> : shown && shown.kind !== 'pack' && shown.kind !== 'electrical-sample'
      ? <ModuleControls key={shown.id} projectId={projectId} workflowId={shown.id} heatAvailable={!!shown.heatAvailable} concept={!!concept} />
      : shown?.cabinetControl ? <PowerStackControl control={shown.cabinetControl} />
      : <p className="module-empty-result">Chưa có kết quả điều khiển cho pack này.</p>}</div>,
  }, concept && shown?.draftHash
    ? { projectId, workflowId: shown.id, expectedRevisionId: shown.revisionId, draftHash: shown.draftHash } : undefined);
}
