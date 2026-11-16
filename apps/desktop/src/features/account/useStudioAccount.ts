import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, request } from '../../desktop';
import type { StudioConnection, StudioProject } from './contracts';

const localConnection: StudioConnection = { serverUrl: null, user: null, projectId: null };
const scopeOf = (connection?: StudioConnection) => JSON.stringify([connection?.serverUrl, connection?.user?.id]);

export function useStudioAccount() {
  const [connection, setConnection] = useState<StudioConnection>();
  const [projectList, setProjectList] = useState<{ scope: string; items: StudioProject[] }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [projectActionError, setProjectActionError] = useState('');
  const [projectListError, setProjectListError] = useState('');
  const [projectBusy, setProjectBusy] = useState(false);
  const generation = useRef(0);
  const pending = useRef(false);
  const checkingSession = useRef(false);
  const lastProjectRead = useRef<{ scope: string; at: number }>(undefined);
  const [projectRetry, setProjectRetry] = useState(0);

  const acceptProjects = useCallback((scope: string, items: StudioProject[]) => {
    lastProjectRead.current = { scope, at: Date.now() };
    setProjectList({ scope, items });
    setProjectListError('');
  }, []);

  const acceptConnection = useCallback(({ projects, ...next }: StudioConnection) => {
    if (projects) acceptProjects(scopeOf(next), projects);
    setConnection(next);
  }, [acceptProjects]);

  const refresh = useCallback(async () => {
    if (pending.current || checkingSession.current) return;
    checkingSession.current = true;
    const current = ++generation.current;
    try {
      const next = await request('studio_connection', {});
      if (current !== generation.current) return;
      acceptConnection(next);
      setError('');
    } catch (failure) {
      if (current !== generation.current) return;
      setConnection((value) => value ?? localConnection);
      setError(errorMessage(failure));
    } finally { checkingSession.current = false; }
  }, [acceptConnection]);

  const userId = connection?.user?.id;
  const serverUrl = connection?.serverUrl;
  const projectScope = JSON.stringify([serverUrl, userId]);
  const projectsLoaded = projectList?.scope === projectScope;
  const projects = projectsLoaded ? projectList.items : [];
  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!userId) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      const current = generation.current;
      try {
        if (pending.current || checkingSession.current || document.visibilityState !== 'visible') return;
        const items = await request('studio_projects', {});
        if (!alive || current !== generation.current) return;
        acceptProjects(projectScope, items);
        setConnection((value) => value?.projectId && scopeOf(value) === projectScope && !items.some(({ id }) => id === value.projectId)
          ? { ...value, projectId: null } : value);
      } catch (failure) {
        if (!alive || current !== generation.current) return;
        if (typeof failure === 'object' && failure !== null && 'code' in failure && failure.code === 'unauthorized') void refresh();
        setProjectListError(errorMessage(failure));
      } finally {
        if (alive) timer = setTimeout(load, 15000);
      }
    }
    if (lastProjectRead.current?.scope === projectScope && Date.now() - lastProjectRead.current.at < 4000) timer = setTimeout(load, 15000);
    else void load();
    return () => { alive = false; clearTimeout(timer); };
  }, [userId, projectScope, projectRetry, acceptProjects, refresh]);

  async function change(action: () => Promise<StudioConnection>, success?: string, projectAction = false) {
    if (pending.current) return false;
    pending.current = true;
    generation.current++;
    setBusy(true);
    if (projectAction) { setProjectBusy(true); setProjectActionError(''); }
    else { setError(''); setNotice(''); setProjectActionError(''); }
    try {
      acceptConnection(await action());
      if (success) setNotice(success);
      return true;
    } catch (failure) {
      (projectAction ? setProjectActionError : setError)(errorMessage(failure));
      if (projectAction && typeof failure === 'object' && failure !== null && 'code' in failure) {
        if (failure.code === 'forbidden') refreshProjects();
        if (failure.code === 'unauthorized') { pending.current = false; void refresh(); }
      }
      return false;
    } finally {
      pending.current = false;
      setBusy(false);
      setProjectBusy(false);
    }
  }

  function refreshProjects() {
    lastProjectRead.current = undefined;
    setProjectRetry((value) => value + 1);
  }
  const refreshProjectsIfStale = () => {
    if (lastProjectRead.current?.scope !== projectScope || Date.now() - lastProjectRead.current.at >= 4000) refreshProjects();
  };
  const openProject = (projectId: string) => change(() => request('studio_select_project', { projectId }), undefined, true);
  const createProject = (title: string) => change(async () => {
    const { project, ...next } = await request('studio_create_project', title ? { title } : {});
    const items = [...projects.filter(({ id }) => id !== project.id), project].sort((a, b) => a.title.localeCompare(b.title, 'vi'));
    if (projectsLoaded) return { ...next, projects: items };
    setProjectList({ scope: scopeOf(next), items });
    refreshProjects();
    return next;
  }, undefined, true);
  return { connection, projects, projectsLoaded, busy, error, notice, refresh, refreshProjects, refreshProjectsIfStale, change,
    openProject, createProject, projectBusy, projectListError, projectError: projectActionError || projectListError };
}

export type StudioAccount = ReturnType<typeof useStudioAccount>;
