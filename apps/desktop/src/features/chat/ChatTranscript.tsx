import { Activity, ArrowDown, ArrowUpRight, Box, Check, ChevronRight, Circle, CircleAlert, ClipboardCheck,
  Database, FlaskConical, Hourglass, LoaderCircle, Paperclip, RotateCcw, Square } from 'lucide-react';
import { useLayoutEffect, useRef, useState } from 'react';
import type { ChatArtifact, ChatEffort, ChatMessage, ChatRun, ChatStageStatus } from './contracts';
import { effortLabels } from './ChatComposer';
import { type RunActivity } from './eventState';

const agentRole: Record<string, string> = {
  research: 'Nghiên cứu', cad: 'CAD', solver: 'Mô phỏng', review: 'Rà soát', mechanical: 'Cơ khí', electrical: 'Điện',
};
const stageStatus: Record<ChatStageStatus, string> = {
  queued: 'Đang chờ', running: 'Đang chạy', completed: 'Hoàn tất', failed: 'Lỗi',
  awaiting_input: 'Chờ trả lời', blocked: 'Chờ dữ liệu', insufficient: 'Chưa đủ cơ sở', cancelled: 'Đã dừng',
};
const stageGlyph = {
  queued: Circle, running: LoaderCircle, completed: Check, failed: CircleAlert,
  awaiting_input: Hourglass, blocked: Hourglass, insufficient: CircleAlert, cancelled: Square,
};
const artifactGlyph = {
  research: Database, simulation: FlaskConical, revision: ClipboardCheck, knowledge: Database, module: Box, cooling: FlaskConical,
};
const artifactLabel = {
  research: 'Hồ sơ áp dụng', simulation: 'Kết quả mô phỏng', revision: 'Kết quả kiểm tra revision',
  knowledge: 'Tri thức', module: 'Thiết kế module', cooling: 'Kết quả làm mát',
};
const artifactKey = ({type, id, panel, partId}: ChatArtifact) => `${type}:${id}:${panel ?? ''}:${partId ?? ''}`;
const isDraft = (item: ChatArtifact) => item.type === 'module' && !item.panel && !item.partId;

function RunModel({ model, effort }: Pick<ChatRun, 'model' | 'effort'>) {
  return model ? <small className="chat-run-model" title="Mô hình và mức suy luận của lượt này">
    {model}{effort && <span>{effortLabels[effort as ChatEffort] ?? effort}</span>}
  </small> : null;
}

function ArtifactButton({ item, openArtifact }: { item: ChatArtifact; openArtifact: (item: ChatArtifact) => void }) {
  const Icon = item.panel === 'simulation' ? FlaskConical : artifactGlyph[item.type];
  return <button type="button" className="chat-artifact" onClick={() => openArtifact(item)}>
    <Icon size={15} aria-hidden="true" /><span>{item.label || (item.partId ? 'Xem chi tiết trong 3D' : artifactLabel[item.type])}</span>
    <ArrowUpRight size={13} aria-hidden="true" />
  </button>;
}

function RunDetails({ activity, activeRun, canRetry, openArtifact, retry }: {
  activity: RunActivity; activeRun?: ChatRun; canRetry: boolean; openArtifact: (item: ChatArtifact) => void; retry: () => void;
}) {
  const latest = activity.stages.at(-1);
  const liveLabel = activeRun?.status === 'awaiting_input' ? 'Đang chờ câu trả lời'
    : activeRun?.status === 'awaiting_model' ? 'Đang chờ ChatGPT' : latest?.label ?? 'Đang xử lý…';
  const attention = activity.stages.filter(({ status }) => status === 'blocked' || status === 'insufficient' || status === 'failed').length;
  const artifactKeys = new Set(activity.artifacts.map(artifactKey));
  const recent = activity.artifacts.slice().reverse();
  const artifacts = [...recent.filter(isDraft), ...recent.filter((item) => !isDraft(item))];
  return <div className="chat-run-details">
    {activity.stages.length > 0 && <details className="chat-stages">
      <summary>
        {activeRun && activeRun.status !== 'awaiting_input' ? <LoaderCircle className="chat-spinner" size={15} aria-hidden="true" />
          : <Activity size={15} aria-hidden="true" />}
        <span className="chat-stage-name">{activeRun ? liveLabel : 'Luồng xử lý'}</span>
        {!activeRun && attention > 0 && <span className="chat-attention">{attention} mục cần xem</span>}
        <ChevronRight className="chat-stage-chevron" size={14} aria-hidden="true" />
      </summary>
      <ol>{activity.stages.map(({ seq, taskId, label, role, error, status, artifact }) => {
        const Icon = status ? stageGlyph[status] ?? Activity : Activity;
        return <li key={taskId ?? seq} data-status={status}>
          <Icon size={14} className={status === 'running' ? 'chat-spinner' : undefined} aria-hidden="true" />
          <div><span>{label}</span>
            {error && <small className="chat-stage-error">{error}</small>}
            {artifact && !artifactKeys.has(artifactKey(artifact)) && <ArtifactButton item={artifact} openArtifact={openArtifact} />}
          </div>
          {status && <small className="chat-stage-status">{stageStatus[status]}</small>}
          {role && agentRole[role] && <span className="sr-only">{agentRole[role]}</span>}
        </li>;
      })}</ol>
    </details>}
    {activeRun && !latest && <p className="chat-waiting"><LoaderCircle className="chat-spinner" size={14} aria-hidden="true" />{liveLabel}</p>}
    {!!activity.artifacts.length && <ul className="chat-artifacts" aria-label="Kết quả lượt chạy">
      {artifacts.map((item) => <li key={artifactKey(item)}>
        <ArtifactButton item={item} openArtifact={openArtifact} />
      </li>)}
    </ul>}
    {activity.status === 'failed' && <p className="account-error">{activity.error || 'Lượt chạy gặp lỗi.'}</p>}
    {activity.status === 'cancelled' && <p className="subtle">Đã dừng lượt chạy.</p>}
    {!activeRun && (activity.status === 'failed' || activity.status === 'cancelled') && <button type="button" className="button quiet"
      disabled={!canRetry} onClick={retry}><RotateCcw size={13} /> Thử lại lượt chạy</button>}
  </div>;
}

