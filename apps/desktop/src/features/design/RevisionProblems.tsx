import { useEffect, useState } from 'react';
import { errorMessage, request, type Snapshot } from '../../desktop';
import { Problems } from './WorkPanels';

export function RevisionProblems({ revisionId, close }: { revisionId: string; close: () => void }) {
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    void request('get_revision', { revisionId }).then((result) => {
      if (alive && result.revisionId === revisionId) setSnapshot(result);
      else if (alive) setError('Kết quả trả về không khớp revision yêu cầu.');
    }, (failure) => {
      if (alive) setError(errorMessage(failure));
    });
    return () => { alive = false; };
  }, [revisionId]);
  return <section className="revision-problems" aria-label="Kết quả kiểm tra revision đã lưu">
    <header><strong>{revisionId} · Kết quả đã lưu</strong>
      <button className="button quiet" type="button" onClick={close}>Về revision hiện tại</button>
    </header>
    {error ? <p className="empty-copy" role="alert">{error}</p> : snapshot
      ? <Problems study={snapshot} selection={null} choose={() => {}} proposed={false} previewing={false} readOnly />
      : <p className="empty-copy" role="status">Đang tải kết quả kiểm tra…</p>}
  </section>;
}
