import { useEffect, useRef, useState } from 'react';
import { errorMessage, request } from '../../desktop';
import type { ChatAttachment, ChatEffort, ChatEvent, ChatMessage, ChatRun, ChatSnapshot, ClarificationAnswer } from './contracts';
import { emptyEvents, mergeEvents, runFinished } from './eventState';

function mergeMessages(earlier: ChatMessage[], later: ChatMessage[]) {
  const unique = new Map([...earlier, ...later].map((message) => [message.seq, message]));
  return [...unique.values()].sort((a, b) => a.seq - b.seq);
}

type SendRequest = { clientMessageId: string; text: string; model?: string; effort?: ChatEffort;
  attachments?: ChatAttachment[]; useHostWorker?: boolean };
type ChatState = { messages: ChatMessage[]; activeRun: ChatRun | null; nextBeforeSeq: number | null; activeEvents?: ChatEvent[] };
const unauthorized = (failure: unknown) => typeof failure === 'object' && failure !== null && 'code' in failure && failure.code === 'unauthorized';

export function useConversation(projectId: string, refreshSession: () => void) {
  const [chat, setChat] = useState<ChatState>();
  const [activities, setActivities] = useState(emptyEvents);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [recovering, setRecovering] = useState(false);
  const [error, setError] = useState('');
  const [connectionError, setConnectionError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const cursor = useRef(0);
  const activeRun = useRef<ChatRun | null>(null);
  const initialized = useRef(false);
  const oldest = useRef<number | null>(null);
  const lastRequest = useRef<SendRequest>(null);
  const mutationVersion = useRef(0);
  const pull = useRef(() => {});

  function report(failure: unknown) {
    if (unauthorized(failure)) refreshSession();
    setError(errorMessage(failure));
  }

  useEffect(() => {
    let alive = true;
    let polling = false;
    let due = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      if (!alive) return;
      if (polling) { due = true; return; }
      polling = true;
      clearTimeout(timer);
      const version = mutationVersion.current;
      let delay = activeRun.current ? 280 : 2500;
      try {
        if (initialized.current && !activeRun.current && document.visibilityState !== 'visible') return;
        const initial = !initialized.current;
        const firstSnapshot = initial ? await request('studio_chat', { projectId }) : undefined;
        if (!alive) return;
        if (version !== mutationVersion.current) { delay = 0; return; }
        function acceptSnapshot(snapshot: ChatSnapshot) {
          activeRun.current = snapshot.activeRun;
          if (!initialized.current) oldest.current = snapshot.nextBeforeSeq;
          initialized.current = true;
          setChat((previous) => ({
            messages: mergeMessages(previous?.messages ?? [], snapshot.messages),
            activeRun: snapshot.activeRun,
            nextBeforeSeq: oldest.current,
            activeEvents: snapshot.activeEvents,
          }));
        }
        if (firstSnapshot) acceptSnapshot(firstSnapshot);
        const records = await request('studio_events', { projectId, afterSeq: cursor.current });
        if (!alive) return;
        const latest = records.at(-1)?.seq ?? cursor.current;
        const afterSnapshot = firstSnapshot ? records.filter(({ seq }) => seq > firstSnapshot.latestSeq) : records;
        if (records.length === 150 || (firstSnapshot && latest < firstSnapshot.latestSeq)) delay = 0;
        if (afterSnapshot.some(({ kind }) => kind !== 'delta' && kind !== 'artifact')) {
          const snapshot = await request('studio_chat', { projectId });
          if (!alive) return;
          if (version !== mutationVersion.current) { delay = 0; return; }
          acceptSnapshot(snapshot);
          if (latest < snapshot.latestSeq) delay = 0;
        }
        if (version !== mutationVersion.current) { delay = 0; return; }
        if (records.length) {
          cursor.current = records[records.length - 1].seq;
          setActivities((previous) => mergeEvents(previous, records));
        }
        setRecovering(false);
        setConnectionError('');
        if (activeRun.current && delay) delay = 280;
      } catch (failure) {
        if (!alive) return;
        if (unauthorized(failure)) refreshSession();
        setRecovering(true);
        if (!initialized.current) setConnectionError(errorMessage(failure));
        delay = 2400;
      } finally {
        polling = false;
        if (alive) {
          timer = setTimeout(poll, due ? 0 : delay);
          due = false;
        }
      }
    }
    pull.current = () => { void poll(); };
    pull.current();
    return () => { alive = false; clearTimeout(timer); pull.current = () => {}; };
  }, [projectId, refreshSession]);

  async function loadOlder() {
    if (loadingOlder || oldest.current === null) return;
    setError('');
    setLoadingOlder(true);
    try {
      const snapshot = await request('studio_chat', { projectId, beforeSeq: oldest.current });
      oldest.current = snapshot.nextBeforeSeq;
      setChat((previous) => previous && ({ ...previous, messages: mergeMessages(snapshot.messages, previous.messages), nextBeforeSeq: oldest.current }));
    } catch (failure) { report(failure); }
    finally { setLoadingOlder(false); }
  }

  async function runAction(action: () => Promise<ChatRun>) {
    if (pending.current) return false;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const run = await action();
      mutationVersion.current++;
      if (!runFinished(run.status)) {
        activeRun.current = run;
        setChat((previous) => previous ? { ...previous, activeRun: run } : { messages: [], nextBeforeSeq: null, activeRun: run });
      }
      return true;
    } catch (failure) {
      report(failure);
      return false;
    } finally {
      pending.current = false;
      setBusy(false);
      pull.current();
    }
  }

  async function send(text: string, model?: string, effort?: ChatEffort, attachments?: ChatAttachment[], useHostWorker?: boolean) {
    if (!initialized.current || activeRun.current || pending.current) return false;
    let params = lastRequest.current;
    if (!params || params.text !== text || params.model !== model || params.effort !== effort ||
      params.attachments !== attachments || params.useHostWorker !== useHostWorker) {
      params = { text, model, effort, attachments, useHostWorker, clientMessageId: crypto.randomUUID() };
      lastRequest.current = params;
    }
    const ok = await runAction(() => request('studio_send', { ...params, projectId }));
    if (ok) lastRequest.current = null;
    return ok;
  }

  const stop = (runId: string) => runAction(() => request('studio_stop', { projectId, runId }));
  const answer = (projectId: string, runId: string, questionId: string, choice: ClarificationAnswer) =>
    runAction(() => request('studio_answer_clarification', { projectId, runId, questionId, ...choice }));
  const retry = (runId: string, model?: string, effort?: ChatEffort, useHostWorker?: boolean) =>
    runAction(() => request('studio_retry', { projectId, runId, model, effort, useHostWorker }));

  const snapshotEvents = chat?.activeEvents;
  const clarificationEvents = snapshotEvents?.filter(({ kind, seq }) =>
    seq > activities.cursor && (kind === 'clarification' || kind === 'clarification_answered'));
  const clarification = chat?.activeRun ? mergeEvents(activities, clarificationEvents ?? []).runs[chat.activeRun.id]?.clarification : undefined;
  return { chat, activities, clarification, loadingOlder, recovering, error: connectionError || error, busy, send, stop, answer, retry, loadOlder,
    refresh: () => pull.current() };
}
