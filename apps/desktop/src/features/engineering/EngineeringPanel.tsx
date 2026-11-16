import {
  ArrowDown, ArrowUp, Box, ClipboardList, Layers, Pause, Play, RotateCcw, Ruler, SkipBack, SkipForward, Square,
} from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { CadFeedback, CadPanel, CadReportButton, type CadControls } from '../cad/CadPanel';
import { geometryLabel, number, selectedPartId, type CadProjection, type CadViewId, type MechanicalResult, type Selection, type Snapshot } from '../../desktop';
import { installationPathStop, installationProgressLimit } from './mechanicalScene';
import './engineering.css';

type PanelKind = 'drawings' | 'bom' | 'installation';
type DrawingView = NonNullable<MechanicalResult['drawing']>['views'][number];
type InstallationStep = MechanicalResult['installation'][number];

type EngineeringPanelProps = {
  study: Snapshot;
  selection: Selection | null;
  choose: (selection: Selection | null) => void;
  kind: PanelKind;
  mechanical: MechanicalResult | null;
  busy?: boolean;
  error?: string;
  refresh?: () => void;
  selectScenario?: (scenarioId: string) => void;
  installationStepId?: string | null;
  selectInstallationStep?: (id: string | null) => void;
  installationProgress?: number;
  setInstallationProgress?: (progress: number) => void;
  updateInstallationOrder?: (stepIds: string[]) => void;
  installationOrderCustomized?: boolean;
  cad?: CadControls;
};

const axisIndex = { x: 0, y: 1, z: 2 } as const;
const titles = { drawings: 'Bản vẽ kỹ thuật', bom: 'Danh mục vật tư', installation: 'Trình tự lắp đặt' };
const stepLabels = { ready: 'Sẵn sàng', blocked: 'Có va chạm', waiting: 'Chờ bước trước', unverified: 'Chưa xác minh' };

function projectedBounds(lines: [number, number][][]) {
  let left = Infinity;
  let lower = Infinity;
  let right = -Infinity;
  let upper = -Infinity;
  for (const line of lines) {
    for (const [x, y] of line) {
      left = Math.min(left, x);
      lower = Math.min(lower, y);
      right = Math.max(right, x);
      upper = Math.max(upper, y);
    }
  }
  return left < right && lower < upper
    ? { x: left / 1000, y: lower / 1000, width: (right - left) / 1000, height: (upper - lower) / 1000 }
    : undefined;
}

function PanelHeading({ kind, study, details }: { kind: PanelKind; study: Snapshot; details?: ReactNode }) {
  const Icon = kind === 'drawings' ? Ruler : kind === 'bom' ? Layers : ClipboardList;
  return <header className="engineering-heading">
    <div><h2><Icon size={17} /> {titles[kind]}</h2><p>{details ?? 'Hình học và dữ liệu concept 40HC'}</p></div>
    <span className="tag" title={study.revisionId}>r{study.revisionNumber}</span>
  </header>;
}

function Dimension({ from, to, position, vertical = false, units }: { from: number; to: number; position: number; vertical?: boolean; units: number }) {
  const mid = (from + to) / 2;
  return vertical
    ? <g className="engineering-dimension">
      <path d={`M${position - 4},${from}h8 M${position},${from}V${to} M${position - 4},${to}h8`} />
      <text x={position - 7} y={mid} transform={`rotate(-90 ${position - 7} ${mid})`}>{number(units)} m</text>
    </g> : <g className="engineering-dimension">
      <path d={`M${from},${position - 4}v8 M${from},${position}H${to} M${to},${position - 4}v8`} />
      <text x={mid} y={position - 5}>{number(units)} m</text>
    </g>;
}

