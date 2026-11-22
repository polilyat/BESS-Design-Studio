import { DockviewReact, themeAbyss, type DockviewReadyEvent, type IWatermarkPanelProps } from 'dockview-react';
import { createContext, useContext, useState, type ComponentProps } from 'react';
import type { ChatGPTCatalog, StudioAccount, useChatGPTAccount } from '../features/account';
import type { CadControls } from '../features/cad/CadPanel';
import { ChatPanel } from '../features/chat/ChatPanel';
import { C1ReviewPanel, ReviewChat, type ReviewFocus } from '../features/c1-review';
import type { ChatArtifact } from '../features/chat/contracts';
import { CableTable, Explorer, Problems, Standards } from '../features/design/WorkPanels';
import { RevisionProblems } from '../features/design/RevisionProblems';
import { ElectricalDiagram } from '../features/electrical/ElectricalDiagram';
import { RouteInspector } from '../features/electrical/RouteInspector';
import { EngineeringPanel } from '../features/engineering/EngineeringPanel';
import { KnowledgePanel } from '../features/knowledge/KnowledgePanel';
import type { KnowledgeNode } from '../features/knowledge/contracts';
import { ResearchPanel } from '../features/research/ResearchPanel';
import { ContainerScene } from '../features/scene/ContainerScene';
import { SimulationsPanel } from '../features/simulation/SimulationsPanel';
import type { Issue, MechanicalResult, Operation, Selection, SiteRuleContext, Snapshot, Standard } from '../desktop';
import { dockRegions, ensureRegion, type RegionId } from './workspaceLayout';

export type Theme = 'graphite' | 'daylight';
export type Workspace = {
  study: Snapshot; candidate: Snapshot | null; selection: Selection | null; choose: (selection: Selection | null) => void;
  theme: Theme; busy: boolean; preview: (operation: Operation) => void;
  provisional: Operation | null; validated: Operation | null; previewing: boolean;
  apply: (operation: Operation) => Promise<void>; cancelPreview: () => void;
  standards: Standard[]; loadingStandards: boolean; standardsError: string; loadStandards: () => void;
  refreshSiteRules: (context: SiteRuleContext) => void;
  mechanical: MechanicalResult | null; mechanicalBusy: boolean; mechanicalError: string;
  selectScenario: (id: string) => void; updateInstallationOrder: (stepIds: string[]) => void;
  installationOrderCustomized: boolean;
  installationStepId: string | null; selectInstallationStep: (id: string | null) => void;
  installationProgress: number; setInstallationProgress: (progress: number) => void;
  maintenanceFocusId: string | null;
  focusMechanical: (issue: Issue) => void;
  cad: CadControls;
  focusCad: () => void;
  openC1: (asset:string) => void;
  c1Target?: { id:string; sequence:number; step?:'Khảo sát'|'Bảng cáp'|'Kiểm tra'|'Đề xuất' };
  account: ReturnType<typeof useChatGPTAccount>;
  studio: StudioAccount;
  catalog: ChatGPTCatalog;
  openArtifact: (item: ChatArtifact) => void;
  openResearch: () => void;
  dossierTarget?: { id: string; sequence: number };
  simulationTarget?: { id: string; sequence: number };
  revisionTarget?: string;
  knowledgeTarget?: { id: string; sequence: number };
  openKnowledgeTarget: (target: NonNullable<KnowledgeNode['target']>) => void;
  closeRevisionTarget: () => void;
};

const WorkspaceContext = createContext<Workspace | null>(null);
const ReviewContext = createContext<{ focus:ReviewFocus|null; setFocus:(next:ReviewFocus|null)=>void }|null>(null);

function useWorkspace() {
  const workspace = useContext(WorkspaceContext);
  if (!workspace) throw new Error('Workspace context unavailable');
  return workspace;
}

function EngineeringDock({ kind }: { kind: 'drawings' | 'bom' | 'installation' }) {
  const workspace = useWorkspace();
  return <EngineeringPanel {...workspace} kind={kind} busy={workspace.mechanicalBusy} error={workspace.mechanicalError}
    refresh={workspace.cad.refresh} />;
}

