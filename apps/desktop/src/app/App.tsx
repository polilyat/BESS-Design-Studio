import { Activity, Bot, Box, Cable, CircuitBoard, ClipboardList, DraftingCompass, Ellipsis, FlaskConical, Layers3, LayoutDashboard, LoaderCircle, MapPinned, Moon, Network, PanelBottom, PanelLeft, PanelRight, RotateCcw, ShieldCheck, SlidersHorizontal, Sun, X } from 'lucide-react';
import type { DockviewApi, DockviewReadyEvent } from 'dockview-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AccountMenu, accountMenuId, useChatGPTAccount, useChatGPTModels, useStudioAccount, type ChatGPTCatalog, type StudioAccount } from '../features/account';
import type { CadAction } from '../features/cad/CadPanel';
import { ChatPanel } from '../features/chat/ChatPanel';
import { C1ReviewPanel } from '../features/c1-review';
import { BrowserHost, ProjectWorkspace, localBrowser } from '../features/design-workspace';
import { ReferenceAtlas, type Destination } from '../features/reference-atlas';
import type { ChatArtifact } from '../features/chat/contracts';
import { installationPathStop, installationProgressLimit } from '../features/engineering/mechanicalScene';
import type { KnowledgeNode } from '../features/knowledge/contracts';
import { KnowledgePanel } from '../features/knowledge/KnowledgePanel';
import { ModuleWorkspace, type ModuleTarget } from '../features/module-design';
import { ProjectManager, projectManagerId } from '../features/projects';
import { ResearchPanel } from '../features/research/ResearchPanel';
import { defaultLayout, dockRegions, ensureRegion, openWorkspacePanel, persistLayout, regionOf, restoreLayout, setDefaultRegion, titlesFor, type PanelId, type RegionId } from './workspaceLayout';
import { ModuleWorkspaceDock } from './ModuleWorkspaceDock';
import { WorkspaceDock, type Theme } from './WorkspaceDock';
import { entitySelection, errorMessage, importStepFile, request, saveCadReport, type CadResult, type Issue, type MechanicalResult, type Operation, type Selection, type SiteRuleContext, type Snapshot, type Standard } from '../desktop';

const toggleRegions = [
  { id: 'explorer-group', Icon: PanelLeft },
  { id: 'problems-group', Icon: PanelBottom },
  { id: 'inspector-group', Icon: PanelRight },
] as const;

const docks = [
  { id: 'c1review', Icon: DraftingCompass },
  { id: 'explorer', Icon: LayoutDashboard },
  { id: 'scene', Icon: Box },
  { id: 'diagram', Icon: CircuitBoard },
  { id: 'agent', Icon: Bot },
  { id: 'inspector', Icon: SlidersHorizontal },
  { id: 'problems', Icon: Activity },
  { id: 'cables', Icon: Cable },
  { id: 'simulations', Icon: FlaskConical },
  { id: 'standards', Icon: ShieldCheck },
  { id: 'research', Icon: MapPinned },
  { id: 'knowledge', Icon: Network },
  { id: 'drawings', Icon: DraftingCompass },
  { id: 'bom', Icon: ClipboardList },
  { id: 'components', Icon: Box },
  { id: 'installation', Icon: Layers3 },
] as const;
const pinned = new Set<PanelId>(['explorer', 'scene', 'diagram', 'agent', 'knowledge', 'problems', 'c1review']);

export function App() {
  return localBrowser ? <BrowserHost /> : <NativeStudio />;
}

function NativeStudio() {
  const studio = useStudioAccount();
  const connection = studio.connection;
  const accountScope = JSON.stringify([connection?.serverUrl, connection?.user?.id]);
  const account = useChatGPTAccount(!!connection && (!connection.serverUrl || !!connection.user), accountScope);
  const catalog = useChatGPTModels(account.status, accountScope, !!connection?.serverUrl && !!connection.user);
  const scope = connection ? JSON.stringify([connection.serverUrl, connection.user?.id, connection.projectId]) : 'loading';
  return <WorkspaceApp key={scope} studio={studio} account={account} catalog={catalog} />;
}