function Drawing({ view, active, choose, cadProjection }: { view: DrawingView; active?: string; choose: (selection: Selection) => void; cadProjection?: CadProjection }) {
  let [minX, minY] = view.bounds.min;
  let [maxX, maxY] = view.bounds.max;
  const cadBounds = new Map<string, NonNullable<ReturnType<typeof projectedBounds>>>();
  for (const [id, lines] of Object.entries(cadProjection ?? {})) {
    const bounds = projectedBounds(lines);
    if (!bounds) continue;
    minX = Math.min(minX, bounds.x);
    minY = Math.min(minY, bounds.y);
    maxX = Math.max(maxX, bounds.x + bounds.width);
    maxY = Math.max(maxY, bounds.y + bounds.height);
    cadBounds.set(id, bounds);
  }
  const width = maxX - minX;
  const height = maxY - minY;
  if (width <= 0 || height <= 0) return null;
  const scale = Math.min(546 / width, 154 / height);
  const x = (coordinate: number) => 48 + (coordinate - minX) * scale;
  const y = (coordinate: number) => 24 + (maxY - coordinate) * scale;
  const bar = 10 ** Math.floor(Math.log10(width / 3));
  const bottom = y(minY);
  const right = x(maxX);
  const parts = view.parts.map((part) => ({ ...part, ...cadBounds.get(part.partId) }))
    .sort((first, second) => second.width * second.height - first.width * first.height);
  return <figure className="engineering-sheet">
    <figcaption><strong>{view.label}</strong><span className="mono">{cadBounds.size > 0 ? 'CAD · ' : ''}{view.horizontalAxis.toUpperCase()} × {view.verticalAxis.toUpperCase()} · m</span></figcaption>
    <svg viewBox={`0 0 630 ${bottom + 42}`} role="group" aria-label={view.label}>
      <title>{view.label}, kích thước mô hình theo mét</title>
      {parts.map((part) => {
        const handleKey = (event: KeyboardEvent<SVGRectElement>) => {
          if (event.key !== 'Enter' && event.key !== ' ') return;
          event.preventDefault();
          choose({ kind: 'part', id: part.partId });
        };
        return <rect key={part.partId} className={`engineering-shape ${part.kind}${active === part.partId ? ' selected' : ''}${cadBounds.has(part.partId) ? ' cad-bound' : ''}`}
          x={x(part.x)} y={y(part.y + part.height)} width={part.width * scale} height={part.height * scale}
          role="button" tabIndex={0} aria-label={part.label} aria-pressed={active === part.partId}
          onClick={() => choose({ kind: 'part', id: part.partId })} onKeyDown={handleKey}>
          <title>{part.label} · {part.partId} · {number(part.width)} × {number(part.height)} m</title>
        </rect>;
      })}
      {Object.entries(cadProjection ?? {}).map(([partId, lines]) => <path key={partId} aria-hidden="true"
        className={'engineering-cad-wire' + (active === partId ? ' selected' : '')} d={lines.map((line) =>
          line.map(([a, b], index) => `${index === 0 ? 'M' : 'L'}${x(a / 1000).toFixed(2)},${y(b / 1000).toFixed(2)}`).join(' ')).join(' ')} />)}
      {active && !cadBounds.has(active) && parts.filter((part) => part.partId === active).map((part) => <rect key={part.partId} className="engineering-highlight"
        x={x(part.x)} y={y(part.y + part.height)} width={part.width * scale} height={part.height * scale} />)}
      <Dimension from={48} to={right} position={11} units={width} />
      <Dimension from={24} to={bottom} position={28} vertical units={height} />
      <g className="engineering-scale"><path d={`M48,${bottom + 23}h${bar * scale}`} /><text x={48 + bar * scale + 8} y={bottom + 27}>{number(bar)} m</text></g>
    </svg>
  </figure>;
}