const panelComponents = {
  c1review: () => {
    const { studio, c1Target } = useWorkspace();
    const review = useContext(ReviewContext)!;
    const projectId = studio.connection?.projectId ?? undefined;
    const role=studio.projects.find(p=>p.id===projectId)?.role;
    return <C1ReviewPanel key={projectId??'local'} projectId={projectId} projectRole={role} target={c1Target} onFocus={review.setFocus}/>;
  },
  explorer: () => <Explorer {...useWorkspace()} />,
  diagram: () => {
    const workspace = useWorkspace();
    const current = workspace.selection?.id;
    const asset = current && ['rack-05-dc-plus','pcs-01-dc-plus','pcs-01-dc-minus'].includes(current) ? current : 'dc-route-01';
    return <div className="c1-electrical-dock"><div className="c1-dock-action"><button className="button" onClick={()=>workspace.openC1(asset)}>Định vị trong thiết kế C1 →</button></div>
      <div><ElectricalDiagram {...workspace} study={workspace.candidate ?? workspace.study} provisional={workspace.provisional} /></div></div>;
  },
  scene: () => {
    const workspace = useWorkspace();
    return <ContainerScene {...workspace} cadResult={workspace.cad.result}
      study={workspace.candidate ?? workspace.study} proposed={!!workspace.candidate || !!workspace.provisional} provisional={workspace.provisional} />;
  },
  inspector: () => <RouteInspector {...useWorkspace()} />,
  problems: () => {
    const workspace = useWorkspace();
    if (workspace.revisionTarget) return <RevisionProblems key={workspace.revisionTarget} revisionId={workspace.revisionTarget} close={workspace.closeRevisionTarget} />;
    const study = workspace.candidate ?? workspace.study;
    return <Problems {...workspace} study={{ ...study, issues: [...study.issues, ...(workspace.mechanical?.issues ?? []), ...(workspace.cad.result?.issues ?? [])] }}
      proposed={!!workspace.candidate} previewing={workspace.previewing} onMechanicalFocus={workspace.focusMechanical} onCadFocus={workspace.focusCad} />;
  },
  cables: () => {
    const workspace = useWorkspace();
    return <CableTable {...workspace} study={workspace.candidate ?? workspace.study} openC1={workspace.openC1} />;
  },
  simulations: () => {
    const { simulationTarget } = useWorkspace();
    return <SimulationsPanel target={simulationTarget} />;
  },
  drawings: () => <EngineeringDock kind="drawings" />,
  bom: () => <EngineeringDock kind="bom" />,
  installation: () => <EngineeringDock kind="installation" />,
  knowledge: () => {
    const { study, knowledgeTarget, openKnowledgeTarget } = useWorkspace();
    return <KnowledgePanel revisionId={study.revisionId} contextVersion={study.siteRuleContext?.contextVersion}
      focus={knowledgeTarget} openTarget={openKnowledgeTarget} />;
  },
  research: () => {
    const { study, busy, refreshSiteRules, account, dossierTarget } = useWorkspace();
    return <ResearchPanel revisionId={study.revisionId} designBusy={busy} onSiteRuleContextChange={refreshSiteRules}
      key={dossierTarget?.sequence} initialDossierId={dossierTarget?.id} account={account.status} refreshAccount={account.refresh} />;
  },
  agent: () => {
    const { studio, catalog, openArtifact, openResearch } = useWorkspace();
    const review = useContext(ReviewContext);
    if (review?.focus && !studio.connection?.serverUrl) return <ReviewChat focus={review.focus}/>;
    return <ChatPanel studio={studio} catalog={catalog} openArtifact={openArtifact} openResearch={openResearch} />;
  },
  standards: () => {
    const { standards, loadingStandards, standardsError, loadStandards } = useWorkspace();
    return <Standards records={standards} loading={loadingStandards} error={standardsError} refresh={loadStandards} />;
  },
};

function DockPlaceholder({ containerApi, group }: IWatermarkPanelProps) {
  const id = group?.id as RegionId | undefined;
  const label = id && Object.hasOwn(dockRegions, id) ? dockRegions[id].label : 'Vùng làm việc';
  return <div className="dock-placeholder"><strong>{label}</strong><span>Kéo tab vào đây</span>
    {group && id && !Object.hasOwn(dockRegions, id) && <button type="button" className="button quiet"
      onClick={() => containerApi.removeGroup(group)}>Đóng vùng trống</button>}
  </div>;
}

export function WorkspaceDock({ workspace, onReady }: { workspace: Workspace; onReady: (event: DockviewReadyEvent) => void }) {
  const [focus,setFocus] = useState<ReviewFocus|null>(null);
  return <ReviewContext.Provider value={{focus,setFocus}}><WorkspaceContext.Provider value={workspace}>
    <DockArea components={panelComponents} onReady={onReady} />
  </WorkspaceContext.Provider></ReviewContext.Provider>;
}

export function DockArea({ components, onReady }: Pick<ComponentProps<typeof DockviewReact>, 'components' | 'onReady'>) {
  return <DockviewReact className="workbench-dock" theme={themeAbyss} components={components} onReady={onReady}
      closeEmptyGroups={false} noPanelsOverlay="emptyGroup" watermarkComponent={DockPlaceholder}
      keyboardNavigation dndStrategy="pointer"
      getTabContextMenuItems={({ panel, api: dock }) => [
        ...Object.entries(dockRegions).map(([id, region]) => ({
          label: 'Chuyển đến ' + region.label.toLowerCase(),
          disabled: panel.group.id === id,
          action: () => {
            const group = ensureRegion(dock, id as RegionId);
            if (!group.api.isVisible) group.api.setVisible(true);
            panel.api.moveTo({ group });
          },
        })), 'separator', 'close', 'closeOthers',
      ]} />;
}
