import type { SolverResult } from '../../desktop';

export type SolverCase = 'illustrative' | 'simscape' | 'openfoam' | 'import'
  | 'scipy-thermal' | 'scipy-structural' | 'scipy-3cell' | 'scipy-coldplate' | 'scipy-64s1p'
  | 'ngspice-3s2p' | 'ngspice-4s2p' | 'pybamm-2s1p' | 'ngspice-openfoam';
type SolverState = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
type SourceKind = 'synthetic' | 'calculated' | 'imported';
type Snapshot = { designRevision: number; cadRevision: number };
type Artifact = { name: string; sha256: string; bytes: number };
type JobImport = {
  schemaVersion: 1;
  sourceLocator: string;
  measurementBoundary: string;
  timeBasis: string;
  coverage: string;
  resultSha256: string;
  resultJson: string;
};
export type SolverJob = {
  schemaVersion: 1;
  runId: string;
  rootRunId: string;
  retryOf: string | null;
  projectId: string;
  caseId: SolverCase;
  title: string;
  state: SolverState;
  requestedBy: string;
  executionMode?: 'inline' | 'external-worker';
  workerId?: string;
  sourceKind: SourceKind;
  scope: 'declared' | 'reference-fixture';
  snapshot: Snapshot & { sha256: string | null };
  stale: boolean;
  currentRevision: Snapshot & { sha256: string | null };
  createdAt: string;
  startedAt?: string;
  finishedAt?: string;
  timeoutSeconds: number;
  solverRun?: boolean;
  sourceLocator?: string;
  measurementBoundary: string;
  timeBasis?: string;
  coverage?: string;
  inputSha256?: string;
  artifactManifest?: Artifact[];
  result?: SolverResult;
  error?: { code: string; message: string };
};
export type JobExportFormat = 'json' | 'csv' | 'package';
export type SolverJobCalls = {
  list_solver_jobs: { params: Record<string, never>; result: SolverJob[] };
  get_solver_job: { params: { runId: string }; result: SolverJob };
  start_solver_job: {
    params: Snapshot & { requestId: string; caseId: SolverCase; timeoutSeconds: number; imported?: JobImport };
    result: SolverJob;
  };
  cancel_solver_job: { params: { runId: string }; result: SolverJob };
  retry_solver_job: { params: { runId: string; requestId: string; timeoutSeconds?: number }; result: SolverJob };
  export_solver_job: {
    params: { runId: string; format: JobExportFormat };
    result: { filename: string; sha256: string; bytes: number; content: string };
  };
};
export type SolverJobCall = <K extends keyof SolverJobCalls>(method: K, params: SolverJobCalls[K]['params']) => Promise<SolverJobCalls[K]['result']>;
