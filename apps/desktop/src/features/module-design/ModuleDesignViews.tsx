import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Box, DoorOpen, Route, Thermometer } from 'lucide-react';
import { errorMessage, linkedConnection, number, request, type CadResult, type Part, type Selection, type Snapshot } from '../../desktop';
import { ElectricalBom, ElectricalDiagram, ElectricalRules, type ElectricalNetlist } from '../electrical';
import { ContainerScene, conceptFlowColors, type ConceptFlowField, type ConceptMotion } from '../scene';
import { CellSection } from './CellSection';
import { ConceptAssemblyTree } from './ConceptDetails';
import { ConceptMotionControls, type MotionOption } from './ConceptMotionControls';
import { assemblyPackId, assemblyScope, assemblySelectionId, AssemblyTree, downloadAssemblyArtifact, exportPowerStack, PowerStackToolbar } from './PowerStackAssembly';
import { PowerStackRender } from './PowerStackRender';
import { PowerStackRenderJob } from './PowerStackRenderJob';
import type { CadReview, ConceptAnalysis, ConceptZone, PackCooling, PackRun } from './contracts';
import { visualConceptMotions, type VisualMotionSpec } from './visualConceptMotion';

type DesignViews = Record<'scene' | 'diagram' | 'bom' | 'issues', ReactNode> & {
  electricalRules?: ReactNode;
  focus: (selection: Selection) => void; cad?: CadResult; parts?: Snapshot['parts'];
  exportDrawing?: (format: 'pdf' | 'dxf') => Promise<void>;
};
const loading = <p className="module-geometry-status" role="status">Đang tải hình học và sơ đồ điện…</p>;
const isCutawayPart = (part: Part | undefined) => !!part && (['enclosure-door', 'enclosure-roof'].includes(part.kind) ||
  /(?:^|-)shell-(?:front|roof|right)(?:-|$)/.test(part.id));
const motionLabels = { hinge: 'Mở cửa', slide: 'Kéo khay', spin: 'Quay quạt', screw: 'Xoay ren', explode: 'Tháo vỏ và tách cell' };
const reverseLabels = { hinge: 'Đóng cửa', slide: 'Đẩy khay vào', explode: 'Lắp lại và đưa khay vào', spin: '', screw: '' };
const mediumLabels = { air: 'Luồng gió', coolant: 'Nước làm mát' };
const roundField = (value: number) => number(Math.round(value * 100) / 100);
type FieldLayer = ConceptFlowField['medium'] | 'temperature';

