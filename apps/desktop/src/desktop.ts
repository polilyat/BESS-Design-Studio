import { invoke } from '@tauri-apps/api/core';
import type { ChatGPTModel, ProjectKind, ProjectMember, StudioConnection, StudioHostRuntime, StudioProject, StudioUser } from './features/account';
import type { ChatAttachment, ChatEffort, ChatEvent, ChatRun, ChatSnapshot, ClarificationAnswer } from './features/chat/contracts';
import type { DraftKnowledgeScope, KnowledgeDocument, KnowledgeSnapshot } from './features/knowledge/contracts';
import type { CatalogEntry, ModuleChange, ModuleControlArtifacts, ModuleState, SampleEndpointEdit } from './features/module-design/contracts';

export type Point = [number, number, number];
export type Selection = { kind: 'part' | 'port' | 'connection' | 'route'; id: string };
export type Part = {
  id: string; label: string; kind: string; position: Point; size: Point; parentId?: string | null; cellShape?: 'box' | 'cylinder';
  componentVersion?: string;
  cad?: { material: string; source: string; netId?: string; terminalUp?: 'positive' | 'negative' };
};
export type Port = { id: string; partId: string; label: string; domain: string; polarity: string; position: Point; required: boolean };
export type Connection = { id: string; label: string; fromPortId: string | null; toPortId: string | null; domain: string };
export type Route = {
  id: string; connectionId: string; label: string; points: Point[]; lengthM: number | null;
  resistanceOhm: number | null; voltageDropV: number | null; lossW: number | null; needsReroute: boolean;
};
export type Issue = {
  id: string; ruleId: string; severity: 'error' | 'warning' | 'info'; entityId: string; portId?: string | null;
  message: string; source: string; revisionId: string; verdict: 'fail' | 'insufficient' | 'pass';
  regulation?: RegulationReference | null;
  cad?: { obstacleId: string; volumeM3: number } | null;
  mechanical?: {
    kind: 'maintenance' | 'installation'; featureId: string; obstacleIds: string[];
    geometry?: GeometryMode | null; contact?: MechanicalContact | null; overlapM3?: number | null;
  } | null;
};
export type ElectricalRuleResult = {
  id: string; label: string; tags: string[]; status: 'fail' | 'insufficient' | 'pass' | 'not_applicable'; issueCount: number;
};
export type Snapshot = {
  studyId: string; title: string; revisionId: string; revisionNumber: number;
  parts: Part[]; ports: Port[]; connections: Connection[]; routes: Route[]; issues: Issue[];
  electricalRules?: ElectricalRuleResult[];
  siteRuleContext?: SiteRuleContext | null;
};
export type Standard = { id: string; title: string; authority: string; edition: string; scope: string; url: string; evidence: string; category: string };
export type CadAsset = { partId: string; fileName: string; sha256: string; rotationDeg: number; fixture?: boolean };
export type CadMesh = { partId: string; positions: number[]; indices: number[];
  surfaceColors?: { start: number; count: number; color: number }[] };
