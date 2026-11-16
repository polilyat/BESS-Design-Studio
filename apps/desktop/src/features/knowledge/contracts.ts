export type KnowledgeKind = 'revision' | 'topic' | 'part' | 'port' | 'connection' | 'regulation'
  | 'standard' | 'document' | 'dossier' | 'source' | 'clause' | 'rule' | 'issue' | 'simulation'
  | 'component' | 'variant' | 'interface' | 'check';

export type DraftKnowledgeScope = { projectId: string; workflowId: string; expectedRevisionId: string; draftHash: string };

export type KnowledgeNode = {
  id: string; kind: KnowledgeKind; label: string; detail?: string | null; edition?: string | null;
  authority?: string | null; evidence?: string; provenance?: string | null; url?: string | null;
  status?: string; coordinates?: number[]; size?: number[]; measurements?: Record<string, number>;
  sha256?: string | null; clause?: string; page?: number | null;
  material?: string | null; partCode?: string | null;
  target?: { type: 'part' | 'port' | 'connection' | 'route' | 'revision' | 'simulation' | 'research' | 'source'; id: string;
    dossierId?: string; workflowId?: string };
};

export type KnowledgeEdge = { id: string; source: string; target: string; relation: string; label: string };
export type KnowledgeSnapshot = { revisionId: string; rootId: string; nodes: KnowledgeNode[]; edges: KnowledgeEdge[];
  workflowId?: string; draftHash?: string };
export type KnowledgeDocument = { text: string; truncated: boolean };
