export type CaseId = 'A' | 'B';
export type SignalKey = 'currentA' | 'sourceV' | 'dropV' | 'lossW';
export type StudySelection = {
  kind: 'cell' | 'tmax' | 'delta' | 'route' | 'signal';
  ids: string[];
  caseId: CaseId;
  signal?: SignalKey;
} | null;

export type StudyData = {
  schemaVersion: 1;
  source: 'synthetic';
  solverRun: false;
  projectId: string;
  designRev: number;
  cadRev: number;
  frameSeconds: number[];
  timeOrigin: string;
  rackId: string;
  cellIds: string[];
  cellCentersMm: number[][];
  slice: {axis: 'z'; positionMm: number; legendC: number[]};
  limits: {maxC: number; deltaK: number};
  thermalC: Record<CaseId, (number | null)[][]>;
  electrical: {routeId: string; from: string; to: string; loopResistanceOhm: number} & Record<SignalKey,(number | null)[]>;
  caseDifference: string;
};

export type WorkspaceStudy = {
  runId: string; sourceSha256: string; artifactSha256: string; sourceLabel: string;
  boundDesignRev: number; boundCadRev: number; fixtureId: string; data: StudyData;
};