function Drawings({ mechanical, study, selection, choose, cad }: Pick<EngineeringPanelProps, 'study' | 'selection' | 'choose' | 'cad'> & { mechanical: MechanicalResult }) {
  const active = selectedPartId(study, selection);
  const [viewId, setViewId] = useState('top');
  const activeView = mechanical.drawing.views.find(({ id }) => id === viewId) ?? mechanical.drawing.views[0];
  const part = study.parts.find(({ id }) => id === active);
  const cadProjection = activeView && cad?.result?.projections?.[activeView.id as CadViewId];
  return <>
    <div className="engineering-tabs" aria-label="Hình chiếu công trình">
      {mechanical.drawing.views.map((view) => <button key={view.id} type="button" className="button" aria-pressed={activeView?.id === view.id}
        onClick={() => setViewId(view.id)}>{view.label}</button>)}
    </div>
    {activeView && <Drawing view={activeView} active={active} choose={choose} cadProjection={cadProjection || undefined} />}
    <div className="engineering-detail">
      <h3><Box size={15} /> {part?.label ?? 'Chi tiết đối tượng'}</h3>
      {part ? <>
        <dl><div><dt>Mã vị trí</dt><dd className="mono">{part.id}</dd></div>
          <div><dt>Tâm X · Y · Z</dt><dd className="mono">{part.position.map((value) => number(value)).join(' · ')} m</dd></div>
          <div><dt>Kích thước hộp bao concept</dt><dd className="mono">{part.size.map((value) => number(value)).join(' × ')} m</dd></div></dl>
        {activeView && (() => {
          const localCad = cadProjection && cadProjection[part.id];
          const base = activeView.parts.find((shape) => shape.partId === part.id);
          const cadExtent = localCad && projectedBounds(localCad);
          const width = cadExtent?.width ?? part.size[axisIndex[activeView.horizontalAxis]];
          const height = cadExtent?.height ?? part.size[axisIndex[activeView.verticalAxis]];
          const origin: [number, number] = [cadExtent?.x ?? base?.x ?? 0, cadExtent?.y ?? base?.y ?? 0];
          return <Drawing active={part.id} choose={choose} cadProjection={localCad ? { [part.id]: localCad } : undefined} view={{
            ...activeView, label: part.label + ' · ' + activeView.label,
            bounds: { min: origin, max: [origin[0] + width, origin[1] + height] },
            parts: [{ partId: part.id, label: part.label, kind: part.kind, x: origin[0], y: origin[1], width, height }],
          }} />;
        })()}
      </> : <p>Chọn một vị trí trên bản vẽ để xem kích thước bao.</p>}
    </div>
  </>;
}

function Bom({ mechanical, study, selection, choose }: Pick<EngineeringPanelProps, 'study' | 'selection' | 'choose'> & { mechanical: MechanicalResult }) {
  const active = selectedPartId(study, selection);
  return <div className="engineering-table-wrap"><table className="data-table engineering-bom">
    <caption>{mechanical.bom.length} nhóm · {mechanical.bom.reduce((count, item) => count + item.quantity, 0)} mục</caption>
    <thead><tr><th>Mã / Nhóm</th><th>Vật liệu</th><th>Số lượng</th><th>Vị trí</th></tr></thead>
    <tbody>{mechanical.bom.map((item) => <tr key={item.code} className={active && item.partIds.includes(active) ? 'selected' : ''}>
      <th scope="row"><span className="mono">{item.code}</span><strong>{item.label}</strong></th>
      <td>{item.material}</td><td>{item.quantity} {item.unit}</td>
      <td><details><summary>{item.partIds.length} vị trí</summary><div className="engineering-bom-parts">{item.partIds.map((partId) => {
        const part = study.parts.find(({ id }) => id === partId);
        return <button type="button" className="button quiet" aria-pressed={active === partId} key={partId} title={part?.label ?? partId}
          onClick={() => choose({ kind: 'part', id: partId })}>{partId}</button>;
      })}</div></details></td>
    </tr>)}</tbody>
  </table></div>;
}

