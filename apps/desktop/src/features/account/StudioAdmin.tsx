import { useEffect, useState, type FormEvent } from 'react';
import { errorMessage, request } from '../../desktop';
import { ProjectMembers } from './ProjectMembers';
import type { StudioUser } from './contracts';

export function StudioAdmin({ projectId, projectTitle, disabled }: { projectId: string | null; projectTitle?: string; disabled: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const [users, setUsers] = useState<StudioUser[]>([]);
  const [membersVersion, setMembersVersion] = useState(0);
  const [selected, setSelected] = useState('');
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!expanded) return;
    let live = true;
    void request('studio_admin_users', {}).then((value) => { if (live) setUsers(value); },
      (failure: unknown) => { if (live) setError(errorMessage(failure)); });
    return () => { live = false; };
  }, [expanded]);

  async function invite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const username = String(data.get('username') ?? '').trim();
    if (disabled || busy || !username) return;
    setError('');
    setCode('');
    setBusy(true);
    try {
      const role = String(data.get('projectRole') ?? '');
      const invited = await request('studio_admin_invite', {
        username, ...(projectId && { projectId, role }),
      });
      setUsers((current) => [...current.filter(({ id }) => id !== invited.user.id), invited.user]);
      setCode(invited.code);
      setMembersVersion((value) => value + 1);
      form.reset();
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }

  async function reset() {
    if (disabled || busy || !selected) return;
    setError('');
    setCode('');
    setBusy(true);
    try { setCode((await request('studio_admin_reset', { userId: selected })).code); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }

  return <details className="studio-admin" onToggle={(event) => {
    setExpanded(event.currentTarget.open);
    if (!event.currentTarget.open) setCode('');
  }}>
    <summary>Quản trị người dùng</summary>
    <form className="studio-account-form" onSubmit={(event) => { void invite(event); }}>
      <label className="studio-account-field">Tên đăng nhập mới<input name="username" required maxLength={64} /></label>
      {projectId && <label className="studio-account-field">Vai trò trong dự án hiện tại<select name="projectRole" defaultValue="editor">
        <option value="editor">Chỉnh sửa</option><option value="viewer">Xem</option>
      </select></label>}
      <button type="submit" className="button" disabled={disabled || busy}>Tạo mã kích hoạt</button>
    </form>
    {users.length > 0 && <div className="studio-account-form">
      <label className="studio-account-field">Tài khoản cần đặt lại mật khẩu<select value={selected} disabled={busy}
        onChange={(event) => setSelected(event.target.value)}>
        <option value="">Chọn tài khoản</option>
        {users.map(({ id, username }) => <option value={id} key={id}>{username}</option>)}
      </select></label>
      <button type="button" className="button" disabled={disabled || busy || !selected} onClick={() => { void reset(); }}>Tạo mã đặt lại</button>
    </div>}
    {expanded && projectId && <ProjectMembers key={projectId} projectId={projectId} title={projectTitle ?? projectId} version={membersVersion} disabled={disabled || busy} />}
    {code && <label className="studio-account-field studio-admin-code">Mã dùng một lần<input value={code} readOnly
      onFocus={(event) => event.currentTarget.select()} /></label>}
    {error && <p className="account-error" role="alert">{error}</p>}
  </details>;
}
