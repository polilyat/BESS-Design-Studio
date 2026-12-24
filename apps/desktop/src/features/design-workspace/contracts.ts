import type { SolverJobCalls } from '../simulation';
export type PointMm = { xMm: number; yMm: number; zMm?: number | null };
export type RouteWaypoint = PointMm & {bendRadiusMm?:number|null};
export type BendRequirement = {minimumRadiusMm?:number|null;documentId?:string;edition?:string;locator?:string;
  radiusBasis?:'centerline'|'unknown';planarAssumption?:'xy'|null};
type BendStatus = 'pass'|'fail'|'insufficient';
export type BendResult = BendRequirement & {routeId:string;status:BendStatus;ruleId:string;ruleVersion:string;geometryMode:string;
  scope:string;reasons:string[];
  corners:{pointIndex:number;turnDeg:number|null;declaredRadiusMm:number|null;tangentMm:number|null;status:BendStatus|'straight';reasons:string[]}[];
  segments:{startIndex:number;endIndex:number;lengthMm:number|null;tangentDemandMm:number|null;status:BendStatus;reasons:string[]}[];
};
export type SurveyMapping = { equipmentId: string; portId: string; x: string; y: string; unit: string; z?:string };
export type SurveySite = {
  coordinateBasis?: string; timeZone?: string; measurementBoundary?: string;
  powerKw?: number | null; energyKwh?: number | null; loadKw?: number | null; ambientC?: number | null;
};
export type SurveyInput = {
  expectedRevision: number; filename: string; csvText: string; originalCsvText?: string; sourceVersion: string;
  mapping: SurveyMapping; siteSurvey?: SurveySite; draftVersion?: number;
};
export type SurveyDraftContent = Omit<SurveyInput,'expectedRevision'|'draftVersion'>;
export type SurveyDraftState = {projectId:string; headRevision:number; draftVersion:number; hasDraft:boolean; baseRevision:number|null};
export type SavedSurveyDraft = SurveyDraftState & {draft:(SurveyDraftContent & {baseRevision:number;savedAt:string})|null};
export type SurveyPreview = {
  projectId: string; baseRevision: number; headers: string[]; filename: string; sha256: string; originalSha256?: string; sourceVersion: string;
  valid: boolean;
  siteBefore: SurveySite | null; siteAfter: SurveySite | null;
  issues: { row: number; column: string; message: string }[];
  rows: (PointMm & {
    row: number; equipmentId: string; portId: string; sourceX: string; sourceY: string; sourceZ?:string; unit: string;
    action: 'add' | 'update' | 'unchanged'; previous: PointMm | null;
  })[];
};
export type SurveyReceipt = {
  filename: string; sha256: string; originalSha256?: string; sourceVersion: string; mapping: SurveyMapping; units: string[];
  revision: number; designRevision: number; cadRevision: number;
};
export type CadVector = [x: number, y: number, z: number];
export type CadDefinition = {
  id: string; label: string; kind: 'part' | 'assembly'; sizeMm: CadVector | null; source?: string;
};
export type CadInstance = {
  id: string; definitionId: string; positionMm: CadVector; yawDeg: number; parentId?: string | null; anchorPortId?: string | null;
  layerId?: string | null;
};
export type CadLayer = { id:string; label:string; locked:boolean };
export type CadModel = { definitions: CadDefinition[]; instances: CadInstance[]; layers?:CadLayer[] };
export type CadPlaced = Pick<CadDefinition, 'label' | 'kind' | 'sizeMm'> &
  Pick<CadInstance, 'id' | 'definitionId' | 'parentId' | 'anchorPortId'> &
  { worldOriginMm: CadVector; worldYawDeg: number; outlineMm: CadVector[]; layerId?:string; layerLocked?:boolean };
