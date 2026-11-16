import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import type { Clarification, ClarificationAnswer } from './contracts';

export function ClarificationPrompt({ question, busy, error, canAnswer, answer }: {
  question: Clarification; busy: boolean; error: string; canAnswer: boolean;
  answer: (choice: ClarificationAnswer) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(canAnswer);
  const [value, setValue] = useState('');
  const [attempted, setAttempted] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    if (open && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [open]);

  async function send(choice: ClarificationAnswer) {
    setAttempted(true);
    if (await answer(choice)) {
      setSubmitted(true);
      dialog.current?.close();
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = value.trim();
    if (!text) return;
    if (question.inputType === 'number') {
      const numeric = Number(text);
      if (Number.isFinite(numeric)) void send({ value: numeric });
    } else {
      void send({ value: text });
    }
  }

  return <div className="chat-clarification">
    <p>{question.question}</p>
    {canAnswer && <button type="button" className="button" disabled={submitted}
      onClick={() => setOpen(true)}>{submitted ? 'Đã gửi câu trả lời' : 'Trả lời câu hỏi'}</button>}
    {open && <dialog ref={dialog} className="chat-clarification-dialog" aria-labelledby={heading} onClose={() => setOpen(false)}>
      <h2 id={heading}>{question.question}</h2>
      {!!question.options.length && <div className="chat-clarification-options">
        {question.options.map(({ id, label }) => <button key={id} type="button" className="button" disabled={busy}
          onClick={() => { void send({ optionId: id }); }}>{label}</button>)}
      </div>}
      <form onSubmit={submit}>
        <label>{question.options.length ? 'Nhập khác' : 'Câu trả lời'}{question.unit ? ' (' + question.unit + ')' : ''}
          <input type={question.inputType === 'number' ? 'number' : 'text'} value={value}
            step={question.inputType === 'number' ? 'any' : undefined} maxLength={500} required disabled={busy}
            onChange={(event) => setValue(event.target.value)} />
        </label>
        {attempted && error && <p role="alert" className="account-error">{error}</p>}
        <div className="chat-clarification-actions">
          <button type="button" className="button quiet" onClick={() => dialog.current?.close()}>Để sau</button>
          <button type="submit" className="button primary" disabled={busy || !value.trim()}>Gửi câu trả lời</button>
        </div>
      </form>
    </dialog>}
  </div>;
}
