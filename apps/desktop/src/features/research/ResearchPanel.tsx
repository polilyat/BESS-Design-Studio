import { FileCheck2, ListChecks, MapPin, RefreshCw, Search } from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { accountMenuId } from '../account';
import { errorMessage, request, type ChatGPTStatus, type ResearchDossier, type ResearchSite, type ResearchSource, type SiteRuleContext } from '../../desktop';
import './research.css';

const statusLabels = {
  queued: 'Đang chờ', running: 'Đang tra cứu', reviewable: 'Sẵn sàng duyệt',
  failed: 'Tra cứu thất bại', interrupted: 'Lượt tra cứu bị gián đoạn',
};
const sourceLabels = { fetched: 'Đã lấy nguồn', unavailable: 'Không tải được', catalog: 'Đầu mối tra cứu' };
const date = (value: string) => new Date(value).toLocaleString('vi-VN');
const siteName = ({ administrativeArea, locality, country }: ResearchSite) => [locality, administrativeArea, country].filter(Boolean).join(', ');

type ReviewDecision = 'approved' | 'rejected';
const ruleStateLabels = { available: 'Có thể bật', active: 'Đang áp dụng', suspended: 'Tạm dừng' };
const packetStateLabels = { missing: 'Chưa có bộ hồ sơ mẫu', current: 'Bộ hồ sơ mẫu khớp phương án', stale: 'Bộ hồ sơ mẫu thuộc phương án trước' };

function SourceReview({ source, ready, pending, review, apply, open }: {
  source: ResearchSource; ready: boolean; pending: boolean;
  review: (decision: ReviewDecision, clause: string, note: string) => Promise<void>;
  apply: () => Promise<void>;
  open: () => void;
}) {
  const guidance = source.category === 'official-guidance';
  const law = source.category === 'official-law';
  const [clause, setClause] = useState(source.review?.clause ?? (law ? source.locator ?? '' : ''));
  const [note, setNote] = useState(source.review?.note ?? '');
  const canApprove = !guidance && source.official && source.status === 'fetched' && !!source.excerpt && !!source.sha256;
  return <article className="research-source" aria-label="Chi tiết nguồn">
    <h3>{source.title}</h3>
    {(law || guidance) && <span className="tag">{law ? 'Văn bản pháp luật gốc' : 'Hướng dẫn chính thức'}</span>}
    <p>{[source.authority, source.edition].filter(Boolean).join(' · ')}</p>
    {source.scope && <p>{source.scope}</p>}
    <label>Địa chỉ nguồn
      <input type="url" readOnly value={source.url} onFocus={(event) => event.currentTarget.select()} />
    </label>
    <button type="button" className="button research-open" onClick={open}>Mở nguồn trong trình duyệt</button>
    {source.fetchedAt && <p>Tra cứu lúc {date(source.fetchedAt)}</p>}
    {source.excerpt && <blockquote>{source.excerpt}</blockquote>}
    {source.locator && <p>Tham chiếu tìm thấy · {source.locator}{source.page && ' · trang ' + source.page}</p>}
    {source.evidence && <p>{source.evidence}</p>}
    {source.detail && <p>{source.detail}</p>}
    {source.sha256 && <details><summary>Dấu vết nguồn</summary>
      {source.requestedUrl && <p>Địa chỉ yêu cầu <code>{source.requestedUrl}</code></p>}
      {source.catalogUrl && <p>Trang công bố <code>{source.catalogUrl}</code></p>}
      <p>SHA-256 {source.digestScope === 'response-body-prefix' ? '(phần đầu phản hồi)' : '(phản hồi đã tải)'} <code>{source.sha256}</code></p>
    </details>}
    {source.review && <p className="research-verdict">
      {source.review.decision === 'approved' ? 'Đã duyệt' : 'Đã loại'} · {date(source.review.reviewedAt)}
      {source.review.clause && ' · ' + source.review.clause}
    </p>}
    {source.appliedAt && <p className="research-applied"><FileCheck2 size={14} /> Đã ghi vào hồ sơ áp dụng · {date(source.appliedAt)}</p>}
    {ready && <div className="research-review">
      {canApprove ? <label>Điều khoản đã đối chiếu
        <input value={clause} maxLength={160} readOnly={law} onChange={(event) => setClause(event.target.value)} placeholder="Số điều khoản trong văn bản" />
      </label> : <p>{guidance ? 'Tài liệu dùng để tham khảo.' : 'Chưa đủ văn bản nguồn để duyệt điều khoản.'}</p>}
      <label>Ghi chú duyệt
        <textarea value={note} maxLength={1000} rows={2} onChange={(event) => setNote(event.target.value)} />
      </label>
      <div className="research-actions">
        <button type="button" className="button" disabled={pending} onClick={() => { void review('rejected', '', note.trim()); }}>Loại nguồn</button>
        <button type="button" className="button" disabled={pending || !canApprove || !clause.trim()}
          onClick={() => { void review('approved', clause.trim(), note.trim()); }}>Duyệt điều khoản</button>
        {source.review?.decision === 'approved' && (!source.appliedAt) &&
          <button type="button" className="button primary" disabled={pending || clause.trim() !== source.review.clause || note.trim() !== (source.review.note ?? '')}
            onClick={() => { void apply(); }}>Ghi vào hồ sơ áp dụng</button>}
      </div>
    </div>}
  </article>;
}

