import { useEffect, useState } from 'react';
import { errorMessage, request } from '../../desktop';
import type { ProjectMember } from './contracts';

const roles = { owner: 'Chủ sở hữu', editor: 'Chỉnh sửa', reviewer: 'Duyệt', viewer: 'Xem' };

export function ProjectMembers({ projectId, title, version, disabled }: {
  projectId: string; title: string; version: number; disabled: boolean;
}) {
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [selection, setSelection] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [refresh, setRefresh] = useState(0);
  const member = members.find((row) => row.id === selection);

  useEffect(() => {
    let active = true;
    setConfirming(false);
    setMembers([]);
    setError('');
    void request('studio_admin_project_members', { projectId }).then(
      (rows) => { if (active) setMembers(rows); },
      (failure: unknown) => { if (active) setError(errorMessage(failure)); },
    );
    return () => { active = false; };
  }, [projectId, version, refresh]);

  async function remove() {
    if (!member || !confirming || busy || disabled) return;
    setBusy(true);
    setError('');
    try {
      const { removed } = await request('studio_admin_remove_project_member', { projectId, userId: member.id });
      setNotice(removed ? `Đã thu hồi quyền của ${member.username} trong ${title}.` : `${member.username} đã rời dự án.`);
      setSelection('');
      setConfirming(false);
      setRefresh((value) => value + 1);
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }

  return <section className="studio-account-form" aria-label="Thành viên dự án">
    <label className="studio-account-field">Thành viên của {title}<select value={selection}
      disabled={disabled || busy} onChange={(event) => { setSelection(event.target.value); setConfirming(false); setNotice(''); }}>
      <option value="">Chọn thành viên</option>
      {members.map((row) => <option key={row.id} value={row.id}>{row.username} · {roles[row.role]}</option>)}
    </select></label>
    {confirming && member ? <div>
      <p>Thu hồi quyền của {member.username} trong dự án {title}?</p>
      <button type="button" className="button" disabled={disabled || busy} onClick={() => { void remove(); }}>Xác nhận thu hồi</button>
      <button type="button" className="button quiet" disabled={busy} onClick={() => setConfirming(false)}>Hủy</button>
    </div> : <button type="button" className="button" disabled={disabled || busy || !member}
      onClick={() => setConfirming(true)}>Thu hồi quyền dự án</button>}
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
  </section>;
}
