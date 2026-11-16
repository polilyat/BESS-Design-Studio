import { CircleUserRound, FileCheck2, RefreshCw } from 'lucide-react';
import { useRef, useState } from 'react';
import { accountMenuId, type ChatGPTCatalog, type StudioAccount } from '../account';
import { projectManagerId } from '../projects';
import { ChatComposer, effortLabels, preferredModel } from './ChatComposer';
import { ChatTranscript } from './ChatTranscript';
import { ClarificationPrompt } from './ClarificationPrompt';
import type { ChatArtifact, ChatAttachment, ChatEffort } from './contracts';
import { readAttachments, validateAttachments } from './attachments';
import { useConversation } from './useConversation';
import './chat.css';

export type ChatPanelProps = {
  studio: StudioAccount;
  catalog: ChatGPTCatalog;
  openResearch: () => void;
  openArtifact: (item: ChatArtifact) => void;
  focusComposer?: boolean;
};

export function ChatPanel({ studio, catalog, openResearch, openArtifact, focusComposer }: ChatPanelProps) {
  const connection = studio.connection;
  if (connection?.user && connection.projectId) {
    const key = JSON.stringify([connection.serverUrl, connection.user.id, connection.projectId]);
    return <ConversationPanel key={key} scope={key} projectId={connection.projectId} catalog={catalog} openResearch={openResearch} openArtifact={openArtifact}
      refreshSession={studio.refresh} username={connection.user.username} focusComposer={focusComposer} />;
  }
  return <section className="chat-dock" aria-label="Chat">
    <ChatToolbar openResearch={openResearch} />
    <div className="chat-empty" role="status">
      <h2>{!connection ? 'Đang kiểm tra kết nối Studio…' : connection.user ? 'Chọn dự án để mở chat' : 'Kết nối tài khoản Studio'}</h2>
      {connection && <><p>{connection.user ? 'Cuộc hội thoại được lưu theo dự án.' : 'Đăng nhập Studio để lưu cuộc hội thoại và tiếp tục trên máy khác.'}</p>
        <button type="button" className="button primary" popoverTarget={connection.user ? projectManagerId : accountMenuId}>
          <CircleUserRound size={16} /> {connection.user ? 'Chọn dự án' : 'Mở tài khoản'}
        </button>
      </>}
    </div>
  </section>;
}

function ChatToolbar({ openResearch }: Pick<ChatPanelProps, 'openResearch'>) {
  return <div className="chat-toolbar">
    <strong>Hội thoại dự án</strong>
    <button type="button" className="icon-button" aria-label="Mở hồ sơ áp dụng"
      title="Mở hồ sơ áp dụng" onClick={openResearch}><FileCheck2 size={16} /></button>
  </div>;
}

function readPreference(key: string) {
  try { return localStorage.getItem(key) ?? ''; }
  catch { return ''; }
}