function SiteRules({ context, selectedDossier, activeDossier, pending, designBusy, error, refresh, selectDossier, enableRule, recordPacket, open }: {
  context: SiteRuleContext | undefined; selectedDossier: ResearchDossier | undefined; activeDossier: ResearchDossier | undefined;
  pending: boolean; designBusy: boolean; error: string; refresh: () => void; selectDossier: (id: string | null) => void;
  enableRule: (id: string, enabled: boolean) => void; recordPacket: (id: string) => void; open: (dossierId: string, sourceId: string) => void;
}) {
  const selected = context?.dossierId === selectedDossier?.id;
  const canSelect = context && selectedDossier?.status === 'reviewable' && selectedDossier.sources.some(({ appliedAt }) => appliedAt);
  const actionPending = pending || designBusy;
  const activeSite = activeDossier?.site ?? context?.site;
  return <section className="research-site-rules" aria-label="Quy tắc dự án">
    <div className="research-rules-heading">
      <h2><ListChecks size={16} /> Quy tắc dự án</h2>
      <button type="button" className="icon-button" title="Làm mới quy tắc" aria-label="Làm mới quy tắc" disabled={pending} onClick={refresh}><RefreshCw size={14} /></button>
    </div>
    {error && <p className="research-error" role="alert">{error}</p>}
    <p aria-live="polite">{context ? context.dossierId
      ? <>Hồ sơ đang dùng <strong>{activeSite ? siteName(activeSite) : context.dossierId}</strong>{context.dossierVersion != null && <> · phiên bản {context.dossierVersion}</>}</>
      : 'Dự án chưa chọn hồ sơ.' : !error && 'Đang tải bối cảnh quy tắc…'}</p>
    {selectedDossier && canSelect && !selected && <button type="button" className="button primary" disabled={actionPending}
      onClick={() => selectDossier(selectedDossier.id)}>Chọn hồ sơ này cho dự án</button>}
    {selectedDossier && context && !selected && !canSelect && <p className="research-note">Ghi ít nhất một điều khoản đã duyệt vào hồ sơ để chọn cho dự án.</p>}
    {context?.dossierId && <button type="button" className="button quiet" disabled={actionPending} onClick={() => selectDossier(null)}>Bỏ hồ sơ khỏi dự án</button>}
    {context?.dossierId && !context.rules.length && <p className="research-note">Chưa có điều khoản đủ điều kiện ánh xạ tới phép kiểm đã triển khai.</p>}
    {context?.dossierId && context.rules.length > 0 && <ul className="research-rule-list">
      {context.rules.map((rule) => <li key={rule.id} className={'research-rule ' + rule.state}>
        <div className="research-rule-heading"><strong>{rule.label}</strong><span className="tag">{ruleStateLabels[rule.state]}</span></div>
        <p>{[rule.authority, rule.sourceTitle, rule.clause].filter(Boolean).join(' · ')}</p>
        {rule.reason && <p className="research-note">{rule.reason}</p>}
        {rule.packetState && <p className="research-note">{packetStateLabels[rule.packetState]}{rule.packetRevisionId && <> · {rule.packetRevisionId}</>}. Dữ liệu giả lập.</p>}
        <div className="research-actions">
          <button type="button" className="button quiet" disabled={!rule.sourceId} title={rule.sourceUrl}
            aria-label={`Mở nguồn quy tắc ${rule.label}`} onClick={() => open(context.dossierId!, rule.sourceId)}>Mở nguồn</button>
          {rule.state !== 'suspended' && <button type="button" className={'button' + (rule.state === 'available' ? ' primary' : '')}
            disabled={actionPending} aria-label={`${rule.state === 'active' ? 'Tắt' : 'Bật'} phép kiểm ${rule.label}`}
            onClick={() => enableRule(rule.id, rule.state === 'available')}>{rule.state === 'active' ? 'Tắt phép kiểm' : 'Bật phép kiểm'}</button>}
          {rule.state === 'active' && (rule.packetState === 'missing' || rule.packetState === 'stale') &&
            <button type="button" className="button" disabled={actionPending} onClick={() => recordPacket(rule.id)}>Ghi bộ hồ sơ mẫu</button>}
        </div>
      </li>)}
    </ul>}
  </section>;
}

