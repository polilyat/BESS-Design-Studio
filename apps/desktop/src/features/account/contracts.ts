export type StudioConnection = {
  serverUrl: string | null;
  user: StudioUser | null;
  projectId: string | null;
  projects?: StudioProject[];
};

export type StudioUser = { id: string; username: string; admin: boolean };
export type ProjectMember = { id: string; username: string; role: 'viewer' | 'editor' | 'reviewer' | 'owner' };
export type ProjectKind = 'module' | 'demo' | 'design';
export type StudioProject = { id: string; title: string; role: string; kind?: ProjectKind };
export type ChatGPTModel = { slug: string; displayName: string };
export type StudioHostRuntime = { model: ChatGPTModel | null; nativeSolvers: boolean };
