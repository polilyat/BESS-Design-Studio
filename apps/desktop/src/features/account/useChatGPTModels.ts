import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, request, type ChatGPTStatus } from '../../desktop';
import type { ChatGPTModel, StudioHostRuntime } from './contracts';

type CatalogResult = { accountId: string; models?: ChatGPTModel[]; error?: string };

export function useChatGPTModels(status: ChatGPTStatus | undefined, scope: string, remote = false) {
  const activeId = status?.accounts.find((item) => item.active)?.id;
  const accountId = status?.planUsageEnabled && activeId ? JSON.stringify([scope, activeId]) : '';
  const [result, setResult] = useState<CatalogResult>();
  const [host, setHost] = useState<{ scope: string; runtime: StudioHostRuntime | null }>();
  const generation = useRef(0);
  const hostGeneration = useRef(0);

  const refreshLocal = useCallback(async () => {
    const current = ++generation.current;
    if (!accountId) return;
    setResult({ accountId });
    try {
      const models = await request('list_chatgpt_models', {});
      if (generation.current === current) setResult({ accountId, models });
    } catch (failure) {
      if (generation.current === current) setResult({ accountId, error: errorMessage(failure) });
    }
  }, [accountId]);

  const refreshHost = useCallback(async () => {
    const current = ++hostGeneration.current;
    if (!remote) return;
    try {
      const runtime = await request('studio_host_runtime', {});
      if (hostGeneration.current === current) setHost({ scope, runtime });
    } catch {
      // Older brokers can still handle the personal model catalog.
      if (hostGeneration.current === current) setHost({ scope, runtime: null });
    }
  }, [remote, scope]);

  useEffect(() => {
    void refreshLocal();
    return () => { generation.current += 1; };
  }, [refreshLocal]);
  useEffect(() => {
    void refreshHost();
    return () => { hostGeneration.current += 1; };
  }, [refreshHost]);
  const visible = result?.accountId === accountId ? result : undefined;
  const hostRuntime = remote && host?.scope === scope ? host.runtime : undefined;
  const hostModel = !accountId ? hostRuntime?.model : undefined;
  return { models: hostModel ? [hostModel] : visible?.models, error: visible?.error,
    loading: !!accountId && !visible?.models && !visible?.error || remote && hostRuntime === undefined && !accountId,
    accountId: hostModel ? JSON.stringify([scope, 'studio-host']) : accountId, activeId,
    hostRuntime, useHostWorker: !!hostModel, refresh: hostModel || !accountId ? refreshHost : refreshLocal, refreshHost };
}

export type ChatGPTCatalog = ReturnType<typeof useChatGPTModels>;
