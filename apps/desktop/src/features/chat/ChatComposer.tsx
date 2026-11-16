import { ArrowUp, Paperclip, Square, X } from 'lucide-react';
import { useEffect, useRef, type FormEvent, type KeyboardEvent } from 'react';
import type { ChatGPTCatalog } from '../account';
import type { ChatEffort } from './contracts';
import { attachmentAccept, maxAttachments } from './attachments';

export const preferredModel = 'gpt-6.1-sol';
export const effortLabels: Record<ChatEffort, string> = { low: 'Low', medium: 'Medium', high: 'High', xhigh: 'XHigh', max: 'Max' };

type ComposerProps = {
  text: string;
  onTextChange: (text: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  model: string;
  onModelChange: (model: string) => void;
  effort: ChatEffort;
  onEffortChange: (effort: ChatEffort) => void;
  catalog: ChatGPTCatalog;
  canSend: boolean;
  busy: boolean;
  running: boolean;
  autoFocus?: boolean;
  files: File[];
  attachmentError: string;
  addFiles: (files: File[]) => void;
  removeFile: (index: number) => void;
};

export function ChatComposer({ text, onTextChange, onSubmit, onStop, model, onModelChange, effort,
  onEffortChange, catalog, canSend, busy, running, autoFocus, files, attachmentError, addFiles, removeFile }: ComposerProps) {
  const picker = useRef<HTMLInputElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (!autoFocus) return;
    const frame = requestAnimationFrame(() => {
      if (input.current?.offsetParent) input.current.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [autoFocus]);
  const modelPlaceholder = catalog.loading ? 'Đang tải mô hình…'
    : catalog.accountId ? 'Chọn mô hình' : 'Chưa liên kết ChatGPT';
  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (canSend) onSubmit();
  }

  function submitOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }

  return <div className="chat-composer-area">
    {catalog.error && <div className="chat-inline-actions">
      <p role="alert" className="account-error">{catalog.error}</p>
      <button type="button" className="button quiet" onClick={() => { void catalog.refresh(); }}>Tải lại mô hình</button>
    </div>}
    {catalog.models && !catalog.models.length && <p className="subtle">Tài khoản ChatGPT chưa có mô hình khả dụng.</p>}
    {attachmentError && <p className="chat-error account-error" role="alert">{attachmentError}</p>}
    <form className="chat-composer" onSubmit={send}
      onDragOver={(event) => { if (event.dataTransfer.types.includes('Files')) event.preventDefault(); }}
      onDrop={(event) => { if (event.dataTransfer.files.length) {
        event.preventDefault();
        if (!busy) addFiles(Array.from(event.dataTransfer.files));
      } }}>
      <textarea ref={input} aria-label="Tin nhắn cho agent" value={text} onChange={(event) => onTextChange(event.target.value)}
        onKeyDown={submitOnEnter} rows={3} maxLength={8000} placeholder="Hỏi về thiết kế, gửi ảnh hoặc tài liệu…"
        onPaste={(event) => {
          const pasted = Array.from(event.clipboardData.files);
          if (!pasted.length) return;
          if (!event.clipboardData.getData('text/plain')) event.preventDefault();
          if (!busy) addFiles(pasted);
        }} />
      <input ref={picker} type="file" multiple accept={attachmentAccept} hidden onChange={(event) => {
        addFiles(Array.from(event.currentTarget.files ?? []));
        event.currentTarget.value = '';
      }} />
      {!!files.length && <ul className="chat-attachments chat-draft-attachments" aria-label="Tệp đính kèm">
        {files.map((file, index) => <li key={file.name + ':' + index}>
          <Paperclip size={13} aria-hidden="true" /><span title={file.name}>{file.name}</span>
          <button className="icon-button" type="button" disabled={busy} aria-label={'Bỏ ' + file.name}
            onClick={() => removeFile(index)}><X size={13} /></button>
        </li>)}
      </ul>}
      <div className="chat-composer-actions">
        <div className="chat-model-options">
          <button type="button" className="icon-button" aria-label="Đính kèm tệp" title="Đính kèm tệp"
            disabled={busy || files.length >= maxAttachments} onClick={() => picker.current?.click()}><Paperclip size={15} /></button>
          {running && <span className="chat-next-run" aria-hidden="true">Lượt sau</span>}
          <select value={model} aria-label="Mô hình ChatGPT" title="Mô hình cho lượt mới"
            disabled={catalog.useHostWorker || !catalog.models?.length}
            onChange={(event) => onModelChange(event.target.value)}>
            {!model && <option value="">{modelPlaceholder}</option>}
            {catalog.models?.map(({ slug, displayName }) => <option key={slug} value={slug}>
              {displayName}{catalog.useHostWorker ? ' · Máy Windows' : ''}
            </option>)}
          </select>
          {model === preferredModel && <select aria-label="Mức suy luận" title="Mức suy luận cho lượt mới"
            value={effort} onChange={(event) => onEffortChange(event.target.value as ChatEffort)}>
            {(Object.keys(effortLabels) as ChatEffort[]).map((value) => <option value={value} key={value}>{effortLabels[value]}</option>)}
          </select>}
        </div>
        {running ? <button type="button" className="icon-button chat-send" title="Dừng lượt chạy" aria-label="Dừng lượt chạy"
          disabled={busy} onClick={onStop}><Square size={15} /></button>
          : <button type="submit" className="icon-button chat-send" aria-label="Gửi tin nhắn" title="Gửi tin nhắn (Enter)" disabled={!canSend}>
            <ArrowUp size={17} /></button>}
      </div>
    </form>
  </div>;
}