export function useModuleDesignViews({ projectId, workflowId, revisionId, theme, draft, draftHash, netlist, bomCsv, checks, openModel,
  rack, powerstack, concept, zones, target, packRuns, cht, openChat, analyses, visualMotion, schematicPartIds }: {
  projectId: string; revisionId?: string; theme: 'graphite' | 'daylight'; draft?: Snapshot;
  netlist?: ElectricalNetlist; bomCsv?: string;
  checks?: CadReview['checks'];
  workflowId?: string;
  draftHash?: string | null;
  openModel: () => void;
  openChat?: () => void;
  rack?: boolean;
  powerstack?: boolean;
  concept?: boolean;
  zones?: ConceptZone[];
  target?: { sequence: number; selection: Selection };
  packRuns?: PackRun[];
  cht?: PackCooling | null;
  analyses?: ConceptAnalysis[];
  visualMotion?: VisualMotionSpec[];
  schematicPartIds?: string[];
}): DesignViews {
  const [loaded, setStudy] = useState<Snapshot>();
  const currentDraft = useMemo(() => draft, [projectId, workflowId, revisionId, draftHash]);
  const study = currentDraft ?? (loaded?.revisionId === revisionId ? loaded : undefined);
  const [cadResult, setCad] = useState<{ identity: string; result: CadResult }>();
  const [cadReload, reloadCad] = useState(0);
  const [failureState, setError] = useState<{ identity: string; message: string }>();
  const [selected, select] = useState<{ identity: string; selection: Selection | null }>();
  const [hiddenTray, setHiddenTray] = useState<string>();
  const [showZones, setShowZones] = useState(false);
  const [showRoutes, setShowRoutes] = useState(false);
  const [conceptView, setConceptView] = useState<{ identity: string; inside: boolean }>();
  const [motionView, setMotionView] = useState<{ identity: string; result: string; motion: ConceptMotion; playing: boolean;
    ended?: boolean; reversed?: boolean; held: ConceptMotion[]; remaining: ConceptMotion[] }>();
  const [thermalStudy, setThermalStudy] = useState<{ identity: string; id: string; hidden: FieldLayer[] }>();
  const [assembled, setAssembled] = useState(!!powerstack);
  const [insideIdentity, setInsideIdentity] = useState('');
  const [view, setView] = useState({ scope: '', exploded: false, sectionX: undefined as number | undefined, thermal: false, time: 0 });
  const [activeCfd, setActiveCfd] = useState('');
  const [renderIdentity, setRenderIdentity] = useState('');
  const [stepState, setStepState] = useState<{ identity: string; loading?: boolean; error?: string }>();
  const identity = `${projectId}:${workflowId ?? ''}:${revisionId ?? ''}:${draftHash ?? ''}`;
  const cad = cadResult?.identity === identity ? cadResult.result : undefined;
  const error = failureState?.identity === identity ? failureState.message : '';
  const selection = selected?.identity === identity ? selected.selection : null;
  const partsById = useMemo(() => new Map(study?.parts.map((part) => [part.id, part])), [study]);
  const geometryParts = useMemo(() => study?.parts.filter(({ id }) => !schematicPartIds?.includes(id)), [study, schematicPartIds]);
  const closedShell = study?.parts.some((part) => part.kind === 'enclosure-door') ?? false;
  const closedDoorParts = useMemo(() => new Set(study?.parts.filter((part) => {
    let parent = part.parentId ? partsById.get(part.parentId) : undefined;
    while (parent) {
      if (isCutawayPart(parent)) return true;
      parent = parent.parentId ? partsById.get(parent.parentId) : undefined;
    }
    return false;
  }).map(({ id }) => id)), [study, partsById]);
  const conceptInside = conceptView?.identity === identity ? conceptView.inside : !closedShell;
  const verifiedMotions = (analyses ?? []).flatMap<MotionOption>(({ type, status, motion, id, checks }) => {
    if (type !== 'mujoco' || status !== 'completed' || !motion || !partsById.has(motion.partId)) return [];
    const result = checks?.find(({ status }) => status === 'fail') ?? checks?.[0];
    return [{ id: 'solver:' + id, label: 'MuJoCo · ' + (result?.label ?? motionLabels[motion.kind]), motion,
      status: result?.status === 'fail' || result?.status === 'pass' ? result.status : 'unverified', note: result?.detail,
      blocked: result?.status === 'fail' }];
  });
  const previews = useMemo(() => concept && study ? visualConceptMotions(study.parts, visualMotion) : [], [concept, study, visualMotion]);
  const motionOptions: MotionOption[] = [...verifiedMotions, ...previews
    .filter(({ partId, kind }) => !verifiedMotions.some(({ motion }) => motion.partId === partId && motion.kind === kind))
    .map((motion) => ({ id: `visual:${motion.kind}:${motion.partId}`,
      label: motion.label ?? `${motionLabels[motion.kind]} · ${partsById.get(motion.partId)?.label ?? motion.partId}`,
      status: motion.status ?? 'unverified', note: motion.note, blocked: motion.status === 'fail', motion }))];
  const verifiedDoor = motionOptions.find(({ motion, status }) => motion.kind === 'hinge' && status === 'pass')?.motion;
  const withdrawOption = (partId: string) => motionOptions.find(({ motion }) => motion.kind === 'slide' && motion.partId === partId);
  for (const option of motionOptions) {
    if (option.motion.kind !== 'explode' || option.blocked) continue;
    const withdrawal = withdrawOption(option.motion.partId);
    if (withdrawal && !withdrawal.blocked && (!closedShell || verifiedDoor)) continue;
    option.blocked = true;
    option.status = 'unverified';
    option.note = 'Cần xác minh hành trình rút khay và khoảng hở cửa trước khi tháo vỏ.';
  }
  const activeOption = motionView?.identity === identity ? motionOptions.find(({ id }) => id === motionView.result) : undefined;
  const active = activeOption ? motionView : undefined;
  const activeMotion = activeOption?.blocked ? undefined : active?.motion;
  const heldMotions = activeMotion ? active?.held : undefined;
  const thermalOptions = analyses?.filter(({ fieldSamples, flowFields, packTemperatures }) =>
    !!fieldSamples?.length || !!flowFields?.some(({ samples }) => samples.length) || !!packTemperatures?.length) ?? [];
  const activeThermal = thermalStudy?.identity === identity && thermalOptions.find(({ id }) => id === thermalStudy.id) || undefined;
  const fieldConcern = activeThermal?.checks?.find(({ status }) => status === 'fail')
    ?? activeThermal?.checks?.find(({ status }) => status === 'insufficient');
  const packTemperatures = activeThermal?.packTemperatures ?? [];
  const thermalVisible = !!activeThermal && !thermalStudy?.hidden.includes('temperature');
  const paintedPacks = useMemo(() => thermalVisible && activeThermal?.packTemperatures?.length
    ? new Map(activeThermal.packTemperatures.map(({ partId, meanC }) => [partId, meanC])) : undefined, [activeThermal, thermalVisible]);
  const visibleFlows = useMemo(() => activeThermal?.flowFields?.filter(({ medium, samples }) =>
    samples.length && !thermalStudy?.hidden.includes(medium)), [activeThermal, thermalStudy]);
  const temperatures = packTemperatures.length ? packTemperatures.map(({ meanC }) => meanC)
    : activeThermal?.fieldSamples?.map(({ temperatureC }) => temperatureC) ?? [];
  const finishMotion = useCallback(() => setMotionView((current) => {
    if (!current || current.identity !== identity || current.result !== active?.result || current.motion !== active.motion) return current;
    const [next, ...remaining] = current.remaining;
    return next ? { ...current, motion: next, remaining, held: [...current.held, current.motion].filter((held) =>
      held.positions.at(-1) !== 0 && (held.kind !== next.kind || held.partId !== next.partId)) }
      : { ...current, playing: false, ended: true };
  }), [active?.motion, active?.result, identity]);
  const reverseLabel = activeOption && reverseLabels[activeOption.motion.kind];
  const playbackLabel = active?.playing ? 'Tạm dừng' : active?.ended && reverseLabel && activeOption
    ? active.reversed ? motionLabels[activeOption.motion.kind] : reverseLabel : active?.ended ? 'Phát lại' : 'Tiếp tục';

  function startMotion(chosen: MotionOption) {
    const kind = chosen.motion.kind;
    const held: ConceptMotion[] = [];
    const stages: ConceptMotion[] = [];
    const currentPose = [...(heldMotions ?? []), ...(active?.ended && activeMotion ? [activeMotion] : [])];
    if (!chosen.blocked && (kind === 'slide' || kind === 'explode') && verifiedDoor) {
      const opening = currentPose.find(({ kind, partId, positions }) => kind === 'hinge' && partId === verifiedDoor.partId
        && positions.at(-1) === verifiedDoor.positions.at(-1));
      if (opening) held.push(verifiedDoor);
      else stages.push(verifiedDoor);
    }
    if (!chosen.blocked && kind === 'explode') {
      const withdrawal = withdrawOption(chosen.motion.partId)?.motion;
      if (withdrawal) {
        const pulled = currentPose.find(({ kind, partId, positions }) => kind === 'slide' && partId === withdrawal.partId
          && positions.at(-1) === withdrawal.positions.at(-1));
        if (pulled) held.push(withdrawal);
        else stages.push(withdrawal);
      }
    }
    const [motion, ...remaining] = [...stages, chosen.motion];
    setMotionView({ identity, result: chosen.id, motion, playing: !chosen.blocked, held, remaining });
    setThermalStudy(undefined);
    setConceptView({ identity, inside: kind !== 'hinge' });
  }

  function togglePlayback() {
    if (!active || !activeOption || activeOption.blocked) return;
    if (!active.ended) { setMotionView({ ...active, playing: !active.playing }); return; }
    if (!reverseLabel || active.reversed) { startMotion(activeOption); return; }
    const reverse = (motion: ConceptMotion) => ({ ...motion, positions: [...motion.positions].reverse() });
    const withdrawal = active.held.find(({ kind, partId }) => kind === 'slide' && partId === activeOption.motion.partId);
    setMotionView({ ...active, motion: reverse(activeOption.motion), reversed: true, playing: true, ended: false,
      remaining: withdrawal ? [reverse(withdrawal)] : [] });
  }

  function toggleField(layer: FieldLayer) {
    setThermalStudy((current) => current && ({ ...current, hidden: current.hidden.includes(layer)
      ? current.hidden.filter((kind) => kind !== layer) : [...current.hidden, layer] }));
  }
  const manifestPartIds = useMemo(() => new Set(partsById.keys()), [partsById]);
  const detailed = !!powerstack && !!study?.parts.some(({ kind }) => kind === 'cell');
  const packScope = detailed && partsById.has(view.scope) ? view.scope : '';
  const insideKey = identity + ':' + packScope;
  const detailedInside = detailed && insideIdentity === insideKey;
  const cfdVisible = activeCfd === identity && cht?.packId === packScope;
  const setSelection = (selection: Selection | null) => {
    select({ identity, selection });
    if (concept && selection?.kind === 'part') {
      const part = partsById.get(selection.id);
      if (part && (isCutawayPart(part) || !part.id.startsWith('shell-') && part.id !== 'concept-site'))
        setConceptView({ identity, inside: !isCutawayPart(part) });
    }
    if (concept && selection && selection.kind !== 'part') {
      setShowRoutes(true);
      setConceptView({ identity, inside: true });
    }
    if (!detailed || !study || !selection) return;
    const target = assemblySelectionId(study, selection);
    const nextPack = assemblyPackId(partsById, target);
    const isInternal = target !== nextPack || selection.kind === 'part';
    if ((isInternal || !nextPack) && nextPack !== packScope) {
      setView((previous) => ({ ...previous, scope: nextPack, sectionX: undefined, time: 0 }));
    }
    if (nextPack && target !== nextPack && !target?.endsWith('-lid') && !target?.endsWith('-front') &&
        target && partsById.get(target)?.parentId !== `${nextPack}-lid`) setInsideIdentity(identity + ':' + nextPack);
  };
  useEffect(() => {
    if (target && study) setSelection(target.selection);
  }, [target?.sequence, identity, study]);
  const scoped = useMemo(() => detailed && study ? assemblyScope(study, undefined, packScope) : undefined, [detailed, study, packScope]);
  const electrical = useMemo(() => detailed && study ? assemblyScope(study, netlist, packScope, true) : undefined, [detailed, study, netlist, packScope]);
  const visibleTemperatures = useMemo(() => {
    if (!view.thermal || !packRuns) return undefined;
    const value = new Map<string, number>();
    for (const item of packRuns) {
      if (item.status !== 'completed' || (packScope && item.packId !== packScope)) continue;
      for (const cell of item.result?.heatExchange?.parts ?? []) {
        if (partsById.get(cell.partId)?.kind !== 'cell') continue;
        const current = cell.temperatureC[Math.min(view.time, cell.temperatureC.length - 1)];
        if (Number.isFinite(current)) value.set(cell.partId, current);
      }
    }
    return value;
  }, [view.thermal, view.time, packRuns, packScope, partsById]);
  const times = packRuns?.find((run) => run.status === 'completed' && (!packScope || run.packId === packScope))
    ?.result?.heatExchange?.timeS ?? [];
  const showTray = hiddenTray !== identity;
  const assembly = study?.parts.some(({ kind }) => kind === 'tray') ?? false;
  const sceneStudy = useMemo(() => {
    const visible = scoped?.study ?? study;
    if (!visible) return visible;
    if (concept) return { ...visible, routes: showRoutes ? visible.routes : [], parts: (geometryParts ?? visible.parts)
      .filter((part) => !conceptInside || activeMotion?.movingPartIds.includes(part.id) || heldMotions?.some((motion) => motion.movingPartIds.includes(part.id))
        || !isCutawayPart(part) && !closedDoorParts.has(part.id)) };
    if (cfdVisible) return { ...visible, routes: [], parts: visible.parts.filter(({ id, kind }) =>
      id === packScope + '-cold-plate' || kind === 'coolant-channel') };
    if (powerstack && (detailed ? detailedInside : !assembled) && !view.exploded) return { ...visible, parts: visible.parts.filter(({ id, parentId }) =>
      packScope ? id !== `${packScope}-lid` && parentId !== `${packScope}-lid`
        : detailed || (id !== 'front-door' && parentId !== 'front-door' && id !== 'wall-right')) };
    return assembly && !showTray ? { ...visible, parts: visible.parts.filter(({ kind }) => kind !== 'tray') } : visible;
  }, [scoped, study, concept, conceptInside, showRoutes, powerstack, packScope, detailed, detailedInside, assembled, view.exploded, assembly, showTray, cfdVisible, activeMotion, heldMotions, closedDoorParts, geometryParts]);
  const modelSpan = Math.max(0.06, ...((scoped?.study ?? study)?.parts.map((part) => Math.max(...part.size)) ?? [])) * 1.2;
  const failed = checks?.filter((check) => check.status === 'fail') ?? [];
  const connectionId = study ? linkedConnection(study, selection)?.id : undefined;
  const selectedNet = connectionId ? netlist?.wires.find(({ id }) => id === connectionId)?.netId
    : selection?.kind === 'port' ? netlist?.terminals.find(({ id }) => id === selection.id)?.netId : undefined;
  const selectedBusbar = study?.parts.find((part) => part.cad?.netId && (part.cad.netId === selectedNet || part.cad.netId === connectionId));
  const sceneSelection = selectedBusbar ? { kind: 'part' as const, id: selectedBusbar.id } : selection;
  const selectedPart = sceneSelection?.kind === 'part' ? partsById.get(sceneSelection.id) : undefined;
  const currentRun = packRuns?.find(({ packId, status }) => packId === packScope && status === 'completed')?.result;
  const selectedCell = selectedPart?.kind === 'cell' ? selectedPart.id
    : selectedPart?.parentId && partsById.get(selectedPart.parentId)?.kind === 'cell' ? selectedPart.parentId : undefined;
  const cellResult = selectedCell ? currentRun?.cellElectrical?.find(({ partId }) => partId === selectedCell) : undefined;

  useEffect(() => {
    if (!revisionId) return;
    let active = true;
    const failed = (failure: unknown) => { if (active) setError({ identity, message: errorMessage(failure) }); };
    if (!currentDraft) void request('get_revision', { revisionId, projectId }).then((snapshot) => {
      if (active && snapshot.revisionId === revisionId) setStudy(snapshot);
    }, failed);
    void request('get_cad', { expectedRevisionId: revisionId, projectId, workflowId, meshOnly: concept || undefined }).then((result) => {
      if (active && result.revisionId === revisionId) {
        setError(undefined);
        setCad({ identity, result });
      }
    }, failed);
    return () => { active = false; };
  }, [projectId, revisionId, workflowId, identity, cadReload, currentDraft, concept]);

  const failure = error && <p role="alert" className="module-error module-geometry-status">{error}
    {' '}<button type="button" className="button quiet" onClick={() => { setError(undefined); reloadCad((value) => value + 1); }}>Tải lại CAD</button>
  </p>;
  if (!study || !sceneStudy) return { scene: failure || loading, diagram: failure || loading, bom: failure || loading, issues: null, focus };
  const packs = study.parts.filter(({ id }) => /^pack-\d+$/.test(id));
  const focusPart = partsById.get(packScope || 'powerstack-system');
  const sectionBounds: [number, number] = focusPart
    ? [focusPart.position[0] - focusPart.size[0] / 2, focusPart.position[0] + focusPart.size[0] / 2] : [-0.6, 0.6];
  const changeScope = (scope: string) => {
    select({ identity, selection: null });
    setView((previous) => ({ ...previous, scope, sectionX: undefined, time: 0 }));
  };
  async function exportStep() {
    if (!revisionId || !workflowId) return;
    setStepState({ identity, loading: true });
    try {
      const file = await request('studio_export_module_step', { projectId, workflowId, expectedRevisionId: revisionId, packId: packScope || undefined });
      downloadAssemblyArtifact(new Blob([Uint8Array.from(atob(file.content), (character) => character.charCodeAt(0))],
        { type: 'application/step' }), file.filename);
      setStepState({ identity });
    } catch (failure) {
      setStepState({ identity, error: errorMessage(failure) });
    }
  }
  async function exportConcept(format: 'step' | 'pdf' | 'dxf', reportToCaller = false) {
    if (!revisionId || !workflowId || !draftHash) return;
    setStepState({ identity, loading: true });
    try {
      const file = await request('studio_export_concept', { projectId, workflowId, expectedRevisionId: revisionId, draftHash, format });
      const decoded = atob(file.content);
      const payload = Uint8Array.from(decoded, (character) => character.charCodeAt(0));
      const hash = await crypto.subtle.digest('SHA-256', payload);
      const actual = Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, '0')).join('');
      if (actual !== file.sha256) throw new Error('Tệp xuất không khớp mã SHA-256.');
      downloadAssemblyArtifact(new Blob([payload], { type: format === 'pdf' ? 'application/pdf' : 'application/octet-stream' }), file.filename);
      setStepState({ identity });
    } catch (failure) {
      setStepState({ identity, error: errorMessage(failure) });
      if (reportToCaller) throw failure;
    }
  }
  function focus(selection: Selection) {
    setSelection(selection);
    openModel();
  }
  return {
    focus,
    cad,
    electricalRules: <ElectricalRules rules={study.electricalRules} />,
    parts: geometryParts ?? study.parts,
    exportDrawing: concept && workflowId && draftHash ? (format) => exportConcept(format, true) : undefined,
    scene: <div className="module-scene">
      {failure}
      {stepState?.identity === identity && stepState.error && <p className="module-error module-geometry-status" role="alert">{stepState.error}</p>}
      {concept ? <div className="assembly-toolbar module-view-toolbar" aria-label="Hiển thị bản lắp">
        <div className="concept-view-controls" role="group" aria-label="Lớp hiển thị">
          {closedShell && <button type="button" className="button quiet" aria-pressed={!conceptInside}
            onClick={() => setConceptView({ identity, inside: false })}><Box size={15} /> Ngoại thất</button>}
          <button type="button" className="button quiet" aria-pressed={conceptInside}
            onClick={() => setConceptView({ identity, inside: true })}><DoorOpen size={15} /> Bên trong</button>
          <button type="button" className="button quiet" aria-pressed={showRoutes} onClick={() => {
            setShowRoutes(!showRoutes);
            if (!showRoutes) setConceptView({ identity, inside: true });
          }}><Route size={15} /> Tuyến sơ đồ</button>
          {!!zones?.length && <button type="button" className="button quiet" aria-pressed={showZones} onClick={() => {
            setShowZones(!showZones);
            if (!showZones) setConceptView({ identity, inside: true });
          }}>Vùng bảo trì</button>}
          {!!thermalOptions.length && <label className="button quiet"><Thermometer size={15} aria-hidden="true" />
            <select aria-label="Trường nhiệt 3D" value={activeThermal?.id ?? ''} onChange={({ currentTarget }) => {
              setThermalStudy({ identity, id: currentTarget.value, hidden: [] });
              if (currentTarget.value) {
                setMotionView(undefined);
                setConceptView({ identity, inside: true });
              }
            }}><option value="">Kết quả mô phỏng 3D</option>
              {thermalOptions.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>}
        </div>
        <div className="concept-export">
          {(['step', 'pdf', 'dxf'] as const).map((format) => <button key={format} className="button" type="button"
            aria-label={`Xuất ${format.toUpperCase()}`} disabled={!workflowId || !draftHash || stepState?.identity === identity && !!stepState.loading}
            onClick={() => { void exportConcept(format); }}>{format.toUpperCase()}</button>)}
        </div>
        <ConceptMotionControls options={motionOptions} active={activeOption} playbackLabel={playbackLabel}
          onChoose={(option) => { if (active?.result !== option.id) startMotion(option); }} onPlayback={togglePlayback} onReset={() => setMotionView(undefined)} />
        {activeThermal && <div className="concept-field-controls" role="group" aria-label="Lớp kết quả mô phỏng 3D">
          {activeThermal.flowFields?.filter(({ samples }) => samples.length > 0).map(({ medium, samples }) => {
            const maxSpeed = Math.max(...samples.map(({ velocityMS }) => Math.hypot(...velocityMS)));
            return <button key={medium} type="button" className="button quiet" aria-pressed={!thermalStudy?.hidden.includes(medium)}
              onClick={() => toggleField(medium)}><span className="concept-flow-swatch" aria-hidden="true"
                style={{ backgroundColor: `#${conceptFlowColors[medium].toString(16)}` }} />
              {mediumLabels[medium]} <span className="concept-field-speed" title="Tốc độ lớn nhất trong các điểm mẫu">≤ {roundField(maxSpeed)} m/s</span></button>;
          })}
          {!!temperatures.length && <>
            <button type="button" className="button quiet" aria-pressed={thermalVisible} onClick={() => toggleField('temperature')}>
              {packTemperatures.length ? 'Nhiệt độ từng pack' : activeThermal.type === 'openfoam' ? 'Tấm lạnh · mẫu CFD' : 'Tâm cell · mẫu MATLAB'}</button>
            {thermalVisible && <div className="concept-thermal-legend">
              <span>{roundField(Math.min(...temperatures))} °C</span><span className="concept-thermal-scale" aria-hidden="true" />
              <span>{roundField(Math.max(...temperatures))} °C</span>
            </div>}
          </>}
          {fieldConcern && <span className="concept-field-check" title={fieldConcern.detail}
            data-status={fieldConcern.status}>{fieldConcern.label} · {fieldConcern.status === 'fail' ? 'Chưa đạt' : 'Chưa đủ cơ sở'}</span>}
          {thermalVisible && !!packTemperatures.length && <dl className="concept-pack-temperatures" aria-label="Nhiệt độ các pack">
            {packTemperatures.map(({ partId, minC, meanC, maxC }) => <div key={partId}>
              <dt>{partsById.get(partId)?.label ?? partId}</dt>
              <dd>{roundField(meanC)} °C <small>TB · {roundField(minC)}–{roundField(maxC)} °C</small></dd>
            </div>)}
          </dl>}
        </div>}
        {stepState?.identity === identity && stepState.loading && <span role="status">Đang xuất bản vẽ…</span>}
      </div> : detailed ? <PowerStackToolbar scope={packScope} packs={packs} scopeChanged={changeScope} inside={detailedInside}
        toggleInside={() => setInsideIdentity(detailedInside ? '' : insideKey)} exploded={view.exploded}
        toggleExploded={() => setView((previous) => ({ ...previous, exploded: !previous.exploded }))}
        sectionX={view.sectionX} sectionBounds={sectionBounds}
        sectionChanged={(sectionX) => setView((previous) => ({ ...previous, sectionX }))}
        thermal={view.thermal} thermalChanged={() => {
          if (!view.thermal) setInsideIdentity(insideKey);
          setActiveCfd('');
          setView((previous) => ({ ...previous, thermal: !previous.thermal }));
        }}
        time={Math.min(view.time, times.length - 1)} timeChanged={(time) => setView((previous) => ({ ...previous, time }))}
        times={times} temperatures={visibleTemperatures}
        exportModel={workflowId && draftHash && cad ? () => exportPowerStack(study, cad, projectId, workflowId, draftHash) : undefined}
        exportStep={workflowId ? () => { void exportStep(); } : undefined}
        exportingStep={stepState?.identity === identity && !!stepState.loading}
        openRender={draftHash && workflowId ? () => setRenderIdentity(identity) : undefined}
        cfdTemperatures={cht?.fieldSamples?.map(({ temperatureC }) => temperatureC)} cfdVisible={cfdVisible} toggleCfd={() => {
          if (cfdVisible) setActiveCfd('');
          else if (cht) {
            changeScope(cht.packId);
            setInsideIdentity(identity + ':' + cht.packId);
            setView((previous) => ({ ...previous, exploded: false, thermal: false }));
            setActiveCfd(identity);
          }
        }} />
        : powerstack ? <div className="module-view-toolbar"><label><input type="checkbox" checked={!assembled}
        onChange={(event) => setAssembled(!event.target.checked)} /> Xem bên trong tủ</label></div>
        : rack ? <div className="module-view-toolbar"><label><input type="checkbox" checked={!assembled}
        onChange={(event) => setAssembled(!event.target.checked)} /> Tháo nắp và vách</label></div> : assembly && <div className="module-view-toolbar"><label><input type="checkbox" checked={showTray}
        onChange={(event) => setHiddenTray(event.target.checked ? undefined : identity)} /> Hiện khay</label></div>}
      <div className={'module-scene-body' + (detailed ? ' assembly-body' : '')}>
      {concept && <ConceptAssemblyTree key={identity} parts={geometryParts ?? study.parts}
        activeId={assemblySelectionId(study, selection)} choose={setSelection} />}
      {detailed && <AssemblyTree key={packScope} activeId={assemblySelectionId(study, selection)}
        parts={packScope ? scoped?.study.parts ?? [] : study.parts.filter((part) => part.parentId === 'powerstack-system')} choose={setSelection} />}
      <div className="module-scene-viewport">{renderIdentity === identity && draftHash && workflowId
        ? <PowerStackRender key={identity} identity={{ projectId, revisionId: study.revisionId, workflowId, draftHash, partIds: manifestPartIds }}
          choose={setSelection} close={() => setRenderIdentity('')} />
        : (concept || assembly) && !cad && !detailed ? !error && loading
        : <ContainerScene study={sceneStudy} selection={sceneSelection} choose={setSelection} proposed={!!draft}
          key={packScope} theme={theme} provisional={null} cadResult={cad}
          label={concept ? 'Bản lắp BESS' : packScope ? `Pack ${packScope.slice(5)} · 64S1P` : powerstack ? 'PowerStack ST255CS-2H · 3D' : rack ? 'Pack dạng rack · 3D' : 'Module · 3D'}
          modelSpan={rack && !assembled ? modelSpan * 1.2 : modelSpan} explodedRack={rack && !assembled} inspectAssembly={assembly}
          conceptView={concept} conceptMotion={activeMotion} conceptHeldMotions={heldMotions}
          conceptMotionPlaying={active?.playing} onConceptMotionEnd={finishMotion}
          layoutZones={showZones ? zones : undefined}
          thermalPoints={thermalVisible ? activeThermal?.fieldSamples : cfdVisible ? cht?.fieldSamples : undefined}
          showThermalThroughGeometry={cfdVisible || thermalVisible}
          flowFields={visibleFlows} packTemperatures={paintedPacks}
          assemblyView={detailed ? { exploded: view.exploded, frontFacing: !!packScope, doorOpen: !packScope && detailedInside,
            inside: detailedInside, sectionX: view.sectionX, temperatures: visibleTemperatures } : undefined} />}</div>
      </div>
      {selectedPart && <div className="module-part-source">
        <strong>{selectedPart.label}</strong> · {selectedPart.id}
        {concept && <span>{selectedPart.size.map((value) => number(value, 1000)).join(' × ')} mm</span>}
        {selectedPart.cad?.material && <span>{selectedPart.cad.material}</span>}
        {cellResult && <span>Ca nghiên cứu · {number(cellResult.minVoltageV)}–{number(cellResult.maxVoltageV)} V · SOC cuối {number(cellResult.finalSoc, 100)}%</span>}
        {selectedPart.cad?.source?.startsWith('https://') && <a href={selectedPart.cad.source} target="_blank" rel="noreferrer">
          {selectedPart.kind === 'cell' ? 'Dữ liệu cell' : 'Nguồn linh kiện'}
        </a>}
      </div>}
      {concept && selectedPart?.cad && <details className="assembly-basis">
        <summary>Chuẩn bị đầu vào MATLAB PDE</summary>
        <div className="module-actions">
          {(['structuralStatic', 'thermalSteady'] as const).map((analysis) => {
            const thermal = analysis === 'thermalSteady';
            const template = { partAnalysis: [{ partId: selectedPart.id, analysis, axis: null,
              material: thermal ? { conductivityWmK: null } : { youngsModulusPa: null, poissonRatio: null },
              load: thermal ? { fixedTemperatureK: null, loadedTemperatureK: null } : { pressurePa: null },
            }] };
            return <button key={analysis} type="button" className="button quiet" onClick={() =>
              downloadAssemblyArtifact(new Blob([JSON.stringify(template, null, 2)], { type: 'application/json' }),
                selectedPart.id + '-' + analysis + '.json')}>Mẫu {thermal ? 'dẫn nhiệt' : 'chịu lực'}</button>;
          })}
          {openChat && <button type="button" className="button quiet" onClick={openChat}>Mở Chat</button>}
        </div>
      </details>}
      {detailed && !!packScope && <p className="assembly-basis">
        Bố trí 4 × 16 và kích thước chi tiết là giả định kỹ thuật. CAD dùng cho nghiên cứu bố trí và mô phỏng.
        {' '}<a href="https://info-support.sungrowpower.com/product-material/db918e16-8407-420b-8964-86e1fab70128.pdf#page=71"
          target="_blank" rel="noreferrer">Ảnh pack Sungrow · Hình 6-5</a>
      </p>}
      {detailed && packScope && workflowId && revisionId && renderIdentity !== identity && <PowerStackRenderJob
        key={identity + ':' + packScope} target={{ projectId, workflowId, expectedRevisionId: revisionId, packId: packScope }} />}
      {assembly && !rack && !powerstack && !concept && <CellSection />}
    </div>,
    diagram: powerstack ? <div className="module-scene">
      {detailed ? <div className="assembly-toolbar module-view-toolbar">
        <select aria-label="Phạm vi sơ đồ" value={packScope} onChange={(event) => changeScope(event.currentTarget.value)}>
          <option value="">Toàn bộ tủ</option>
          {packs.map(({ id }) => <option value={id} key={id}>Pack {id.slice(5)} · 64S1P</option>)}
        </select>
      </div> : <p className="module-geometry-status">DC theo sơ đồ PACK–PCS của hãng. AC, làm mát và điều khiển ở mức chức năng.</p>}
      <div className="module-scene-viewport"><ElectricalDiagram key={packScope} study={electrical?.study ?? study} selection={selection} choose={setSelection}
        provisional={null} netlist={electrical?.netlist ?? netlist} layout="diagram" sheet={packScope ? 'pack' : undefined} /></div>
    </div> : rack ? <p className="module-geometry-status">Cần xác nhận cấu hình cell và sơ đồ đấu nối. Cọc DC và BMS hiện dùng để bố trí cơ khí.</p>
      : concept ? <div className="module-scene">
        {study.connections.length > 0 && <p className="module-geometry-status">Sơ đồ chức năng · Cực, dây tín hiệu và PE theo mô hình tham chiếu. Cần xác minh đầu cốt, định mức và sơ đồ OEM trước khi đấu nối.</p>}
        <div className="module-scene-viewport"><ElectricalDiagram study={study} selection={selection} choose={setSelection}
          provisional={null} netlist={netlist} layout="diagram" domainTabs /></div>
      </div> : <ElectricalDiagram study={study} selection={selection} choose={setSelection} provisional={null} netlist={netlist} layout="diagram" />,
    bom: netlist ? <ElectricalBom netlist={netlist} bomCsv={bomCsv} selection={selection} choose={setSelection}
      assembly={assembly} /> : <p className="module-empty-result">Chưa có danh sách vật tư.</p>,
    issues: (study.issues.length > 0 || failed.length > 0) &&
        <ul className="module-issues">{failed.map((check) => <li key={check.id}>{check.label} · {check.detail}
          {check.partIds.map((id) => <button key={id} type="button" className="button quiet"
            onClick={() => focus({ kind: 'part', id })}>{id}</button>)}
          {check.routeIds?.map((id) => {
            const route = study.routes.find((item) => item.id === id);
            return route && <button key={id} type="button" className="button quiet"
              onClick={() => focus({ kind: 'connection', id: route.connectionId })}>{route.label}</button>;
          })}</li>)}
        {study.issues.map((issue) => <li key={issue.id}>
          <button type="button" className="button quiet" onClick={() => focus(issue.portId ? { kind: 'port', id: issue.portId }
            : { kind: study.connections.some(({ id }) => id === issue.entityId) ? 'connection' : 'part', id: issue.entityId })}>
            {issue.ruleId} · {issue.message}
          </button></li>)}</ul>,
  };
}