type TranscriptProps = {
  messages: ChatMessage[];
  activeRun: ChatRun | null;
  username: string;
  activities: Record<string, RunActivity>;
  loadingOlder: boolean;
  hasOlder: boolean;
  busy: boolean;
  loadOlder: () => Promise<void>;
  retry: (runId: string) => void;
  openArtifact: (item: ChatArtifact) => void;
};

export function ChatTranscript({ messages, activeRun, activities, loadingOlder, hasOlder, username,
  busy, loadOlder, retry, openArtifact }: TranscriptProps) {
  const scroll = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const prepend = useRef<{ height: number; top: number; firstSeq?: number }>(null);
  const [follow, setFollow] = useState(true);
  const active = activeRun && activities[activeRun.id];
  const finalMessages = new Set(messages.filter(({ role }) => role === 'assistant').map(({ runId }) => runId));
  const detailsOwners = new Map(messages.filter(({ runId }) => runId).map(({ seq, runId }) => [runId, seq]));
  const runAuthors = new Map(messages.filter(({ runId, role }) => runId && role === 'user').map(({ author, runId }) => [runId, author]));
  const firstSeq = messages[0]?.seq;

  useLayoutEffect(() => {
    const element = scroll.current;
    if (!element) return;
    if (prepend.current && prepend.current.firstSeq !== firstSeq) {
      element.scrollTop = prepend.current.top + element.scrollHeight - prepend.current.height;
      prepend.current = null;
    } else if (pinned.current && !prepend.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages, firstSeq, active, activities]);

  function restoreFollow() {
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
    pinned.current = true;
    setFollow(true);
  }

  async function older() {
    const element = scroll.current;
    if (!element) return;
    prepend.current = { height: element.scrollHeight, top: element.scrollTop, firstSeq };
    await loadOlder();
    requestAnimationFrame(() => { prepend.current = null; });
  }

  return <div className="chat-transcript-wrap">
    <div className="chat-transcript" ref={scroll} tabIndex={0} aria-label="Lịch sử hội thoại" role="region"
      onScroll={(event) => {
        const { scrollHeight, scrollTop, clientHeight } = event.currentTarget;
        const nearEnd = scrollHeight - scrollTop - clientHeight < 52;
        pinned.current = nearEnd;
        setFollow(nearEnd);
      }}>
      {hasOlder && <button type="button" className="button quiet chat-older" disabled={loadingOlder}
        onClick={() => { void older(); }}>{loadingOlder ? 'Đang tải…' : 'Tải tin nhắn trước'}</button>}
      {!messages.length && !activeRun && <div className="chat-empty"><h2>Bạn muốn kiểm tra điều gì?</h2>
        <p>Hỏi về thiết kế hiện tại hoặc yêu cầu agent tra cứu và chạy mô phỏng.</p></div>}
      {messages.map((message) => {
        const runId = message.runId;
        const activity = runId ? activities[runId] : undefined;
        const showDetails = runId && activity && detailsOwners.get(runId) === message.seq && activeRun?.id !== runId;
        return <div key={message.seq} className="chat-turn">
          <article className={'chat-message ' + message.role} aria-label={message.author || (message.role === 'user' ? 'Bạn' : 'Agent')}>
            <header><strong>{message.author || (message.role === 'user' ? 'Bạn' : 'Agent')}</strong>
              {message.role === 'assistant' && <RunModel model={message.model} effort={message.effort} />}</header>
            {message.text && <p>{message.text}</p>}
            {!!message.attachments?.length && <ul className="chat-attachments" aria-label="Tệp đã gửi">
              {message.attachments.map((file, index) => <li key={file.sha256 + ':' + index}>
                <Paperclip size={13} aria-hidden="true" /><span title={file.name}>{file.name}</span>
              </li>)}
            </ul>}
          </article>
          {showDetails && <RunDetails activity={activity} openArtifact={openArtifact}
            canRetry={!activeRun && !busy && runAuthors.get(runId) === username} retry={() => retry(runId)} />}
        </div>;
      })}
      {activeRun && !finalMessages.has(activeRun.id) && <article className="chat-message assistant" aria-label="Agent đang xử lý">
        <header><strong>Studio</strong><RunModel model={activeRun.model} effort={activeRun.effort} /></header>
        {active?.text && <p>{active.text}</p>}
        <RunDetails activity={active ?? { stages: [], artifacts: [], text: '' }} activeRun={activeRun}
          openArtifact={openArtifact} canRetry={false} retry={() => {}} />
      </article>}
    </div>
    {!follow && <button type="button" className="button chat-jump" onClick={restoreFollow}><ArrowDown size={14} /> Đến tin mới nhất</button>}
    <span className="sr-only" role="status" aria-atomic="true">{activeRun?.status === 'awaiting_input' ? 'Agent đang chờ câu trả lời'
      : activeRun ? (active?.stages.at(-1)?.label ?? 'Agent đang xử lý') : ''}</span>
  </div>;
}