export type CadViewId = 'top' | 'front' | 'right';
export type CadProjection = Record<string, [number, number][][]>;
export type CadResult = {
  revisionId: string; cadVersion: number; assets: CadAsset[]; meshes: CadMesh[]; issues: Issue[];
  checkedPairs: number; candidatePairs: number; cadPairs: number; contacts: number;
  projections?: Partial<Record<CadViewId, CadProjection>>;
};
export type CadReportFormat = 'pdf' | 'dxf' | 'csv';
export type GeometryMode = 'step' | 'envelope';
export type MechanicalPathStop = { segmentIndex: number; fraction: number };
export type MechanicalContact = MechanicalPathStop & { point: Point; resolutionM: number };
export type MechanicalBox = { min: Point; max: Point };
export type MaintenanceZone = MechanicalBox & {
  id: string; label: string; partId: string; obstacleIds: string[]; verdict: 'pass' | 'fail' | 'insufficient';
  geometry?: GeometryMode | null; overlapM3?: number | null; analysisError?: string | null;
};
export type InstallationStep = {
  id: string; label: string; partId: string; state: 'ready' | 'blocked' | 'waiting' | 'unverified';
  obstacleIds: string[]; missingStepIds: string[]; presentPartIds: string[];
  waypoints: Point[]; swept: MechanicalBox[]; stopAt?: Point | null;
  stopSegmentIndex?: number | null; stopFraction?: number | null;
  geometry?: GeometryMode | null; contact?: MechanicalContact | null; analysisError?: string | null;
};
export type MechanicalResult = {
  fixtureId: string; revisionId: string; cadVersion: number; geometryMode: GeometryMode; scenarioId: string; source: string;
  scenarios: { id: string; label: string; description: string }[];
  initialPartIds: string[]; maintenance: MaintenanceZone[]; installation: InstallationStep[]; issues: Issue[];
  bom: { code: string; label: string; material: string; quantity: number; partIds: string[]; unit: string }[];
  drawing: { views: { id: string; label: string; horizontalAxis: 'x' | 'z'; verticalAxis: 'y' | 'z';
    bounds: { min: [number, number]; max: [number, number] };
    parts: { partId: string; label: string; kind: string; x: number; y: number; width: number; height: number }[] }[] };
};
export type ResearchSite = { country: string; administrativeArea: string; locality?: string; facilityType: string };
export type RegulationReference = {
  sourceTitle: string; sourceUrl: string; sourceId: string; clause: string; dossierId: string;
  dossierVersion: number; ruleVersion: number | string; authority?: string | null; sourcePage?: number | null;
};
export type SiteRule = {
  id: string; label: string; sourceId: string; clause: string; sourceTitle: string; sourceUrl: string;
  state: 'available' | 'active' | 'suspended'; reason?: string | null; authority?: string | null;
  packetState?: 'missing' | 'current' | 'stale' | null; packetRevisionId?: string | null;
};
export type SiteRuleContext = {
  dossierId: string | null; dossierVersion: number | null; contextVersion: string; rules: SiteRule[]; site?: ResearchSite | null;
};
export type ResearchSource = {
  id: string; title: string; url: string; authority: string; edition: string; scope: string; category: string;
  status: 'fetched' | 'unavailable' | 'catalog'; official: boolean;
  requestedUrl?: string | null; excerpt?: string | null; fetchedAt?: string | null;
  sha256?: string | null; evidence?: string | null; detail?: string | null;
  locator?: string | null; digestScope?: 'response-body' | 'response-body-prefix' | null;
  page?: number | null; catalogUrl?: string | null;
  review?: { decision: 'approved' | 'rejected'; clause?: string | null; note?: string | null; reviewedAt: string } | null;
  appliedAt?: string | null;
};
export type ResearchDossier = {
  id: string; version: number; status: 'queued' | 'running' | 'reviewable' | 'failed' | 'interrupted';
  site: ResearchSite; plan: string[]; queries: string[]; sources: ResearchSource[];
  issues: string[]; createdAt: string; updatedAt: string; summary?: string | null;
  initialQuestion?: string; messages?: { role: 'user' | 'assistant'; text: string }[];
  replyPending?: boolean; replyError?: string;
};
export type ChatGPTStatus = {
  state: 'signed_out' | 'authorizing' | 'connected' | 'plan_unavailable' | 'error' | 'unavailable';
  connected: boolean; planUsageEnabled: boolean; account: { name: string | null; email: string | null } | null;
  accounts: { id: string; name: string | null; email: string | null; active: boolean; connected: boolean; planUsageEnabled: boolean }[];
  message: string | null; revocationPending?: boolean;
};
export type Solver = 'pybamm' | 'openfoam' | 'simscape';
export type SolverSeries = { id: string; label: string; xUnit: string; yUnit: string; points: [number, number][] };
export type SolverResult = {
  solver: Solver | 'scipy' | 'ngspice' | 'ngspice-openfoam'; solverVersion: string; fixtureId: string;
  runtime?: { moduleBlock?: string; breakerBlock?: string };
  thermalCells?: { id: string; label: string; position: Point; size: Point }[];
  provenance: { title: string; url: string }[];
  metrics: { label: string; value: number | string; unit: string }[];
  checks: { id: string; label: string; status: 'pass' | 'fail' | 'insufficient'; detail: string }[];
  series: SolverSeries[];
};
type RunIdentity = { id: string; solver: Solver; startedAt: string; studyRevisionId: string };
export type SimulationRun = RunIdentity & (
  | { state: 'running' }
  | { state: 'failed'; error: string; finishedAt: string }
  | { state: 'completed'; result: SolverResult; inputSha256: string; finishedAt: string }
);
export type Operation =
  | { kind: 'reroute'; routeId: string; waypoints: Point[] }
  | { kind: 'set_endpoint'; connectionId: string; end: 'from' | 'to'; portId: string | null };

