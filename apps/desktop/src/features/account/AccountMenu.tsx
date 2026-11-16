import { CircleUserRound, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, request, type ChatGPTStatus } from '../../desktop';
import { StudioAccountSection } from './StudioAccountSection';
import type { ChatGPTCatalog } from './useChatGPTModels';
import type { StudioAccount } from './useStudioAccount';

const labels = {
  signed_out: 'Chưa kết nối', authorizing: 'Chờ xác nhận trong trình duyệt', connected: 'Đã kết nối',
  plan_unavailable: 'Chưa cấp quyền', error: 'Kết nối gặp lỗi', unavailable: 'Không khả dụng',
};

export const accountMenuId = 'linked-accounts';

export function useChatGPTAccount(enabled: boolean, scope: string) {
  const [result, setResult] = useState<{ scope: string; status: ChatGPTStatus }>();
  const status = result?.scope === scope ? result.status : undefined;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const sequence = useRef(0);
  const pending = useRef(false);

  const refresh = useCallback(async () => {
    const current = sequence.current;
    if (pending.current || !enabled) return;
    try {
      const next = await request('get_chatgpt', {});
      if (current === sequence.current) { setResult({ scope, status: next }); setError(''); }
    } catch (failure) {
      if (current === sequence.current) setError(errorMessage(failure));
    }
  }, [enabled, scope]);

  const changing = status?.state === 'authorizing' || !!status?.revocationPending;
  useEffect(() => {
    void refresh();
    if (!changing) return () => { sequence.current++; };
    const timer = setInterval(() => { void refresh(); }, 1250);
    return () => { clearInterval(timer); sequence.current++; };
  }, [changing, refresh]);

  async function change(action: () => Promise<ChatGPTStatus>) {
    if (pending.current || !enabled) return;
    pending.current = true;
    const current = ++sequence.current;
    setBusy(true);
    setError('');
    try {
      const next = await action();
      if (current === sequence.current) setResult({ scope, status: next });
    }
    catch (failure) { if (current === sequence.current) setError(errorMessage(failure)); }
    finally { pending.current = false; setBusy(false); }
  }

  return { status, busy, changing, error, refresh, change };
}

export function AccountMenu({ account, studio, catalog }: {
  account: ReturnType<typeof useChatGPTAccount>; studio: StudioAccount; catalog: ChatGPTCatalog;
}) {
  const { status, busy, changing, error, change, refresh } = account;
  const blocked = busy || changing;
  const canLinkChatGPT = (!studio.connection?.serverUrl || !!studio.connection.user) && !catalog.useHostWorker;

  return <>
    <button type="button" className="icon-button account-toggle" popoverTarget={accountMenuId}
      aria-label="Quản lý tài khoản" title="Quản lý tài khoản">
      <CircleUserRound size={19} />{!catalog.useHostWorker &&
        <span className={'status-dot ' + (status?.planUsageEnabled ? '' : 'offline')} aria-hidden="true" />}
    </button>
    <section id={accountMenuId} popover="auto" className="workbench-popover account-menu" aria-label="Quản lý tài khoản"
      onToggle={(event) => {
        if (event.newState === 'open') {
          if (!status || error) void refresh();
          void catalog.refreshHost();
        }
      }}>
      <header><h2>Tài khoản</h2>
        <button type="button" className="icon-button" popoverTarget={accountMenuId} popoverTargetAction="hide" aria-label="Đóng tài khoản liên kết"><X size={16} /></button>
      </header>
      <StudioAccountSection studio={studio} />
      {catalog.hostRuntime && <div className="account-service">
        <strong>Máy Windows{catalog.useHostWorker ? ' · Codex' : ''}</strong>
        <span>{catalog.hostRuntime.model?.displayName ?? 'Chưa có mô hình được cấu hình'}</span>
      </div>}
      {canLinkChatGPT && <><div className="account-service"><strong>ChatGPT / Codex</strong>
        <span role="status">{status?.revocationPending ? 'Đang ngắt kết nối' : status ? labels[status.state] : 'Đang kiểm tra kết nối'}</span>
      </div>
      {(error || (status?.state !== 'connected' && status?.message)) && <p className={error || status?.state === 'error' ? 'account-error' : 'subtle'}>{error || status?.message}</p>}
      {!!status?.accounts.length && <ul className="account-list">{status.accounts.map((item) =>
        <li key={item.id}>
          <div className="account-profile" title={item.email ?? undefined}>
            <strong>{item.name || item.email || 'Tài khoản ChatGPT'}</strong>
            {item.active && status.accounts.length > 1 && <small>Đang dùng</small>}
          </div>
          <div className="account-row-actions">
            {!item.active && item.connected && <button type="button" className="button" disabled={blocked}
              onClick={() => { void change(() => request('select_chatgpt_account', { accountId: item.id })); }}>Sử dụng</button>}
            {!item.planUsageEnabled && <button type="button" className="button" disabled={blocked}
              onClick={() => { void change(() => request('start_chatgpt', { accountId: item.id })); }}>
              {item.connected ? 'Cấp quyền sử dụng gói' : 'Kết nối lại'}</button>}
            {item.connected && <button type="button" className="button quiet" disabled={blocked}
              onClick={() => { void change(() => request('sign_out_chatgpt', { accountId: item.id })); }}>Ngắt kết nối</button>}
          </div>
        </li>)}</ul>}
      <div className="account-row-actions">
        {status?.state === 'authorizing'
          ? <button type="button" className="button" disabled={busy} onClick={() => { void change(() => request('sign_out_chatgpt', {})); }}>Hủy đăng nhập</button>
          : <button type="button" className="button primary" disabled={!status || blocked || status.state === 'unavailable'}
            onClick={() => { void change(() => request('start_chatgpt', status?.accounts.length ? { newAccount: true } : {})); }}>
            {status?.accounts.length ? 'Liên kết tài khoản khác' : 'Tiếp tục với ChatGPT'}</button>}
      </div>
      </>}
    </section>
  </>;
}