function writePreference(key: string, value: string) {
  try {
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch { /* Chat remains usable without draft storage. */ }
}

function ConversationPanel({ catalog, scope, projectId, refreshSession, openResearch, openArtifact, username, focusComposer }: Omit<ChatPanelProps, 'studio'> & {
  scope: string; projectId: string; refreshSession: () => void; username: string;
}) {
  const conversation = useConversation(projectId, refreshSession);
  const draftKey = 'bess-chat-draft:' + scope;
  const modelKey = 'bess-chat-model:' + catalog.accountId;
  const legacyModelKey = 'bess-chat-model:' + JSON.stringify([scope, catalog.activeId]);
  const [draft, setDraft] = useState(() => readPreference(draftKey));
  const [files, setFiles] = useState<File[]>([]);
  const [attachmentError, setAttachmentError] = useState('');
  const [readingFiles, setReadingFiles] = useState(false);
  const prepared = useRef<{ files: File[]; attachments: ChatAttachment[] }>(null);
  const sending = useRef(false);
  const [preferences, setPreferences] = useState<Record<string, { model?: string; effort?: ChatEffort }>>({});
  const chosen = preferences[catalog.accountId];
  const savedModel = chosen?.model ?? (readPreference(modelKey) || readPreference(legacyModelKey));
  const savedEffort = chosen?.effort ?? (readPreference(modelKey + ':effort') || readPreference(legacyModelKey + ':effort'));
  const effort = Object.hasOwn(effortLabels, savedEffort) ? savedEffort as ChatEffort : 'xhigh';
  const models = catalog.models ?? [];
  const useHostWorker = catalog.useHostWorker || undefined;
  const model = useHostWorker ? catalog.hostRuntime?.model?.slug ?? '' : models.some(({ slug }) => slug === savedModel) ? savedModel
    : models.some(({ slug }) => slug === preferredModel) ? preferredModel : '';
  const activeRun = conversation.chat?.activeRun ?? null;
  const clarification = conversation.clarification;
  const modelReady = !catalog.loading && (!catalog.accountId || !!model || catalog.models?.length === 0);
  const busy = conversation.busy || readingFiles;
  const canSend = !!conversation.chat && modelReady && (!!draft.trim() || !!files.length) && !activeRun && !busy && !conversation.recovering;

  function updateDraft(text: string) {
    setDraft(text);
    writePreference(draftKey, text);
  }

  async function send() {
    if (!canSend || sending.current) return;
    sending.current = true;
    const sent = draft;
    try {
      setAttachmentError('');
      if (files.length && prepared.current?.files !== files) {
        setReadingFiles(true);
        prepared.current = { files, attachments: await readAttachments(files) };
        setReadingFiles(false);
      }
      const attachments = prepared.current?.files === files ? prepared.current.attachments : undefined;
      const success = await conversation.send(sent.trim(), model || undefined, model === preferredModel ? effort : undefined,
        attachments, useHostWorker);
      if (!success) return;
      setFiles([]);
      prepared.current = null;
      setDraft((current) => {
        if (current !== sent) return current;
        writePreference(draftKey, '');
        return '';
      });
    } catch {
      setAttachmentError('Không đọc được tệp đính kèm. Hãy chọn lại tệp.');
    } finally {
      setReadingFiles(false);
      sending.current = false;
    }
  }

  return <section className="chat-dock" aria-label="Chat">
    <ChatToolbar openResearch={openResearch} />
    {!conversation.chat ? <div className="chat-empty" role="status"><h2>Đang tải hội thoại…</h2></div>
      : <ChatTranscript messages={conversation.chat.messages} activeRun={activeRun} activities={conversation.activities.runs} username={username}
        busy={conversation.busy || conversation.recovering || !modelReady} loadingOlder={conversation.loadingOlder}
        hasOlder={conversation.chat.nextBeforeSeq != null} loadOlder={conversation.loadOlder}
        retry={(runId) => { void conversation.retry(runId, model || undefined, model === preferredModel ? effort : undefined, useHostWorker); }}
        openArtifact={openArtifact} />}
    {activeRun && clarification && <ClarificationPrompt key={clarification.id} question={clarification}
      canAnswer={activeRun.author === username} busy={conversation.busy || conversation.recovering} error={conversation.error}
      answer={(choice) => conversation.answer(projectId, activeRun.id, clarification.id, choice)} />}
    {conversation.recovering && <div className="chat-inline-actions">
      <p role="status">Đang khôi phục kết nối với Studio…</p>
      <button type="button" className="icon-button" aria-label="Tải lại hội thoại" title="Tải lại hội thoại" onClick={conversation.refresh}>
        <RefreshCw size={15} />
      </button>
    </div>}
    {conversation.error && <p className="chat-error account-error" role="alert">{conversation.error}</p>}
    <ChatComposer text={draft} onTextChange={updateDraft} onSubmit={() => { void send(); }} model={model} effort={effort}
      catalog={catalog} canSend={canSend} busy={busy} running={activeRun?.author === username} autoFocus={focusComposer}
      files={files} attachmentError={attachmentError}
      addFiles={(incoming) => {
        if (sending.current) return;
        const issue = validateAttachments(files, incoming);
        setAttachmentError(issue);
        if (!issue && incoming.length) setFiles([...files, ...incoming]);
      }}
      removeFile={(index) => {
        setFiles((current) => current.filter((_, i) => i !== index));
        setAttachmentError('');
      }}
      onModelChange={(value) => {
        writePreference(modelKey, value);
        setPreferences((previous) => ({ ...previous, [catalog.accountId]: { ...previous[catalog.accountId], model: value } }));
      }}
      onEffortChange={(value) => {
        writePreference(modelKey + ':effort', value);
        setPreferences((previous) => ({ ...previous, [catalog.accountId]: { ...previous[catalog.accountId], effort: value } }));
      }}
      onStop={() => { if (activeRun) void conversation.stop(activeRun.id); }} />
  </section>;
}