type Calls = {
  get_c1_review: { params: { projectId?:string }; result: import('./shared/c1Review').C1Review };
  preview_c1_review: { params: import('./shared/c1Review').C1Changes & { projectId?:string; expectedRevision:number }; result: import('./shared/c1Review').C1Review };
  save_c1_review: { params: import('./shared/c1Review').C1Changes & { projectId?:string; expectedRevision: number }; result: import('./shared/c1Review').C1Review };
  check_c1_review: { params: { projectId?:string; expectedRevision: number }; result: import('./shared/c1Review').C1Review };
  decide_c1_review: { params: { projectId?:string; expectedRevision: number; decision: 'approve' | 'hold'; note: string; expectedDecision: import('./shared/c1Review').Decision | null }; result: import('./shared/c1Review').C1Review };
  export_c1_review: { params: { projectId?:string; expectedRevision: number; format: 'dxf' | 'html' }; result: { filename:string; content:string } };
  get_study: { params: Record<string, never>; result: Snapshot };
  get_revision: { params: { revisionId: string; projectId?: string }; result: Snapshot };
  get_cad: { params: { expectedRevisionId: string; projectId?: string; workflowId?: string; meshOnly?: boolean }; result: CadResult };
  studio_export_module_step: { params: { projectId: string; workflowId: string; expectedRevisionId: string; packId?: string };
    result: { filename: string; encoding: 'base64'; content: string } };
  studio_export_concept: { params: {
    projectId: string; workflowId: string; expectedRevisionId: string; draftHash: string; format: 'step' | 'pdf' | 'dxf';
  }; result: { filename: string; encoding: 'base64'; content: string; sha256: string } };
  studio_concept_catalog: { params: { projectId: string; query?: string }; result: { items: CatalogEntry[] } };
  studio_component_geometry: { params: { projectId: string; version: string }; result: { mesh: CadMesh | null } };
  studio_concept_knowledge: { params: DraftKnowledgeScope; result: KnowledgeSnapshot };
  studio_publish_component: { params: { projectId: string; version: string }; result: CatalogEntry };
  studio_render_powerstack: {
    params: { projectId: string; workflowId: string; expectedRevisionId: string; packId: string };
    result: { queued?: boolean; status?: string; error?: string };
  };
  studio_render_status: {
    params: { projectId: string; workflowId: string; expectedRevisionId: string; packId: string };
    result: { status: string; error?: string; folder?: string; image?: string };
  };
  load_step_fixture: { params: { expectedRevisionId: string; expectedCadVersion: number; variant?: 'clash' | 'clear' }; result: CadResult };
  remove_step: { params: { expectedRevisionId: string; expectedCadVersion: number; partId: string }; result: CadResult };
  get_engineering: { params: { expectedRevisionId: string; expectedCadVersion: number; scenarioId?: string; installationOrder?: string[] }; result: MechanicalResult };
  preview_route: {
    params: { expectedRevisionId: string; expectedContextVersion?: string } & ({ routeId: string; waypoints: Point[] } | { operation: Extract<Operation, { kind: 'set_endpoint' }> });
    result: Snapshot;
  };
  apply_design_change: {
    params: { requestId: string; expectedRevisionId: string; expectedContextVersion?: string; operation: Operation };
    result: { appliedRevisionId: string; study: Snapshot };
  };
  get_standards: { params: Record<string, never>; result: Standard[] };
  get_knowledge: { params: Record<string, never>; result: KnowledgeSnapshot };
  get_knowledge_document: { params: { nodeId: string }; result: KnowledgeDocument };
  open_knowledge_source: { params: { nodeId: string }; result: void };
  get_simulations: { params: Record<string, never>; result: SimulationRun[] };
  get_simulation_result: { params: { runId: string }; result: SimulationRun };
  start_simulation: { params: { solver: Solver }; result: SimulationRun };
  get_research: { params: Record<string, never>; result: ResearchDossier[] };
  get_site_rule_context: { params: Record<string, never>; result: SiteRuleContext };
  set_site_rule_dossier: { params: { dossierId: string | null; expectedContextVersion: string }; result: SiteRuleContext };
  set_site_rule_enabled: { params: { ruleId: string; enabled: boolean; expectedContextVersion: string }; result: SiteRuleContext };
  record_site_rule_packet: { params: { ruleId: string; expectedContextVersion: string; expectedRevisionId: string }; result: SiteRuleContext };
  start_research: { params: ResearchSite & { useChatGPT?: boolean; question?: string }; result: ResearchDossier };
  get_research_activity: { params: { dossierId: string }; result: { action: string; at: string }[] };
  send_research_message: { params: { dossierId: string; text: string }; result: ResearchDossier };
  review_research: {
    params: { dossierId: string; expectedVersion: number; sourceId: string; decision: 'approved' | 'rejected'; clause?: string; note?: string };
    result: ResearchDossier;
  };
  apply_research: { params: { dossierId: string; expectedVersion: number; sourceId: string }; result: ResearchDossier };
  open_research_source: { params: { dossierId: string; sourceId: string }; result: null };
  get_chatgpt: { params: Record<string, never>; result: ChatGPTStatus };
  start_chatgpt: { params: { accountId?: string; newAccount?: boolean }; result: ChatGPTStatus };
  sign_out_chatgpt: { params: { accountId?: string }; result: ChatGPTStatus };
  select_chatgpt_account: { params: { accountId: string }; result: ChatGPTStatus };
  list_chatgpt_models: { params: Record<string, never>; result: ChatGPTModel[] };
  studio_connection: { params: Record<string, never>; result: StudioConnection };
  studio_host_runtime: { params: Record<string, never>; result: StudioHostRuntime | null };
  studio_connect: { params: { serverUrl: string; username: string; password: string }; result: StudioConnection };
  studio_activate: { params: { serverUrl: string; code: string; password: string }; result: StudioConnection };
  studio_reset_password: { params: { serverUrl: string; code: string; password: string }; result: StudioConnection };
  studio_sign_out: { params: { forgetServer?: boolean }; result: StudioConnection };
  studio_change_password: { params: { currentPassword: string; newPassword: string }; result: StudioConnection };
  studio_projects: { params: Record<string, never>; result: StudioProject[] };
  studio_create_project: { params: { title?: string; kind?: ProjectKind }; result: StudioConnection & { project: StudioProject } };
  studio_rename_project: { params: { projectId: string; title: string }; result: { title: string } };
  studio_get_module_controls: { params: { projectId: string; workflowId: string }; result: ModuleControlArtifacts };
  studio_get_module_heat: { params: { projectId: string; workflowId: string }; result: unknown };
  studio_get_cooling: { params: { projectId: string; runId: string }; result: import('./features/module-design/contracts').ModuleCoolingRun };
  studio_select_project: { params: { projectId: string }; result: StudioConnection };
  studio_get_module: { params: { projectId: string; workflowId?: string }; result: ModuleState };
  studio_change_module: { params: ModuleChange & { projectId: string }; result: ModuleState };
  studio_create_electrical_sample: { params: { projectId: string; expectedRevisionId: string }; result: ModuleState };
  studio_preview_sample_endpoint: { params: SampleEndpointEdit; result: Snapshot };
  studio_apply_sample_endpoint: { params: SampleEndpointEdit; result: ModuleState };
  studio_project_version: { params: Record<string, never>; result: { revisionId: string; cadVersion: number; contextVersion: string | null } };
  studio_admin_project_members: { params: { projectId: string }; result: ProjectMember[] };
  studio_admin_remove_project_member: { params: { projectId: string; userId: string }; result: { removed: boolean } };
  studio_admin_users: { params: Record<string, never>; result: StudioUser[] };
  studio_admin_invite: { params: { username: string; role?: string; projectId?: string }; result: { user: StudioUser; code: string } };
  studio_admin_reset: { params: { userId: string }; result: { code: string } };
  studio_chat: { params: { projectId: string; beforeSeq?: number }; result: ChatSnapshot };
  studio_send: { params: { projectId: string; clientMessageId: string; text: string; model?: string; effort?: ChatEffort;
    useHostWorker?: boolean; attachments?: ChatAttachment[] }; result: ChatRun };
  studio_events: { params: { projectId: string; afterSeq: number }; result: ChatEvent[] };
  studio_stop: { params: { projectId: string; runId: string }; result: ChatRun };
  studio_answer_clarification: { params: ClarificationAnswer & { projectId: string; runId: string; questionId: string }; result: ChatRun };
  studio_retry: { params: { projectId: string; runId: string; model?: string; effort?: ChatEffort; useHostWorker?: boolean }; result: ChatRun };
};

