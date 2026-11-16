import type { Operation, Point, Snapshot, SolverResult } from '../../desktop';
import type { ElectricalNetlist } from '../electrical';
import type { ConceptFlowField } from '../scene';
import type { VisualMotionSpec } from './visualConceptMotion';

export type ModuleRequirements = {
  initialSoc: number;
  dischargeCurrentA: number;
  ambientTemperatureC: number;
  durationS: number;
};

export type PackRequirements = {
  seriesCells: number; parallelCells: number; cellLabel: string;
  cellSizeMm: [number, number, number]; gapMm: number; cellShape?: 'box' | 'cylinder'; dimensionSource?: string;
  assembly?: 'topwell-ifr21700-4s2p';
};

export type ComponentDefinition = {
  code: string; name: string; kind: string; sizeM: Point; material: string; version: string;
  provenance: { kind: 'photo' | 'assumption' | 'oem' | 'oem-reference' | 'reference'; name?: string; sha256?: string; url?: string; dimensionBasis?: string };
  observation?: 'visible' | 'uncertain'; rules?: string[];
  purpose?: string; description?: string;
  geometry?: { base: { shape: 'box' | 'cylinder' | 'front-cylinder' | 'front-capsule' | 'front-triangle'; offset: Point; size: Point } } | null;
  interfaces?: { id?: string; name?: string; label?: string; domain?: string; kind?: string; standard?: string }[];
};
export type CatalogEntry = { definition: ComponentDefinition; approved: boolean; owned: boolean };

export type ConceptSource = {
  id: string; title: string; url: string; status: string; kind?: string; partId?: string; imageUrl?: string;
  publisher?: string; page?: number; sha256?: string; excerpt?: string; candidateKinds?: string[];
};

export type CadReview = {
  version: number;
  attempts: { raisedRoutes?: boolean; variantId?: string; failed: string[] }[];
  checks: { id: string; label: string; detail: string; status: 'pass' | 'fail' | 'insufficient'; partIds: string[]; routeIds?: string[]; source?: string }[];
};

export type ConceptZone = { id: string; partId: string; label: string; positionM: Point; sizeM: Point };
export type ConceptDesign = {
  brief: {
    architecture?: 'cabinet' | 'container' | 'station'; powerKw?: number; capacityKwh?: number;
    chemistry?: string; availableSizeM?: number[]; site?: string; oem?: string; operatingMode?: string;
    country?: string; administrativeArea?: string; facilityType?: string;
    containerFormat?: '20DV' | '40HC';
    batteryFormat?: 'prismatic-cells' | 'oem-pack'; batteryCooling?: 'liquid' | 'air'; controlsCooling?: 'liquid' | 'air';
    controls?: ('bms' | 'ems')[]; requestedChecks?: ('electrical' | 'thermal' | 'fluid' | 'motion' | 'fire')[];
  };
  assumptions: string[];
  variants: { id: string; label: string; reason?: string; checks?: CadReview['checks'];
    fits?: boolean; requiredSizeM?: Point; footprintM2?: number; serviceClearanceM?: number }[];
  selectedVariant: string;
  selectionReason?: string;
  checks?: CadReview['checks'];
  schematicPartIds?: string[];
  oemStepAssets?: { partId: string; fileName: string; sha256: string; measuredSizeM: Point; source?: string }[];
  sources?: ConceptSource[];
  refinement?: { previousWorkflowId: string; previousDraftHash: string;
    changes: { partId: string; referenceName: string; beforePositionM: Point; afterPositionM: Point }[] };
  layout?: { maintenance: ConceptZone[]; installation: { id: string; partId: string; label: string; waypoints: Point[] }[];
    access?: ConceptZone | null; visualMotion?: VisualMotionSpec[] };
};

export type ConceptAnalysis = {
  id: string; partId?: string; type: string; status: string; label?: string | null; metrics?: Record<string, number>;
  checks?: { id: string; label: string; status: 'pass' | 'fail' | 'insufficient'; detail: string }[];
  error?: string; preview?: string;
  basis?: string; inputSha256?: string; evidenceSha256?: string;
  fieldSamples?: { positionM: Point; temperatureC: number }[];
  flowFields?: ConceptFlowField[];
  packTemperatures?: { partId: string; minC: number; meanC: number; maxC: number }[];
  motion?: import('../scene').ConceptMotion;
};