export function ResearchPanel({ revisionId, designBusy = false, onSiteRuleContextChange, account, refreshAccount, initialDossierId }: {
  revisionId: string; designBusy?: boolean; onSiteRuleContextChange?: (context: SiteRuleContext) => void;
  account?: ChatGPTStatus; refreshAccount: () => Promise<void>; initialDossierId?: string;
}) {
  const [dossiers, setDossiers] = useState<ResearchDossier[]>([]);
  const [dossierId, setDossierId] = useState(initialDossierId ?? '');
  useEffect(() => { if (initialDossierId) setDossierId(initialDossierId); }, [initialDossierId]);
  const [sourceId, setSourceId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [useChatGPT, setUseChatGPT] = useState(false);
  const [siteRules, setSiteRules] = useState<SiteRuleContext>();
  const [rulesBusy, setRulesBusy] = useState(false);
  const [rulesError, setRulesError] = useState('');
  const acceptedContextVersion = useRef<string | undefined>(undefined);
  const rulesInFlight = useRef(false);
  const rulesReadAgain = useRef(false);

  const merge = useCallback((incoming: ResearchDossier[]) => {
    setDossiers((previous) => {
      const byId = new Map(previous.map((item) => [item.id, item]));
      for (const item of incoming) {
        if ((byId.get(item.id)?.version ?? 0) <= item.version) byId.set(item.id, item);
      }
      return [...byId.values()].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    });
  }, []);
  const waiting = dossiers.some(({ status }) => status === 'queued' || status === 'running');
  useEffect(() => { setUseChatGPT(false); }, [account?.accounts.find((item) => item.active)?.id]);
  useEffect(() => {
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const next = await request('get_research', {});
        if (!disposed) merge(next);
      } catch (failure) {
        if (!disposed) setError(errorMessage(failure));
      }
      if (!disposed && waiting) timer = setTimeout(poll, 850);
    }
    void poll();
    return () => { disposed = true; clearTimeout(timer); };
  }, [merge, waiting]);
  useEffect(() => { if (!waiting) void refreshAccount(); }, [waiting, refreshAccount]);

  const dossier = dossiers.find(({ id }) => id === dossierId) ?? dossiers[0];
  const source = dossier?.sources.find(({ id }) => id === sourceId) ?? dossier?.sources[0];
  const activeDossier = dossiers.find(({ id }) => id === siteRules?.dossierId);

  const acceptRules = useCallback((context: SiteRuleContext) => {
    setSiteRules(context);
    if (acceptedContextVersion.current !== context.contextVersion) {
      acceptedContextVersion.current = context.contextVersion;
      onSiteRuleContextChange?.(context);
    }
  }, [onSiteRuleContextChange]);

  const fetchRules = useCallback(async () => {
    if (rulesInFlight.current) {
      rulesReadAgain.current = true;
      return;
    }
    rulesInFlight.current = true;
    setRulesBusy(true);
    setRulesError('');
    try {
      do {
        rulesReadAgain.current = false;
        acceptRules(await request('get_site_rule_context', {}));
      } while (rulesReadAgain.current);
    } catch (failure) { setRulesError(errorMessage(failure)); }
    finally { rulesInFlight.current = false; setRulesBusy(false); }
  }, [acceptRules]);

  useEffect(() => { void fetchRules(); }, [fetchRules, revisionId]);

  async function changeRules(change: { dossierId: string | null } | { ruleId: string; enabled: boolean } | { ruleId: string }) {
    if (!siteRules || rulesInFlight.current || designBusy) return;
    rulesInFlight.current = true;
    const expectedContextVersion = siteRules.contextVersion;
    setRulesBusy(true);
    setRulesError('');
    try {
      const context = 'dossierId' in change ? await request('set_site_rule_dossier', { ...change, expectedContextVersion })
        : 'enabled' in change ? await request('set_site_rule_enabled', { ...change, expectedContextVersion })
        : await request('record_site_rule_packet', { ...change, expectedContextVersion, expectedRevisionId: revisionId });
      acceptRules(context);
    } catch (failure) {
      setRulesError(errorMessage(failure));
      try { acceptRules(await request('get_site_rule_context', {})); } catch { /* Preserve the original error. */ }
    } finally {
      rulesInFlight.current = false;
      setRulesBusy(false);
      if (rulesReadAgain.current) void fetchRules();
    }
  }

  function openSource(dossierId: string, sourceId: string) {
    void request('open_research_source', { dossierId, sourceId }).catch((failure) => setError(errorMessage(failure)));
  }

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = new FormData(event.currentTarget);
    const value = (field: string) => String(input.get(field) ?? '').trim();
    setBusy(true);
    setError('');
    try {
      const next = await request('start_research', {
        country: value('country'), administrativeArea: value('administrativeArea'),
        locality: value('locality') || undefined, facilityType: value('facilityType'),
        useChatGPT: useChatGPT && account?.state === 'connected',
      });
      merge([next]);
      setDossierId(next.id);
      setSourceId('');
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }

  async function record(action: { decision: ReviewDecision; clause: string; note: string } | 'apply') {
    if (!dossier || !source || busy || designBusy || rulesInFlight.current) return;
    const params = { dossierId: dossier.id, expectedVersion: dossier.version, sourceId: source.id };
    setBusy(true);
    setError('');
    try {
      const next = action === 'apply' ? await request('apply_research', params)
        : await request('review_research', { ...params, decision: action.decision, clause: action.clause || undefined, note: action.note || undefined });
      merge([next]);
      if (siteRules?.dossierId === next.id) await fetchRules();
    } catch (failure) {
      setError(errorMessage(failure));
      try { merge(await request('get_research', {})); } catch { /* Preserve the review error. */ }
      if (siteRules?.dossierId === dossier.id) await fetchRules();
    } finally { setBusy(false); }
  }

  return <section className="panel-scroll research-panel" aria-label="Hồ sơ áp dụng">
    <form className="research-form" onSubmit={start}>
      <h2><MapPin size={16} /> Địa điểm công trình</h2>
      <div className="research-fields">
        <label>Quốc gia áp dụng<input name="country" required maxLength={160} /></label>
        <label>Tỉnh hoặc thành phố<input name="administrativeArea" required maxLength={120} /></label>
        <label>Quận, huyện hoặc xã (không bắt buộc)<input name="locality" maxLength={120} /></label>
        <label>Loại công trình<input name="facilityType" required maxLength={160} /></label>
      </div>
      {account?.state === 'connected'
        ? <label className="research-check"><input type="checkbox" checked={useChatGPT}
          onChange={(event) => setUseChatGPT(event.target.checked)} /> Gửi metadata nguồn đã lấy để ChatGPT gợi ý mục cần đọc</label>
        : <button className="button quiet" type="button" popoverTarget={accountMenuId}>Quản lý kết nối ChatGPT</button>}
      <p className="research-note">Khi cấu hình Brave, tìm kiếm gửi tên miền cơ quan tại khu vực và từ khóa kỹ thuật. Phường, xã và nội dung công trình lưu trên máy.</p>
      <button type="submit" className="button primary" disabled={busy || waiting}><Search size={14} /> Tra cứu quy chuẩn và PCCC</button>
    </form>

    {error && <p className="research-error" role="alert">{error}</p>}
    {!!dossiers.length && <label className="research-dossier-select">Hồ sơ đã tạo
      <select value={dossier?.id ?? ''} onChange={(event) => { setDossierId(event.target.value); setSourceId(''); setError(''); }}>
        {dossiers.map((item) => <option key={item.id} value={item.id}>{siteName(item.site)} · {date(item.createdAt)}</option>)}
      </select>
    </label>}
    <SiteRules context={siteRules} selectedDossier={dossier} activeDossier={activeDossier} pending={rulesBusy || busy} designBusy={designBusy} error={rulesError}
      refresh={() => { void fetchRules(); }} selectDossier={(id) => { void changeRules({ dossierId: id }); }}
      enableRule={(ruleId, enabled) => { void changeRules({ ruleId, enabled }); }} recordPacket={(ruleId) => { void changeRules({ ruleId }); }} open={openSource} />
    {dossier && <>
      <div className="research-dossier-heading"><h2>{siteName(dossier.site)}</h2><span className="tag" role="status">{statusLabels[dossier.status]}</span></div>
      {dossier.issues.length > 0 && <ul className="research-issues">{dossier.issues.map((item, i) => <li key={i}>{item}</li>)}</ul>}
      {dossier.summary && <details className="research-disclosure"><summary>Gợi ý đọc từ ChatGPT</summary><p>{dossier.summary}</p></details>}
      {(dossier.plan.length > 0 || dossier.queries.length > 0) && <details className="research-disclosure">
        <summary>Kế hoạch và truy vấn</summary>
        <ol>{[...dossier.plan, ...dossier.queries].map((item, i) => <li key={i}>{item}</li>)}</ol>
      </details>}
      {dossier.sources.some((item) => item.appliedAt) && <div className="research-register">
        <h3>Điều khoản trong hồ sơ áp dụng</h3>
        <ul>{dossier.sources.filter((item) => item.appliedAt).map((item) => <li key={item.id}>
          <button className="button" type="button" onClick={() => setSourceId(item.id)}>{item.review?.clause} · {item.title}</button>
        </li>)}</ul>
      </div>}
      <h3>Nguồn đã lưu <span className="research-note">· {dossier.sources.length}</span></h3>
      {dossier.sources.length > 0 && <div className="research-sources">
        <label>Chọn nguồn
          <select value={source?.id ?? ''} onChange={(event) => setSourceId(event.target.value)}>
            {dossier.sources.map((item) => <option key={item.id} value={item.id}>
              {item.appliedAt ? 'Đã áp dụng' : item.review?.decision === 'approved' ? 'Đã duyệt' : item.review?.decision === 'rejected' ? 'Đã loại' : sourceLabels[item.status]} · {item.title}
              {item.category === 'official-law' ? ' · ' + item.locator : item.category === 'official-guidance' ? ' · Hướng dẫn' : ''}
            </option>)}
          </select>
        </label>
        {source && <SourceReview key={dossier.id + '/' + source.id + '/' + (source.review?.reviewedAt ?? '')} source={source}
          ready={dossier.status === 'reviewable'} pending={busy || rulesBusy || designBusy} review={(decision, clause, note) => record({ decision, clause, note })} apply={() => record('apply')}
          open={() => openSource(dossier.id, source.id)} />}
      </div>}
    </>}
  </section>;
}