export function request<K extends keyof Calls>(method: K, params: Calls[K]['params']) {
  return invoke<Calls[K]['result']>('bess_request', { method, params });
}

export function importStepFile(params: { expectedRevisionId: string; expectedCadVersion: number; partId: string; rotationDeg: number }) {
  return invoke<CadResult | null>('import_step_file', params);
}

export function saveCadReport(format: CadReportFormat, expectedRevisionId: string, expectedCadVersion: number) {
  return invoke<string | null>('save_cad_report', { format, expectedRevisionId, expectedCadVersion });
}

export function geometryLabel(mode: GeometryMode | null | undefined) {
  return mode === 'step' ? 'Hình học STEP' : mode === 'envelope' ? 'Hộp bao concept' : '';
}

export function errorMessage(error: unknown) {
  if (typeof error === 'string') return error;
  if (typeof error === 'object' && error !== null && 'message' in error && typeof error.message === 'string') {
    return error.message;
  }
  return 'Không thể nhận dữ liệu từ dịch vụ tính toán.';
}

export function entitySelection(study: Snapshot, id: string): Selection | null {
  if (study.routes.some((item) => item.id === id)) return { kind: 'route', id };
  if (study.connections.some((item) => item.id === id)) return { kind: 'connection', id };
  if (study.ports.some((item) => item.id === id)) return { kind: 'port', id };
  if (study.parts.some((item) => item.id === id)) return { kind: 'part', id };
  return null;
}

export function linkedConnection(study: Snapshot, selection: Selection | null): Connection | undefined {
  if (selection?.kind === 'connection') return study.connections.find(({ id }) => id === selection.id);
  if (selection?.kind === 'route') {
    const route = study.routes.find(({ id }) => id === selection.id);
    return study.connections.find(({ id }) => id === route?.connectionId);
  }
  return undefined;
}

export function selectedPartId(study: Snapshot, selection: Selection | null) {
  if (selection?.kind === 'part') return selection.id;
  if (selection?.kind === 'port') return study.ports.find(({ id }) => id === selection.id)?.partId;
  return undefined;
}

export function number(value: number | null | undefined, scale = 1) {
  return value == null ? '—' : new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 5 }).format(value * scale);
}