export type ModuleCoolingRun = {
  id: string;
  workflowId?: string;
  result: {
    fluid: 'air' | 'water'; case: string; solverVersion: string; inputSha256: string; revisionId: string;
    draftHash: string | null; thermalModel: string; heatSource: string; heatW: number; meshCells: number;
    inletVelocityMS: number; inletTemperatureC: number; outletTemperatureC: number; peakFluidTemperatureC: number;
    pressureDropPa: number; inletMassKgS: number; outletMassKgS: number; massResidualFraction: number; energyResidualFraction: number;
    fieldSamples?: { positionM: Point; temperatureC: number }[];
    geometry?: { boundsM: [Point, Point]; cadSha256?: string; cadParts?: string[] };
    checks: { id: string; status: 'pass' | 'fail' | 'insufficient'; detail: string }[];
  };
};

export type ModuleControlArtifacts = {
  structuredText: string; matlabFunction: string; ioCsv: string;
  netlist?: { id: string; terminals: string[]; simscape: string[] }[] | null;
  scenarios: { label: string; expected: { State: number; Contactor: boolean; Cooling: boolean; Alarm: boolean; PowerCommand: number } }[];
};

export type PackRun = {
  id: string;
  packId: string;
  status: string;
  inputSha256?: string | null;
  result?: (SolverResult & {
    valueBasis?: string;
    heatExchange?: { timeS: number[]; parts: { partId: string; temperatureC: number[] }[] };
    cellElectrical?: { partId: string; minVoltageV: number; maxVoltageV: number; finalSoc: number }[];
    controls?: { outputColumns?: string[]; scans?: number[][]; scenarios?: string[] };
  }) | null;
  error?: string | null;
};

export type PackPipeline = { steps: { id: string; label: string; role: string; status: string }[] };
export type PackCooling = {
  packId: string;
  fieldSamples?: { positionM: Point; temperatureC: number }[];
  checks?: { id: string; status: string; detail: string; label?: string }[];
  peakSolidTemperatureC?: number;
  pressureDropPa?: number;
  massResidualFraction?: number;
  energyResidualFraction?: number;
};
export type CabinetControl = {
  checks: { id: string; status: string; detail: string; label?: string }[];
  scenarios?: { id: string; requestW: number; appliedW: number; currentA: number; limitingPackId: string; status: string }[];
};

export type ModuleWorkflow = {
  id: string;
  revisionId: string;
  status: string;
  caseHash?: string | null;
  simulationSha256?: string | null;
  simulationRunId?: string | null;
  simulationConditions?: { caseId: string; currentA: number; durationS: number; initialSoc: number; ambientK: number } | null;
  draftHash?: string | null;
  baseRevisionId?: string | null;
  heatAvailable?: boolean;
  heatAudit?: { baseRevisionId: string; heatSha256: string; solverVersion: string;
    checks: { partId: string; stepS: number; meanK: number; energyJ: number }[] } | null;
  isDraft?: boolean;
  review?: CadReview | null;
  components?: ComponentDefinition[] | null;
  facts?: { name: string; value: string; url?: string; basis?: string }[] | null;
  concept?: ConceptDesign | null;
  conceptAnalysis?: ConceptAnalysis[];
  selfCheck?: { revisionId: string; workflowId: string; draftHash: string; description: string; checks: CadReview['checks'];
    counts: Record<'pass' | 'fail' | 'insufficient', number> } | null;
  snapshot?: Snapshot;
  netlist?: ElectricalNetlist;
  bomCsv?: string;
  coolingRuns?: ModuleCoolingRun[];
  packRuns?: PackRun[];
  pipeline?: PackPipeline;
  cht?: PackCooling | null;
  cabinetControl?: CabinetControl | null;
  result?: SolverResult | null;
  error?: string | null;
  stale?: boolean;
} & ({ kind: 'pack'; requirements: PackRequirements | { layout: 'rack-pack-photo' | 'st255cs-2h' | 'concept'; assembly?: never } }
  | { kind: 'electrical-sample'; requirements: Record<string, never> }
  | { kind?: 'reference'; requirements: ModuleRequirements });

export type SampleEndpointEdit = {
  projectId: string; workflowId: string; expectedRevisionId: string; draftHash: string;
  operation: Extract<Operation, { kind: 'set_endpoint' }>;
};

export type ModuleHistory = Pick<ModuleWorkflow, 'id' | 'revisionId' | 'status'> & { updatedAt: string };
export type ModuleState = { revisionId: string; workflow: ModuleWorkflow | null; history?: ModuleHistory[];
  comparisonWorkflowId?: string | null; componentLibrary?: ComponentDefinition[] };

export type ModuleChange = { expectedRevisionId: string } & (
  | { action: 'propose'; requirements: ModuleRequirements }
  | { action: 'approve' | 'run'; workflowId: string; draftHash?: string }
);