function Installation({ mechanical, study, choose, busy, selectScenario, installationStepId, selectInstallationStep, installationProgress = 0,
  setInstallationProgress, updateInstallationOrder, installationOrderCustomized }: Omit<EngineeringPanelProps, 'kind' | 'selection' | 'mechanical'> & { mechanical: MechanicalResult }) {
  const [playing, setPlaying] = useState(false);
  const progressRef = useRef(installationProgress);
  const playbackActions = useRef({ selectInstallationStep, setInstallationProgress });
  const steps = mechanical.installation;
  const current = Math.max(0, steps.findIndex(({ id }) => id === installationStepId));
  const step = steps[current];
  const limit = step ? installationProgressLimit(step.waypoints, installationPathStop(step)) : 0;
  const canInspect = step?.state === 'ready' || step?.state === 'blocked';
  const canMove = !!updateInstallationOrder && !busy && !playing;
  const canPlay = !busy && !!setInstallationProgress && !!selectInstallationStep && canInspect && limit > 0;

  useEffect(() => { progressRef.current = installationProgress; }, [installationProgress]);
  useEffect(() => { playbackActions.current = { selectInstallationStep, setInstallationProgress }; }, [selectInstallationStep, setInstallationProgress]);
  useEffect(() => { if (!installationStepId) setPlaying(false); }, [installationStepId]);

  useEffect(() => {
    if (!playing || !canPlay || !step || !installationStepId) return;
    let frame = 0;
    let previous: number | undefined;
    let progress = progressRef.current;
    const draw = (now: number) => {
      if (previous !== undefined) progress = Math.min(limit, progress + (now - previous) / 1450);
      previous = now;
      playbackActions.current.setInstallationProgress?.(progress);
      if (progress < limit) frame = requestAnimationFrame(draw);
      else if (step.state === 'ready' && ['ready', 'blocked'].includes(steps[current + 1]?.state ?? '')) {
        playbackActions.current.selectInstallationStep?.(steps[current + 1].id);
        playbackActions.current.setInstallationProgress?.(0);
      }
      else setPlaying(false);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  // The effect restarts on a change of step. Progress updates animate the current step.
  }, [playing, canPlay, step, current, steps, installationStepId, limit]);

  function chooseStep(item: InstallationStep) {
    setPlaying(false);
    selectInstallationStep?.(item.id);
    setInstallationProgress?.(0);
    choose({ kind: 'part', id: item.partId });
  }

  function move(index: number, direction: number) {
    const order = steps.map(({ id }) => id);
    [order[index], order[index + direction]] = [order[index + direction], order[index]];
    updateInstallationOrder?.(order);
  }

  return <>
    <label className="engineering-scenario">Kịch bản cơ khí
      <select disabled={busy || !selectScenario} value={mechanical.scenarioId} onChange={(event) => {
        setPlaying(false);
        selectScenario?.(event.target.value);
      }}>
        {mechanical.scenarios.map((scenario) => <option key={scenario.id} value={scenario.id}>{scenario.label}</option>)}
      </select>
    </label>
    <p className="engineering-help">{mechanical.scenarios.find(({ id }) => id === mechanical.scenarioId)?.description}</p>
    <div className="engineering-install-controls">
      <button type="button" className="icon-button" aria-label="Bước lắp trước" disabled={current === 0 || busy} onClick={() => chooseStep(steps[current - 1])}><SkipBack size={16} /></button>
      <button type="button" className="button primary" disabled={!canPlay} onClick={() => {
        if (!playing && !installationStepId && step) selectInstallationStep?.(step.id);
        if (!playing && installationProgress >= limit) setInstallationProgress?.(0);
        setPlaying(!playing);
      }}>{playing ? <><Pause size={14} /> Tạm dừng</> : <><Play size={14} /> Phát trình tự</>}</button>
      <button type="button" className="icon-button" aria-label="Bước lắp sau" disabled={current + 1 >= steps.length || busy} onClick={() => chooseStep(steps[current + 1])}><SkipForward size={16} /></button>
      <button type="button" className="icon-button" aria-label="Đặt lại trình tự" disabled={busy || !selectScenario} onClick={() => {
        setPlaying(false);
        selectScenario?.(mechanical.scenarioId);
      }}><RotateCcw size={15} /></button>
      <button type="button" className="icon-button" aria-label="Thoát xem lắp đặt" title="Thoát xem lắp đặt" disabled={!installationStepId || !selectInstallationStep}
        onClick={() => { setPlaying(false); selectInstallationStep?.(null); }}><Square size={14} /></button>
    </div>
    {step && <label className="engineering-timeline">Tiến độ bước {current + 1}/{steps.length}
      <input type="range" min={0} max={limit * 100} step="any" value={Math.min(limit, installationProgress) * 100}
        aria-valuetext={`${number(Math.min(limit, installationProgress) * 100)}% tuyến lắp`}
        disabled={busy || !canInspect || limit <= 0 || !setInstallationProgress} onChange={(event) => {
          setPlaying(false);
          if (!installationStepId) selectInstallationStep?.(step.id);
          setInstallationProgress?.(Number(event.target.value) / 100);
        }} />
    </label>}
    {installationOrderCustomized && <p className="engineering-help">Đang xem thứ tự thử trong phiên làm việc.</p>}
    <ol className="engineering-steps">
      {steps.map((item, index) => <li key={item.id} className={index === current ? 'selected' : ''}>
        <button type="button" className="engineering-step-button" aria-current={index === current ? 'step' : undefined} disabled={busy} onClick={() => chooseStep(item)}>
          <span className="mono">{index + 1}</span><span><strong>{item.label}</strong><small>{item.partId}</small></span>
          <span className={'engineering-step-state ' + item.state}>{stepLabels[item.state]}</span>
        </button>
        {item.obstacleIds.length > 0 && <p>Vật cản · {item.obstacleIds.map((id) => study.parts.find((part) => part.id === id)?.label ?? id).join(', ')}</p>}
        {item.missingStepIds.length > 0 && <p>Bước cần hoàn thành · {item.missingStepIds.map((id) => steps.find((entry) => entry.id === id)?.label ?? id).join(', ')}</p>}
        {item.contact && <p>Tiếp xúc đầu tiên · đoạn {item.contact.segmentIndex + 1} · {number(item.contact.fraction * 100)}% đoạn</p>}
        {item.analysisError && <p>{item.analysisError}</p>}
        {item.geometry && <p className="engineering-step-geometry">{geometryLabel(item.geometry)}</p>}
        <div className="engineering-step-order">
          <button type="button" className="icon-button" aria-label={`Đưa ${item.label} lên`} disabled={!canMove || index === 0} onClick={() => move(index, -1)}><ArrowUp size={14} /></button>
          <button type="button" className="icon-button" aria-label={`Đưa ${item.label} xuống`} disabled={!canMove || index === steps.length - 1} onClick={() => move(index, 1)}><ArrowDown size={14} /></button>
        </div>
      </li>)}
    </ol>
  </>;
}

export function EngineeringPanel(props: EngineeringPanelProps) {
  const { kind, busy, error, refresh, mechanical, study, cad, selection, choose } = props;
  const current = mechanical?.revisionId === study.revisionId ? mechanical : null;
  return <section className="panel-scroll engineering-panel" aria-label={titles[kind]}>
    <PanelHeading kind={kind} study={study} details={current?.source} />
    {kind === 'installation' && current && <p className="engineering-help">{geometryLabel(current.geometryMode)} · CAD v{current.cadVersion}</p>}
    {error && <p className="engineering-error" role="alert">{error} {refresh && <button type="button" className="button" onClick={refresh}>Tải lại</button>}</p>}
    {busy && <p className="engineering-help" role="status">Đang kiểm tra phương án…</p>}
    {!current && !busy && !error && <p className="engineering-help">Chưa có kết quả cho phiên bản này.</p>}
    {kind === 'drawings' && cad && <CadPanel study={study} selection={selection} choose={choose} controls={cad} />}
    {current && kind === 'drawings' && <Drawings {...props} mechanical={current} />}
    {kind === 'bom' && cad && <div className="cad-actions cad-reports"><CadReportButton controls={cad} format="csv" /><CadFeedback controls={cad} /></div>}
    {current && kind === 'bom' && <Bom {...props} mechanical={current} />}
    {current && kind === 'installation' && <Installation {...props} mechanical={current} />}
  </section>;
}
