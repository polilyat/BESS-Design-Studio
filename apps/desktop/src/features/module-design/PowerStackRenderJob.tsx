import { useEffect, useState } from 'react';
import { errorMessage, request } from '../../desktop';

type RenderRequest = { projectId: string; workflowId: string; expectedRevisionId: string; packId: string };
type Status = { status: string; error?: string; folder?: string; image?: string };

export function PowerStackRenderJob({ target }: { target: RenderRequest }) {
  const { projectId, workflowId, expectedRevisionId, packId } = target;
  const [requested, setRequested] = useState(false);
  const [starting, setStarting] = useState(false);
  const [run, setRun] = useState<Status>();
  const [showPreview, setShowPreview] = useState(false);
  const busy = starting || run?.status === 'queued' || run?.status === 'running';

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const current = await request('studio_render_status', { projectId, workflowId, expectedRevisionId, packId });
        if (!active) return;
        setRun(current);
        if (current.status === 'running' || current.status === 'queued') timer = setTimeout(poll, 1200);
        else setRequested(false);
      } catch (failure) {
        if (!active) return;
        if (requested) setRun({ status: 'failed', error: errorMessage(failure) });
        setRequested(false);
      }
    }
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [requested, projectId, workflowId, expectedRevisionId, packId]);

  return <>
    <div className="assembly-render-actions">
      <button type="button" className="button quiet" disabled={busy} onClick={async () => {
        setStarting(true);
        setShowPreview(false);
        try {
          const next = await request('studio_render_powerstack', target);
          if (next.error) setRun({ status: 'failed', error: next.error });
          else {
            setRun({ status: 'queued' });
            setRequested(true);
          }
        } catch (failure) {
          setRun({ status: 'failed', error: errorMessage(failure) });
        } finally { setStarting(false); }
      }}>{busy ? 'Đang render…' : `Render Pack ${packId.slice(5)}`}</button>
      {run?.status === 'completed' && <span role="status">Đã tạo bản render</span>}
      {run?.image && <button type="button" className="button quiet" aria-expanded={showPreview}
        onClick={() => setShowPreview(!showPreview)}>{showPreview ? 'Ẩn ảnh' : 'Xem ảnh'}</button>}
    </div>
    {run?.error && <p className="module-error assembly-basis" role="alert">{run.error}</p>}
    {showPreview && run?.image && <img className="assembly-render-preview" src={`data:image/png;base64,${run.image}`} alt="Ảnh render từ CAD của pack đang mở" />}
    {run?.folder && <p className="assembly-basis">Thư mục ảnh và GLB <code>{run.folder}</code></p>}
  </>;
}