export type CadGeometry = {
  unit: 'mm'; instances: CadPlaced[];
  bom: { definitionId: string; label: string; kind: CadDefinition['kind']; quantity: number }[];
  clashes: { firstId: string; secondId: string }[];
};
export type Port = PointMm & { id: string };
export type Equipment = { id: string; ports: Port[] };
export type AmpacityProfile = {allowedA:number; documentId:string; edition:string; locator:string; installationConditions:string};
export type Route = {
  id: string; fromPortId: string; toPortId: string; expectedFromPortId: string; expectedToPortId: string;
  dimensionIntent?: 'xy' | 'xyz';
  points: RouteWaypoint[]; bendRequirement?:BendRequirement|null; baseLengthM: number; returnLengthM: number; referenceGeometryMm: number;
  tailMm: number; currentA: number; temperatureC: number; conductorMilliohmPerM: number; fixedMilliohm: number; source: string; boundary?:string;
  referenceTemperatureC?:number|null; temperatureCoefficientPerK?:number|null;
  ampacityProfile?:AmpacityProfile|null;
  ampacityExclusion?:string|null;
};
export type StandardReference = {
  standardId: string;
  edition: string;
  clause: string;
  source: string;
  applicability: 'pending' | 'applies' | 'does-not-apply';
  applicabilityNote: string;
  accountableApprover: string;
  declaration: string;
};
export type DesignBasis = {
  sourceKind: 'unknown' | 'synthetic' | 'declared';
  site: string;
  systemKind: string;
  operatingMode: string;
  measurementPoint: string;
  ownerRequirement: string;
  ownerRequirementSource: string;
  deviceConfiguration: string;
  deviceSource: string;
  operatingBoundaries: string;
  standards: StandardReference[];
};
export type OemBasis = {
  required: boolean;
  documentId: string;
  edition: string;
  sourceLocator: string;
  usePermission: string;
  operatingConditions: string;
  measurementBoundary: string;
  measurementSource: string;
  instrumentation: string;
  measurementUnits: string;
  toleranceSource: string;
  maxTmaxErrorK: number | null;
  maxSpreadErrorK: number | null;
  independentReviewer: string;
};
export type OemQualification = { status: 'not-required' | 'insufficient' | 'unverified'; reasons: string[] };
export type Design = {
  name: string; caseId: string; timeZone: string; thermalDataKind?:'supplied'|'synthetic';
  equipment: Equipment[]; routes: Route[]; cells: {id:string;groupId?:string}[];
  frames: {time:string; temperatures:Record<string,number>}[];
  profiles: {id:string; maxC:number; maxDeltaK:number; version?:string; source:string}[]; profileId:string;
  evidence:{id:string; label:string; available:boolean; source:string}[]; thermalSource:string; thermalBoundary?:string; scope?:string; frameCoverage?:'all-cells'|'reported-group-extrema';
  designBasis?: DesignBasis | null;
  oemBasis?: OemBasis | null;
  siteSurvey?: SurveySite | null;
  cadModel?: CadModel | null;
};
export type Electrical = {routeId:string;lengthM:number|null;resistanceMilliohm:number|null;voltageDropV:number|null;lossW:number|null;
  currentA:number;currentConvention:string;source:string;boundary:string;circuitStatus:'connected'|'blocked-erc';
  ampacity:Partial<AmpacityProfile> & {demandA:number;unit:'A';status:'pass'|'fail'|'missing'|'blocked-erc'|'out-of-scope';source?:string;reason:string};
  geometryMode?:'xyz'|'incomplete-xyz';geometryMm?:number|null;leadLengthMm?:number|null;
  missingElevations?:Array<{kind:'port';portId:string}|{kind:'waypoint';pointIndex:number}>;
};
export type Finding = {id:string;routeId:string;portId:string;end:'from'|'to';status:string;message:string};
export type Result = {id:string;domain:string;objectId:string;caseId:string;source:string;boundary:string;unit:string;ruleId:string;ruleVersion:string;ruleSource?:string;validity:string;checkedAt?:string;threshold:unknown;value:unknown;status:string;
  designRevision:number;cadRevision:number;evidenceKind:string;
  previousCheck?:{revision:number;designRevision:number;cadRevision:number;caseId:string;value:unknown;unit:string;status:string;at:string}};
