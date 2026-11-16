export type ChatRole = 'user' | 'assistant';
export type ChatRunStatus = 'queued' | 'running' | 'awaiting_model' | 'awaiting_input' | 'completed' | 'failed' | 'cancelled';
export type ChatEffort = 'low' | 'medium' | 'high' | 'xhigh' | 'max';

export type ChatAttachment = { name: string; mime: string; dataBase64: string };
export type ChatAttachmentInfo = { name: string; mime: string; size: number; sha256: string };

export type ChatRun = {
  id: string; status: ChatRunStatus; model?: string | null; effort?: string | null;
  author?: string | null; text?: string | null; error?: string | null;
};

export type ChatMessage = {
  seq: number; role: ChatRole; text: string; author?: string | null;
  runId?: string | null; model?: string | null; effort?: string | null;
  attachments?: ChatAttachmentInfo[];
};

export type ChatSnapshot = {
  messages: ChatMessage[]; activeRun: ChatRun | null; latestSeq: number; nextBeforeSeq: number | null; activeEvents?: ChatEvent[];
};

export type ChatArtifact = {
  type: 'research' | 'simulation' | 'revision' | 'knowledge' | 'module' | 'cooling';
  id: string; label?: string; revisionId?: string; workflowId?: string; partId?: string; panel?: 'problems' | 'simulation';
};

export type Clarification = {
  id: string; field: string; question: string; options: { id: string; label: string }[];
  unit?: string | null; inputType?: 'text' | 'number';
};
export type ClarificationAnswer = { optionId: string; value?: never } | { value: string | number; optionId?: never };
export type ChatStageStatus = 'queued' | 'running' | 'completed' | 'failed' | 'awaiting_input' | 'blocked' | 'insufficient' | 'cancelled';

type RunEvent<Kind, Data> = { seq: number; runId: string; kind: Kind; data: Data };

export type ChatEvent =
  | RunEvent<'queued', ChatRun>
  | RunEvent<'stage', { stage: string; label?: string; taskId?: string; role?: 'mechanical' | 'electrical' | 'research' | 'cad' | 'solver' | 'review';
    status?: ChatStageStatus; error?: string; partId?: string; workflowId?: string; revisionId?: string;
    artifact?: ChatArtifact }>
  | RunEvent<'clarification', Clarification>
  | RunEvent<'clarification_answered', { id: string }>
  | RunEvent<'delta', { text: string }>
  | RunEvent<'reset', Record<string, never>>
  | RunEvent<'artifact', ChatArtifact>
  | RunEvent<'completed', { text?: string }>
  | RunEvent<'failed', { message?: string }>
  | RunEvent<'cancelled', Record<string, never>>;
