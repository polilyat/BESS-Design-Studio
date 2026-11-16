import type { ChatArtifact, ChatEvent, ChatRunStatus, ChatStageStatus, Clarification } from './contracts';

export type RunActivity = {
  stages: { seq: number; label: string; taskId?: string; role?: string; error?: string;
    status?: ChatStageStatus; artifact?: ChatArtifact }[];
  artifacts: ChatArtifact[];
  clarification?: Clarification;
  text: string;
  error?: string;
  status?: ChatRunStatus;
};

export type EventState = { cursor: number; runs: Record<string, RunActivity> };
export const emptyEvents: EventState = { cursor: 0, runs: {} };
export const runFinished = (status?: ChatRunStatus) => status === 'completed' || status === 'failed' || status === 'cancelled';

export function mergeEvents(previous: EventState, events: ChatEvent[]): EventState {
  if (!events.some(({ seq }) => seq > previous.cursor)) return previous;
  const next = { cursor: previous.cursor, runs: { ...previous.runs } };
  for (const event of events) {
    if (event.seq <= next.cursor) continue;
    next.cursor = event.seq;
    const run = next.runs[event.runId] ?? { stages: [], artifacts: [], text: '' };
    switch (event.kind) {
      case 'queued':
        next.runs[event.runId] = { ...run, status: 'queued' };
        break;
      case 'stage':
        next.runs[event.runId] = { ...run, stages: [
          ...run.stages.filter((stage) => !event.data.taskId || stage.taskId !== event.data.taskId),
          { seq: event.seq, label: event.data.label || event.data.stage, taskId: event.data.taskId,
            role: event.data.role, error: event.data.error, status: event.data.status,
            artifact: event.data.artifact ?? (event.data.partId && event.data.workflowId
              ? { type: 'module', id: event.data.workflowId, revisionId: event.data.revisionId, partId: event.data.partId }
              : undefined) },
        ] };
        break;
      case 'clarification':
        next.runs[event.runId] = { ...run, clarification: event.data };
        break;
      case 'clarification_answered':
        if (run.clarification?.id === event.data.id) next.runs[event.runId] = { ...run, clarification: undefined };
        break;
      case 'delta':
        next.runs[event.runId] = { ...run, text: run.text + event.data.text };
        break;
      case 'reset':
        next.runs[event.runId] = { ...run, text: '' };
        break;
      case 'artifact':
        next.runs[event.runId] = { ...run, artifacts: [...run.artifacts.filter(({ id, type, panel, partId }) =>
          id !== event.data.id || type !== event.data.type || panel !== event.data.panel || partId !== event.data.partId), event.data] };
        break;
      case 'completed':
        next.runs[event.runId] = { ...run, text: '', status: 'completed', clarification: undefined };
        break;
      case 'failed':
        next.runs[event.runId] = { ...run, text: '', error: event.data.message, status: 'failed', clarification: undefined };
        break;
      case 'cancelled':
        next.runs[event.runId] = { ...run, text: '', status: 'cancelled', clarification: undefined };
        break;
    }
  }
  return next;
}