function WorkspaceApp({ studio, account, catalog }: { studio: StudioAccount; account: ReturnType<typeof useChatGPTAccount>; catalog: ChatGPTCatalog }) {
  const [engineeringOpen, setEngineeringOpen] = useState(() =>
    !!studio.connection && !studio.connection.serverUrl && localStorage.getItem('bess-start-view')!=='tools');
  const [engineeringDirty, setEngineeringDirty] = useState(false);
  const connection = studio.connection;
  const selectedProject = studio.projects.find(({ id }) => id === connection?.projectId);
  const moduleProject = selectedProject?.kind === 'module' || selectedProject?.kind === 'design' ? selectedProject : undefined;
  const layoutMode = moduleProject ? 'module' : 'study';
  const panelTitles = titlesFor(layoutMode);
  const canUseWorkspaces = !!connection && (!connection.serverUrl || !!connection.user && !!selectedProject);
  const useDemoWorkspace = canUseWorkspaces && !moduleProject && !engineeringOpen;
  const [dossierTarget, setDossierTarget] = useState<{ id: string; sequence: number }>();
  const [simulationTarget, setSimulationTarget] = useState<{ id: string; sequence: number }>();
  const [revisionTarget, setRevisionTarget] = useState<string>();
  const [c1Target,setC1Target] = useState<{id:string;sequence:number;step?:'Khảo sát'|'Bảng cáp'|'Kiểm tra'|'Đề xuất'}>();
  const [atlasOpen,setAtlasOpen] = useState(false);
  const [knowledgeTarget, setKnowledgeTarget] = useState<{ id: string; sequence: number }>();
  const [moduleTarget, setModuleTarget] = useState<ModuleTarget>();
  const [moduleRevision, setModuleRevision] = useState<string>();
  const [visibleRegions, setVisibleRegions] = useState<string[]>([]);
  const [defaultPanel, setDefaultPanel] = useState<PanelId>('explorer');
  const [study, setStudy] = useState<Snapshot | null>(null);
  const [candidate, setCandidate] = useState<Snapshot | null>(null);
  const [provisional, setProvisional] = useState<Operation | null>(null);
  const [validated, setValidated] = useState<Operation | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [theme, setTheme] = useState<Theme>(() => localStorage.getItem('bess-theme') === 'graphite' ? 'graphite' : 'daylight');
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [standards, setStandards] = useState<Standard[]>([]);
  const [loadingStandards, setLoadingStandards] = useState(false);
  const [standardsError, setStandardsError] = useState('');
  const [scenario, setScenario] = useState<{ id?: string; order?: string[] }>({});
  const [mechanicalResult, setMechanicalResult] = useState<{ scenario: typeof scenario; readGeneration: number; result: MechanicalResult }>();
  const [mechanicalError, setMechanicalError] = useState<{ revisionId: string; cadVersion: number; scenario: typeof scenario; message: string }>();
  const [installationStepId, setInstallationStepId] = useState<string | null>(null);
  const [installationProgress, setInstallationProgress] = useState(0);
  const [maintenanceFocusId, setMaintenanceFocusId] = useState<string | null>(null);
  const [cadResult, setCadResult] = useState<CadResult | null>(null);
  const [cadError, setCadError] = useState('');
  const [cadNotice, setCadNotice] = useState('');
  const [cadBusy, setCadBusy] = useState(false);
  const [cadWriting, setCadWriting] = useState(false);
  const [cadReadGeneration, setCadReadGeneration] = useState(0);
  const api = useRef<DockviewApi | null>(null);
  const pending = useRef(false);
  const previewTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const previewSequence = useRef(0);
  const previewReady = useRef('');
  const contextVersion = useRef<string | undefined>(undefined);
  const studyRefreshRequested = useRef(false);
  const cadInFlight = useRef(false);
  const cadRequestSequence = useRef(0);

  const acceptStudy = useCallback((snapshot: Snapshot) => {
    contextVersion.current = snapshot.siteRuleContext?.contextVersion;
    setStudy(snapshot);
    setSelection((current) => {
      if (current && entitySelection(snapshot, current.id)) return current;
      return snapshot.routes.length ? { kind: 'route', id: snapshot.routes[0].id } : null;
    });
  }, []);

  const loadStudy = useCallback(async () => {
    if (pending.current) { studyRefreshRequested.current = true; return; }
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      do {
        studyRefreshRequested.current = false;
        acceptStudy(await request('get_study', {}));
      } while (studyRefreshRequested.current);
    }
    catch (failure) { setError(errorMessage(failure)); }
    finally { pending.current = false; setBusy(false); }
  }, [acceptStudy]);

  const loadStandards = useCallback(() => {
    setLoadingStandards(true);
    setStandardsError('');
    void request('get_standards', {}).then(setStandards, (failure) => setStandardsError(errorMessage(failure))).finally(() => setLoadingStandards(false));
  }, []);

  useEffect(() => {
    if (!useDemoWorkspace) return;
    void loadStudy();
    loadStandards();
  }, [useDemoWorkspace, loadStudy, loadStandards]);
  useEffect(() => () => { clearTimeout(previewTimer.current); previewSequence.current += 1; }, []);

  const studyRevision = study?.revisionId;
  const cad = cadResult?.revisionId === studyRevision ? cadResult : null;
  const cadVersion = cad?.cadVersion;
  const loadCad = useCallback(async () => {
    if (!studyRevision || cadInFlight.current) return;
    const sequence = ++cadRequestSequence.current;
    setCadError('');
    setCadBusy(true);
    try {
      const result = await request('get_cad', { expectedRevisionId: studyRevision });
      if (sequence === cadRequestSequence.current) {
        setCadResult(result);
        setCadReadGeneration((value) => value + 1);
      }
    } catch (failure) {
      if (sequence === cadRequestSequence.current) setCadError(errorMessage(failure));
    } finally {
      if (sequence === cadRequestSequence.current) setCadBusy(false);
    }
  }, [studyRevision]);

  useEffect(() => {
    setCadNotice('');
    void loadCad();
    return () => { cadRequestSequence.current += 1; };
  }, [loadCad]);

  useEffect(() => {
    setInstallationStepId(null);
    setInstallationProgress(0);
    setMaintenanceFocusId(null);
  }, [studyRevision, cadVersion]);

  useEffect(() => {
    if (!studyRevision || cadVersion === undefined) return;
    let disposed = false;
    setMechanicalError(undefined);
    const fail = (message: string) => setMechanicalError({ revisionId: studyRevision, cadVersion, scenario, message });
    void request('get_engineering', { expectedRevisionId: studyRevision, expectedCadVersion: cadVersion,
      scenarioId: scenario.id, installationOrder: scenario.order })
      .then((result) => {
        if (disposed) return;
        if (result.revisionId !== studyRevision || result.cadVersion !== cadVersion) {
          fail('Kết quả cơ khí không cùng phiên bản. Tải lại để kiểm tra.');
          return;
        }
        setMechanicalResult({ scenario, readGeneration: cadReadGeneration, result });
      })
      .catch((failure: unknown) => {
        if (disposed) return;
        if (typeof failure === 'object' && failure !== null && 'code' in failure && failure.code === 'cad_version_conflict') {
          if (!cadInFlight.current && 'currentCadVersion' in failure && typeof failure.currentCadVersion === 'number' && failure.currentCadVersion !== cadVersion) {
            setCadResult(null);
            void loadCad();
            return;
          }
        }
        fail(errorMessage(failure));
      });
    return () => { disposed = true; };
  }, [scenario, studyRevision, cadVersion, cadReadGeneration, loadCad]);

  const mechanical = !cadWriting && mechanicalResult && mechanicalResult.result.revisionId === studyRevision && mechanicalResult.result.cadVersion === cadVersion
    && mechanicalResult.readGeneration === cadReadGeneration && mechanicalResult.scenario === scenario ? mechanicalResult.result : null;
  const engineeringError = mechanicalError?.revisionId === studyRevision && mechanicalError?.cadVersion === cadVersion && mechanicalError?.scenario === scenario
    ? mechanicalError.message : !cad ? cadError : '';
  const mechanicalBusy = !mechanical && !engineeringError;

  async function actOnCad(action: CadAction) {
    if (!cad || !studyRevision || busy || candidate || provisional || previewing || cadBusy || cadInFlight.current || pending.current) return;
    cadInFlight.current = true;
    const sequence = ++cadRequestSequence.current;
    setCadBusy(true);
    setCadWriting(true);
    setCadError('');
    setCadNotice('');
    const expected = { expectedRevisionId: studyRevision, expectedCadVersion: cad.cadVersion };
    try {
      if (action.kind === 'export') {
        const saved = await saveCadReport(action.format, expected.expectedRevisionId, expected.expectedCadVersion);
        if (saved && sequence === cadRequestSequence.current) setCadNotice('Đã xuất ' + action.format.toUpperCase() + '.');
        return;
      }
      const updated = action.kind === 'import'
        ? await importStepFile({ ...expected, partId: action.partId, rotationDeg: action.rotationDeg })
        : action.kind === 'fixture'
          ? await request('load_step_fixture', { ...expected, variant: action.variant })
          : await request('remove_step', { ...expected, partId: action.partId });
      if (!updated || sequence !== cadRequestSequence.current) return;
      setCadResult(updated);
      if (updated.issues.length) openPanel('problems');
      if (action.kind !== 'remove') focusCad();
    } catch (failure) {
      if (sequence === cadRequestSequence.current) {
        setCadError(errorMessage(failure));
        if (typeof failure === 'object' && failure !== null && 'code' in failure && String(failure.code).includes('conflict')) {
          try {
            const refreshed = await request('get_cad', { expectedRevisionId: studyRevision });
            if (sequence === cadRequestSequence.current) {
              setCadResult(refreshed);
              setCadReadGeneration((value) => value + 1);
            }
          } catch { /* Keep the original message. */ }
        }
      }
    } finally {
      cadInFlight.current = false;
      setCadWriting(false);
      if (sequence === cadRequestSequence.current) setCadBusy(false);
    }
  }

  function focusCad() {
    setInstallationStepId(null);
    setInstallationProgress(0);
    setMaintenanceFocusId(null);
    openPanel('scene');
  }

  function selectInstallationStep(id: string | null) {
    setInstallationStepId(id);
    setInstallationProgress(0);
    if (id !== null) {
      setMaintenanceFocusId(null);
      openPanel('scene');
    }
  }

  function selectScenario(id: string) {
    selectInstallationStep(null);
    setMaintenanceFocusId(null);
    setScenario({ id });
  }

  function updateInstallationOrder(order: string[]) {
    selectInstallationStep(null);
    setScenario({ id: mechanical?.scenarioId, order });
  }

  function focusMechanical(issue: Issue) {
    const ref = issue.mechanical;
    if (!ref) return;
    if (ref.kind === 'installation') {
      selectInstallationStep(ref.featureId);
      const step = mechanical?.installation.find(({ id }) => id === ref.featureId);
      setInstallationProgress(step && step.state !== 'unverified' && step.state !== 'waiting'
        ? installationProgressLimit(step.waypoints, installationPathStop(step)) : 0);
      openPanel('installation');
    } else {
      selectInstallationStep(null);
      setMaintenanceFocusId(ref.featureId);
      openPanel('scene');
    }
  }

  const choose = useCallback((next: Selection | null) => {
    if (pending.current) return;
    setSelection(next);
  }, []);

  const cancelPreview = useCallback(() => {
    clearTimeout(previewTimer.current);
    previewSequence.current += 1;
    previewReady.current = '';
    setCandidate(null);
    setProvisional(null);
    setValidated(null);
    setPreviewing(false);
    setNotice('');
    setError('');
  }, []);

  const refreshSiteRules = useCallback((context: SiteRuleContext) => {
    if (context.contextVersion === contextVersion.current) return;
    cancelPreview();
    void loadStudy();
  }, [cancelPreview, loadStudy]);

  const refreshSession = studio.refresh;
  const isShared = !!connection?.serverUrl && canUseWorkspaces;
  const hasPreview = !!candidate || !!provisional || previewing;
  useEffect(() => {
    if (!isShared || !studyRevision) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function checkVersion() {
      try {
        if (pending.current || cadInFlight.current || document.visibilityState !== 'visible') return;
        const version = await request('studio_project_version', {});
        if (disposed || pending.current || cadInFlight.current) return;
        if (version.revisionId !== studyRevision || version.contextVersion !== (contextVersion.current ?? null)) {
          cancelPreview();
          if (hasPreview) setNotice('Revision hoặc quy tắc đã đổi trên Studio. Bản xem trước cũ đã được đóng.');
          void loadStudy();
        } else if (version.cadVersion !== cadVersion && !cadBusy) {
          setCadResult(null);
          void loadCad();
        }
      } catch (failure) {
        if (!disposed && typeof failure === 'object' && failure !== null && 'code' in failure && failure.code === 'unauthorized') {
          void refreshSession();
        }
      } finally {
        if (!disposed) timer = setTimeout(checkVersion, 3000);
      }
    }
    timer = setTimeout(checkVersion, 3000);
    return () => { disposed = true; clearTimeout(timer); };
  }, [isShared, studyRevision, cadVersion, cadBusy, hasPreview, cancelPreview, loadStudy, loadCad, refreshSession]);

  async function handleConflict(failure: unknown) {
    if (typeof failure === 'object' && failure !== null && 'code' in failure && /conflict|revision/i.test(String(failure.code))) {
      setCandidate(null);
      try { acceptStudy(await request('get_study', {})); }
      catch { /* Preserve the original conflict message. */ }
    }
    setError(errorMessage(failure));
  }

  function preview(operation: Operation) {
    if (!study || pending.current || cadInFlight.current) return;
    cancelPreview();
    setProvisional(operation);
    setPreviewing(true);
    const sequence = previewSequence.current;
    previewTimer.current = setTimeout(() => {
      const expectedRevisionId = study.revisionId;
      const expectedContextVersion = study.siteRuleContext?.contextVersion;
      const params = operation.kind === 'reroute'
        ? { expectedRevisionId, expectedContextVersion, routeId: operation.routeId, waypoints: operation.waypoints }
        : { expectedRevisionId, expectedContextVersion, operation };
      void request('preview_route', params).then((snapshot) => {
        if (sequence !== previewSequence.current) return;
        previewReady.current = JSON.stringify(operation);
        setValidated(operation);
        setCandidate(snapshot);
        setProvisional(null);
        setPreviewing(false);
      }, async (failure: unknown) => {
        if (sequence !== previewSequence.current) return;
        setProvisional(null);
        setPreviewing(false);
        setError(errorMessage(failure));
        if (typeof failure === 'object' && failure !== null && 'code' in failure &&
            (failure.code === 'revision_conflict' || failure.code === 'rule_context_conflict')) {
          try {
            const snapshot = await request('get_study', {});
            if (sequence === previewSequence.current) acceptStudy(snapshot);
          } catch { /* Preserve the original conflict message. */ }
        }
      });
    }, 120);
  }

  async function apply(operation: Operation) {
    if (!study || pending.current || cadInFlight.current || previewReady.current !== JSON.stringify(operation)) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await request('apply_design_change', { requestId: crypto.randomUUID(), expectedRevisionId: study.revisionId,
        expectedContextVersion: study.siteRuleContext?.contextVersion, operation });
      acceptStudy(result.study);
      cancelPreview();
      setNotice('Đã lưu ' + result.appliedRevisionId + ' và cập nhật các kiểm tra liên quan.');
      api.current?.getPanel('problems')?.api.setActive();
    } catch (failure) { await handleConflict(failure); }
    finally {
      pending.current = false;
      if (studyRefreshRequested.current) void loadStudy();
      else setBusy(false);
    }
  }

  function changeTheme() {
    const next = theme === 'graphite' ? 'daylight' : 'graphite';
    setTheme(next);
    localStorage.setItem('bess-theme', next);
  }

  const onReady = useCallback(({ api: dock }: DockviewReadyEvent) => {
    api.current = dock;
    restoreLayout(dock, layoutMode);
    const sync = () => {
      setVisibleRegions(dock.groups.filter((group) => group.api.isVisible).map((group) => group.id));
      persistLayout(dock, layoutMode);
    };
    sync();
    // Dockview owns this listener and keeps the API alive during React's effect replay.
    dock.onDidLayoutChange(sync);
  }, [layoutMode]);

  function openPanel(id: PanelId) {
    if (!api.current) return;
    if (id === 'c1review') openWorkspacePanel(api.current, 'agent', layoutMode);
    openWorkspacePanel(api.current, id, layoutMode);
  }

  function openDossier(id: string) {
    setDossierTarget((previous) => ({ id, sequence: (previous?.sequence ?? 0) + 1 }));
    openPanel('research');
  }

  function openC1(id:string, step:'Khảo sát'|'Bảng cáp'|'Kiểm tra'|'Đề xuất'='Bảng cáp') {
    setC1Target(previous=>({id,step,sequence:(previous?.sequence??0)+1}));
    openPanel('c1review');
  }

  function openArtifact(item: ChatArtifact) {
    if (moduleProject) {
      if (item.type === 'research') {
        openDossier(item.id);
      } else if (item.type === 'knowledge') {
        setKnowledgeTarget((previous) => ({ id: item.id, sequence: (previous?.sequence ?? 0) + 1 }));
        openPanel('knowledge');
      } else {
        const panel = item.partId ? 'scene' : item.type === 'simulation' || item.type === 'cooling' || item.panel === 'simulation' ? 'simulations'
          : item.type === 'revision' || item.panel === 'problems' ? 'problems' : 'scene';
        setModuleTarget((previous) => ({ sequence: (previous?.sequence ?? 0) + 1,
          coolingRunId: item.type === 'cooling' ? item.id : undefined,
          workflowId: item.workflowId ?? ((item.type === 'simulation' || item.type === 'module') && moduleProject.kind === 'design' ? item.id : undefined),
          selection: item.partId ? { kind: 'part', id: item.partId } : undefined }));
        openPanel(panel);
      }
      return;
    }
    if (item.type === 'knowledge') {
      setKnowledgeTarget((previous) => ({ id: item.id, sequence: (previous?.sequence ?? 0) + 1 }));
      openPanel('knowledge');
      return;
    }
    if (item.type === 'research') {
      openDossier(item.id);
      return;
    }
    if (item.type === 'simulation') {
      setSimulationTarget((previous) => ({ id: item.id, sequence: (previous?.sequence ?? 0) + 1 }));
      openPanel('simulations');
      return;
    }
    openPanel('problems');
    setRevisionTarget(item.revisionId || item.id);
  }

  function openKnowledgeTarget(target: NonNullable<KnowledgeNode['target']>) {
    const { type, id } = target;
    if (type === 'revision' || type === 'simulation' || type === 'research') {
      openArtifact({ type, id });
    } else if (type !== 'source') {
      openPanel(type === 'connection' ? 'diagram' : 'scene');
      choose({ kind: type, id });
    }
  }

  function toggleRegion(id: RegionId) {
    if (!api.current) return;
    const existing = api.current.getGroup(id);
    if (existing) existing.api.setVisible(!existing.api.isVisible);
    else ensureRegion(api.current, id);
  }

  const current = candidate ?? study;
  const issues = [...(current?.issues ?? []), ...(mechanical?.issues ?? []), ...(cad?.issues ?? [])];
  const totalErrors = issues.filter((item) => item.severity === 'error').length;
  const warnings = issues.filter((item) => item.severity === 'warning').length;
  const status = error || notice;
  const showDemo = useDemoWorkspace && !!study;
  const showDock = showDemo || !!moduleProject;
  const c1Steps = {cable:'Bảng cáp',checks:'Kiểm tra',thermal:'Kiểm tra',survey:'Khảo sát',proposal:'Đề xuất'} as const;
  const atlasPanels = {scene:'scene',installation:'installation',simulations:'simulations',knowledge:'knowledge',research:'research',chat:'agent'} as const;
  const destinations:Destination[] = showDock?[...Object.keys(c1Steps),...Object.entries(atlasPanels).filter(([,id])=>panelTitles[id]).map(([dest])=>dest)] as Destination[]:[];
  function openFromAtlas(dest:Destination) {
    setAtlasOpen(false);
    if(dest in c1Steps)openC1(dest==='thermal'?'e38-max':'dc-route-01',c1Steps[dest as keyof typeof c1Steps]);
    else openPanel(atlasPanels[dest as keyof typeof atlasPanels]);
  }

  const closeEngineering = () => {
    if (engineeringDirty && !window.confirm('Bỏ thay đổi chưa lưu để đóng workspace?')) return false;
    if (!connection?.serverUrl) localStorage.setItem('bess-start-view','tools');
    setEngineeringOpen(false);
    setEngineeringDirty(false);
    return true;
  };
  if (engineeringOpen && connection && !connection.serverUrl) return <BrowserHost skin={theme} onExit={closeEngineering} />;
  return <div className="studio" data-skin={theme}>
    {atlasOpen&&<ReferenceAtlas close={()=>setAtlasOpen(false)} navigate={openFromAtlas} available={destinations}/>}
    <header className="titlebar">
      <div className="brand"><div className="brand-mark" aria-hidden="true"><CircuitBoard size={21} strokeWidth={2.35} /></div><span>BESS Design Studio</span></div>
      {(showDemo || moduleProject) && <><span className="title-divider" aria-hidden="true" /><div className="title-project">
        <h1 title={moduleProject?.title ?? study?.title}>{moduleProject?.title ?? study?.title}</h1>
        {showDemo && <span className="project-id mono" title={study.studyId}>{study.studyId}</span>}
        {moduleProject && moduleProject.role !== 'viewer' && <form key={moduleProject.title} onSubmit={async (event) => {
          event.preventDefault();
          const title = String(new FormData(event.currentTarget).get('title') ?? '').trim();
          if (!title || title === moduleProject.title) return;
          try { await request('studio_rename_project', { projectId: moduleProject.id, title }); studio.refreshProjects(); }
          catch (failure) { setError(errorMessage(failure)); }
        }}><input name="title" aria-label="Đổi tên dự án" placeholder="Đổi tên dự án" maxLength={200} /></form>}
      </div></>}
      <div className="title-actions">
        <button className="button" type="button" aria-pressed={engineeringOpen} disabled={!canUseWorkspaces} title={!canUseWorkspaces?'Mở một dự án có quyền truy cập để vào workspace':undefined} onClick={() => {
          if (engineeringOpen) closeEngineering();
          else {if (!connection?.serverUrl) localStorage.setItem('bess-start-view','design');setEngineeringOpen(true);}
        }}><DraftingCompass size={15} />{engineeringOpen ? 'Công cụ Studio' : 'Workspace thiết kế'}</button>
        {connection?.user && !engineeringDirty && <ProjectManager studio={studio} />}
        {showDemo && <span className="tag demo">DỮ LIỆU GIẢ LẬP</span>}
        {showDemo && <span className="revision-label" title={study.revisionId}><span className="status-dot" /> Nền 40HC · r{study.revisionNumber}</span>}
        <div className="layout-tools" role="group" aria-label="Bố cục vùng làm việc">
          <button type="button" className="icon-button" title="Cài đặt bố cục" aria-label="Cài đặt bố cục" popoverTarget="workbench-layout" disabled={!showDock}><LayoutDashboard size={16} /></button>
          {toggleRegions.map(({ id, Icon }) => <button key={id} type="button" className="icon-button" aria-label={dockRegions[id].label}
            title={dockRegions[id].label} aria-pressed={visibleRegions.includes(id)} disabled={!showDock} onClick={() => toggleRegion(id)}>
            <Icon size={16} />
          </button>)}
        </div>
        <section id="workbench-layout" popover="auto" className="workbench-popover layout-menu" aria-label="Cài đặt bố cục">
          <header><h2>Cài đặt bố cục</h2><button type="button" className="icon-button" popoverTarget="workbench-layout" popoverTargetAction="hide" aria-label="Đóng cài đặt bố cục"><X size={16} /></button></header>
          <label>Tab<select value={defaultPanel} onChange={(event) => setDefaultPanel(event.target.value as PanelId)}>
            {Object.entries(panelTitles).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
          </select></label>
          <label>Vùng khi mở tab<select key={defaultPanel} defaultValue={regionOf(defaultPanel, layoutMode)}
            onChange={(event) => setDefaultRegion(defaultPanel, event.target.value as RegionId, layoutMode)}>
            {Object.entries(dockRegions).map(([id, region]) => <option value={id} key={id}>{region.label}</option>)}
          </select></label>
          <button type="button" className="button" onClick={() => { if (api.current) defaultLayout(api.current, layoutMode); }}><RotateCcw size={15} /> Đặt lại bố cục</button>
        </section>
        <button type="button" className="icon-button" title="Đổi giao diện" aria-label={theme === 'graphite' ? 'Chuyển giao diện sáng' : 'Chuyển giao diện tối'} onClick={changeTheme}>{theme === 'graphite' ? <Sun size={17} /> : <Moon size={17} />}</button>
        <AccountMenu account={account} studio={studio} catalog={catalog} />
      </div>
    </header>
    {engineeringOpen && selectedProject && <ProjectWorkspace key={selectedProject.id} project={selectedProject} onProjects={()=>document.getElementById(projectManagerId)?.showPopover()} actorId={connection?.user?.id} onDirty={setEngineeringDirty}
      chat={<ChatPanel studio={studio} catalog={catalog} openArtifact={item=>{if(closeEngineering())openArtifact(item);}}
        openResearch={()=>{if(closeEngineering())openPanel('research');}} />} />}
    <div className="workspace-shell" style={engineeringOpen ? {display:'none'} : undefined}>
      <nav className="activity-rail" aria-label="Các bảng kỹ thuật">
        <button className="rail-button" type="button" aria-label="Danh mục 224 chức năng" title="Danh mục 224 chức năng" onClick={()=>setAtlasOpen(true)}><ClipboardList size={20} strokeWidth={1.65}/></button>
        {docks.filter(({ id }) => panelTitles[id] && pinned.has(id)).map(({ id, Icon }) => <button key={id} className="rail-button" aria-label={panelTitles[id]} type="button" title={panelTitles[id]} disabled={!showDock}
          onClick={() => openPanel(id)}><Icon size={20} strokeWidth={1.65} />{id === 'problems' && totalErrors > 0 && <span className="rail-alert" />}</button>)}
        <button className="rail-button" type="button" aria-label="Thêm công cụ" title="Thêm công cụ" popoverTarget="workspace-tools"><Ellipsis size={20} /></button>
        <section id="workspace-tools" popover="auto" className="workbench-popover workspace-tools" aria-label="Thêm công cụ">
          {docks.filter(({ id }) => panelTitles[id] && !pinned.has(id)).map(({ id, Icon }) =>
            <button key={id} type="button" popoverTarget="workspace-tools" popoverTargetAction="hide" onClick={() => openPanel(id)}>
              <Icon size={16} />{panelTitles[id]}</button>)}
        </section>
      </nav>
      <main className="workspace-main">
        {moduleProject && error && <p role="alert" className="global-message error">{error}</p>}
        {moduleProject ? <ModuleWorkspace key={moduleProject.id} project={moduleProject} theme={theme} target={moduleTarget}
          onRevision={setModuleRevision} openModel={() => openPanel('scene')} openDiagram={() => openPanel('diagram')} openChat={() => openPanel('agent')}>
          {(panels, knowledgeScope) => <ModuleWorkspaceDock onReady={onReady} panels={{ ...panels,
            c1review: <C1ReviewPanel key={moduleProject.id} projectId={moduleProject.id} projectRole={moduleProject.role} target={c1Target}/>,
            agent: <ChatPanel studio={studio} catalog={catalog} openArtifact={openArtifact} openResearch={() => openPanel('research')}
              focusComposer={moduleProject.kind === 'design'} />,
            research: moduleRevision && <ResearchPanel key={dossierTarget?.sequence} revisionId={moduleRevision} account={account.status}
              refreshAccount={account.refresh} initialDossierId={dossierTarget?.id} />,
            knowledge: moduleRevision && <KnowledgePanel revisionId={knowledgeScope?.expectedRevisionId ?? moduleRevision} draft={knowledgeScope}
              focus={knowledgeTarget} openTarget={(target) => {
              const { id, type } = target;
              if (type === 'research' || type === 'simulation' || type === 'revision') openArtifact({ id, type, workflowId: target.workflowId });
              else if (type !== 'source') {
                setModuleTarget((previous) => ({ sequence: (previous?.sequence ?? 0) + 1,
                  workflowId: target.workflowId, selection: { kind: type, id } }));
                openPanel(type === 'connection' ? 'diagram' : 'scene');
              }
            }} />,
          }} />}
        </ModuleWorkspace> : showDemo ? <>
          {status && <div className={'global-message' + (error ? ' error' : '')} role={error ? 'alert' : 'status'}><span>{status}</span><button type="button" className="icon-button dismiss-message" aria-label="Đóng thông báo" onClick={() => { setError(''); setNotice(''); }}>×</button></div>}
          <div className="dock-stage">
            <WorkspaceDock onReady={onReady} workspace={{ study, candidate, provisional, validated, previewing, selection, choose, theme, busy: busy || cadWriting, preview, apply, cancelPreview, standards, loadingStandards, standardsError, loadStandards, refreshSiteRules,
              mechanical, mechanicalBusy, mechanicalError: engineeringError, selectScenario, updateInstallationOrder, installationOrderCustomized: !!scenario.order, installationStepId,
              selectInstallationStep, installationProgress, setInstallationProgress, maintenanceFocusId, focusMechanical,
              cad: { result: cad, pending: cadBusy, locked: busy || !!candidate || !!provisional || previewing, error: cadError, notice: cadNotice,
                cancelDesignPreview: !cadBusy && (candidate || provisional || previewing) ? cancelPreview : undefined,
                refresh: () => { void loadCad(); }, act: (action) => { void actOnCad(action); } }, focusCad, account, studio, catalog,
              openResearch: () => openPanel('research'), openArtifact, dossierTarget, simulationTarget, revisionTarget,
              knowledgeTarget, openKnowledgeTarget, openC1, c1Target,
              closeRevisionTarget: () => setRevisionTarget(undefined) }} />

            
          </div>
        </> : <div className="startup-state">
          {connection?.projectId && connection.user && !selectedProject
            ? <><LoaderCircle className="loading-icon" size={25} /><h1>Đang mở dự án</h1>
              {studio.projectError && <><p role="alert">{studio.projectError}</p><button type="button" className="button" onClick={studio.refreshProjects}>Thử lại</button></>}</>
            : connection && !canUseWorkspaces
            ? <><CircuitBoard size={29} /><h1>{connection.user ? 'Chọn dự án Studio' : 'Đăng nhập Studio'}</h1>
              <button type="button" className="button primary" popoverTarget={connection.user ? projectManagerId : accountMenuId}>
                {connection.user ? 'Chọn hoặc tạo dự án' : 'Mở tài khoản'}</button></>
            : busy ? <><LoaderCircle className="loading-icon" size={25} /><h1>Đang mở workspace</h1><p role="status">Đang tải dữ liệu kỹ thuật.</p></> :
            <><CircuitBoard size={29} /><h1>Chưa mở được workspace</h1><p role="alert">{error}</p><button type="button" className="button primary" onClick={() => { void loadStudy(); }}>Thử lại</button></>}
        </div>}
      </main>
    </div>
    <footer className="statusbar"><span><span className={'status-dot ' + (showDemo || moduleProject ? '' : 'offline')} />
      {showDemo || moduleProject ? connection?.serverUrl ? 'Studio kết nối' : 'Python core cục bộ' : 'Chưa mở dự án'}</span>
      {showDemo && <><button type="button" onClick={() => openPanel('problems')}>{totalErrors} lỗi · {warnings} cảnh báo</button><span className="status-spacer" /><span className="mono" role="status">{previewing ? 'ĐANG KIỂM' : candidate ? 'XEM TRƯỚC' : study.revisionId}</span><span>SI · m, V, W</span></>}
    </footer>
  </div>;
}