export type Thermal = {
  assessment?: 'insufficient'|'fail'|'pass'|'unchecked';
  reasons?: string[];
  sourceMatchesCase?:boolean;
  tmax: {cellId:string;time:string;value:number}|null;
  delta: {hotCellId:string;coldCellId:string;time:string;value:number}|null;
};
export type Analysis = {erc:Finding[]; electrical:Electrical[];referenceCircuits:(Pick<Electrical,'routeId'|'source'|'resistanceMilliohm'|'voltageDropV'|'lossW'>&{id:string})[]; thermal:Thermal; results:Result[];blockers:string[];sampleCount:number;checkedSampleCount:number;independentlyVerifiedSampleCount:number;checkedCount:number;affectedResultIds:string[];oemQualification?:OemQualification;bends?:BendResult[]};
export type Decision = {action:string;note?:string;actorId?:string;role?:string;at?:string};
export type WaypointRequest = PointMm & {expectedRevision:number;routeId:string;waypointIndex:number};
export type AssistantChange = {source:string;actorId:string;at:string;revision:number;designRevision:number;cadRevision:number;baseRevision:number;routeId:string;waypointIndex:number;before:PointMm;after:PointMm};
export type WaypointProposal = Pick<AssistantChange,'source'|'actorId'|'baseRevision'|'routeId'|'waypointIndex'|'before'|'after'> & {token:string;preview:Snapshot};
export type MissingDimensions = Array<'xMm'|'yMm'>;
export type InputRequest = Pick<AssistantChange,'source'|'actorId'|'baseRevision'|'revision'|'routeId'|'waypointIndex'|'at'> & {missingDimensions:MissingDimensions};
export type Snapshot = {projectId:string;revision:number;designRevision:number;cadRevision:number;design:Design;analysis:Analysis;checked:boolean;check:{revision:number;at:string;recheckedResultIds:string[]}|null;decisions:Decision[];technicalReady:boolean;state:string;resultStudy?:import('./study/studyTypes').WorkspaceStudy;assistantChange?:AssistantChange|null;assistantHistory?:AssistantChange[];assistantInputRequests?:InputRequest[];surveyImports?:SurveyReceipt[];cadGeometry?:CadGeometry};
export type Project = {id:string;title:string;role?:string};
export type ExportFormat = 'json'|'html'|'pdf'|'diagnostic-json'|'dxf'|'bom-csv'|'step'|'scad';
export type ExportReceipt = {filename:string;sha256:string;byteLength:number;revision:number;projectId:string};
export type CadClearance = {
  firstId: string; secondId: string; projectId: string; revision: number; cadRevision: number;
  horizontalMm: number; verticalMm: number; distanceMm: number; clash: boolean; unit: 'mm'; method: string;
};
export type WorkspaceCalls = SolverJobCalls & import('./protection/contracts').ProtectionCalls & {
  export_design_twin_sample: {params:{expectedRevision:number;replayId:string;replaySha256:string;assetId:string;timestamp:string};result:import("./evidence/contracts").TwinSample};
  get_design_twin: {params:{replayId?:string};result:import("./evidence/contracts").TwinResponse};
  import_design_twin: {params:import("./evidence/contracts").ReplayInput & {expectedRevision:number};result:import("./evidence/contracts").TwinResponse};
  find_design_sources: {params:{assetIds:string[];includeHistorical?:boolean};result:import("./evidence/contracts").SourceList};
  open_design_source: {params:{versionId:string;export?:boolean};result:import("./evidence/contracts").OpenedSource};
  save_design_source: {params:import("./evidence/contracts").SourceInput & {expectedRevision:number};result:import("./evidence/contracts").OpenedSource};
  get_design_survey_draft: {params:Record<string,never>;result:SavedSurveyDraft};
  save_design_survey_draft: {params:SurveyDraftContent & {expectedRevision:number;expectedDraftVersion:number};result:SurveyDraftState};
  discard_design_survey_draft: {params:{expectedDraftVersion:number};result:SurveyDraftState};
  measure_design_cad_clearance: {params:{expectedRevision:number;firstId:string;secondId:string};result:CadClearance};
  preview_design_assistant_waypoint: {params:WaypointRequest;result:WaypointProposal};
  record_design_assistant_waypoint_input: {params:Pick<WaypointRequest,'expectedRevision'|'routeId'|'waypointIndex'> & {missingDimensions:MissingDimensions};result:Snapshot};
  confirm_design_assistant_waypoint: {params:WaypointRequest & {token:string};result:Snapshot};
  get_design_workspace: {params:Record<string,never>;result:Snapshot};
  preview_design_workspace: {params:{expectedRevision:number;design:Design};result:Snapshot};
  save_design_workspace: {params:{expectedRevision:number;design:Design;replaceThermalDataset?:boolean};result:Snapshot};
  check_design_workspace: {params:{expectedRevision:number};result:Snapshot};
  decide_design_workspace: {params:{expectedRevision:number;action:string;note:string};result:Snapshot};
  import_design_fixture: {params:{expectedRevision:number;fixture:string};result:Snapshot};
  preview_design_survey: {params:SurveyInput;result:SurveyPreview};
  commit_design_survey: {params:SurveyInput;result:Snapshot};
  export_design_workspace: {params:{expectedRevision:number;sourceRevision?:number;format:ExportFormat};result:ExportReceipt & {content:string;encoding?:'base64'}};
};
export type WorkspaceCall = <K extends keyof WorkspaceCalls>(method:K,params:WorkspaceCalls[K]['params'])=>Promise<WorkspaceCalls[K]['result']>;
