import { LogOut, Server } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { request } from '../../desktop';
import { StudioAdmin } from './StudioAdmin';
import type { StudioAccount } from './useStudioAccount';
import './account.css';

declare const __STUDIO_SERVER_URL__: string;

type SignInMode = 'sign-in' | 'activate' | 'reset';
const signInLabels = { 'sign-in': 'Đăng nhập', activate: 'Kích hoạt', reset: 'Đặt lại mật khẩu' };
const fields = (form: HTMLFormElement) => {
  const data = new FormData(form);
  return (key: string) => String(data.get(key) ?? '');
};

export function StudioAccountSection({ studio }: { studio: StudioAccount }) {
  const { connection, busy, projectBusy, error, notice, change } = studio;
  const [mode, setMode] = useState<SignInMode>('sign-in');
  const [passwordOpen, setPasswordOpen] = useState(false);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const read = fields(form);
    const serverUrl = read('server').trim();
    const password = read('password');
    const ok = await change(() => mode === 'sign-in'
      ? request('studio_connect', { serverUrl, username: read('username').trim(), password })
      : mode === 'activate'
        ? request('studio_activate', { serverUrl, code: read('code').trim(), password })
        : request('studio_reset_password', { serverUrl, code: read('code').trim(), password }));
    if (ok) { form.reset(); setMode('sign-in'); }
  }

  async function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const read = fields(event.currentTarget);
    const ok = await change(() => request('studio_change_password', {
      currentPassword: read('currentPassword'), newPassword: read('newPassword'),
    }), 'Đã đổi mật khẩu Studio.');
    if (ok) setPasswordOpen(false);
  }

  return <section className="studio-account-section" aria-label="Tài khoản Studio">
    <div className="account-service">
      <strong><Server size={15} aria-hidden="true" /> Studio</strong>
      <span>{connection?.user?.username ?? (connection?.serverUrl ? 'Chưa đăng nhập' : 'Chế độ cục bộ')}</span>
    </div>
    {connection?.user ? <>
      <div className="account-row-actions">
        <button type="button" className="button" aria-expanded={passwordOpen} disabled={busy}
          onClick={() => setPasswordOpen((value) => !value)}>Đổi mật khẩu</button>
        <button type="button" className="button quiet" disabled={busy}
          onClick={() => { setPasswordOpen(false); void change(() => request('studio_sign_out', {})); }}>
          <LogOut size={14} /> Đăng xuất Studio
        </button>
      </div>
      {passwordOpen && <form className="studio-account-form" onSubmit={(event) => { void changePassword(event); }}>
        <label className="studio-account-field">Mật khẩu hiện tại<input name="currentPassword" type="password" autoComplete="current-password" required /></label>
        <label className="studio-account-field">Mật khẩu mới<input name="newPassword" type="password" autoComplete="new-password" required minLength={12} /></label>
        <button type="submit" className="button primary" disabled={busy}>Lưu mật khẩu</button>
      </form>}
      {connection.user.admin && <StudioAdmin key={connection.projectId} projectId={connection.projectId} projectTitle={studio.projects.find((item) => item.id === connection.projectId)?.title} disabled={busy} />}
    </> : <form className="studio-account-form" onSubmit={(event) => { void signIn(event); }}>
      <label className="studio-account-field">Địa chỉ máy chủ<input name="server" type="url"
        defaultValue={connection?.serverUrl ?? __STUDIO_SERVER_URL__} key={connection?.serverUrl ?? 'local'} required /></label>
      {mode === 'sign-in'
        ? <label className="studio-account-field">Tên đăng nhập<input name="username" autoComplete="username" required /></label>
        : <label className="studio-account-field">{mode === 'activate' ? 'Mã kích hoạt' : 'Mã đặt lại mật khẩu'}
          <input name="code" type="password" autoComplete="one-time-code" required /></label>}
      <label className="studio-account-field">{mode === 'sign-in' ? 'Mật khẩu' : 'Mật khẩu mới'}
        <input key={mode} name="password" type="password" required minLength={mode === 'sign-in' ? undefined : 12}
          autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'} /></label>
      <div className="account-row-actions">
        <button type="submit" className="button primary" disabled={busy}>{signInLabels[mode]}</button>
        {(Object.keys(signInLabels) as SignInMode[]).filter((value) => value !== mode).map((value) =>
          <button type="button" className="button quiet" key={value} disabled={busy} onClick={() => setMode(value)}>{signInLabels[value]}</button>)}
        {connection?.serverUrl && <button type="button" className="button quiet" disabled={busy}
          onClick={() => { void change(() => request('studio_sign_out', { forgetServer: true })); }}>Dùng chế độ cục bộ</button>}
      </div>
    </form>}
    {error && <p className="account-error" role="alert">{error}</p>}
    <p className="studio-account-status" role="status">{busy && !projectBusy ? 'Đang kết nối Studio…' : notice}</p>
  </section>;
}
