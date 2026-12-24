import { useEffect, useRef, useState, type ReactNode } from 'react';
import { surveyCell, replaceSurveyCell } from './surveyCell';
import { problem } from './transport';
import type { PointMm, SavedSurveyDraft, Snapshot, SurveyDraftContent, SurveyDraftState, SurveyInput, SurveyMapping, SurveyPreview, SurveySite, WorkspaceCall } from './contracts';

const mappingFields = [
  ['equipmentId', 'Thiết bị'], ['portId', 'Cổng'], ['x', 'Tọa độ X'], ['y', 'Tọa độ Y'], ['z','Cao độ Z (tùy chọn)'], ['unit', 'Đơn vị'],
] as const;
const emptyMapping: SurveyMapping = { equipmentId: '', portId: '', x: '', y: '', unit: '' };
const textFields = [
  ['coordinateBasis', 'Mốc tọa độ', 1200], ['timeZone', 'Múi giờ khảo sát', 120],
  ['measurementBoundary', 'Ranh giới đo khảo sát', 1200],
] as const;
const numberFields = [
  ['powerKw', 'Công suất (kW)'], ['energyKwh', 'Năng lượng (kWh)'],
  ['loadKw', 'Phụ tải (kW)'], ['ambientC', 'Nhiệt độ môi trường (°C)'],
] as const;
const rowActions = { add: 'Thêm cổng', update: 'Đổi tọa độ', unchanged: 'Giữ nguyên' };
const point = (value: PointMm | null) => value ? [value.xMm,value.yMm,...(value.zMm!=null?[value.zMm]:[])].join(', ') : '—';
const pageSize = 50;

type SurveyFile = Pick<SurveyInput, 'filename' | 'csvText' | 'originalCsvText'> & Pick<SurveyPreview, 'headers'>;
type Props = {
  snapshot: Snapshot; call: WorkspaceCall; active:boolean; canEdit: boolean; busy: boolean; dirty: boolean;
  onCommit: (input: SurveyInput) => Promise<boolean>;
  onConditions: () => void;
};

export function SurveyImport({ snapshot, call, active, canEdit, busy, dirty, onCommit, onConditions }: Props) {
  const request = useRef(0);
  const [file, setFile] = useState<SurveyFile>();
  const [mapping, setMapping] = useState(emptyMapping);
  const [sourceVersion, setSourceVersion] = useState('1');
  const [siteSurvey, setSiteSurvey] = useState<SurveySite>({});
  const [review, setReview] = useState<{ input: SurveyInput; preview: SurveyPreview }>();
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [draftState, setDraftState] = useState<SurveyDraftState>();
  const [linkedVersion, setLinkedVersion] = useState<number>();
  const [linkedContent, setLinkedContent] = useState<SurveyDraftContent>();
  const [draftBusy, setDraftBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const draftRequest = useRef(0);
  useEffect(() => {
    if (!active || !canEdit) return;
    const ticket = ++draftRequest.current;
    call('get_design_survey_draft',{}).then(data => {
      if (ticket === draftRequest.current) setDraftState(data);
    }, err => { if(ticket === draftRequest.current) setError(problem(err)); });
    return () => {draftRequest.current++;};
  },[call,active,canEdit,refresh]);
  const working:SurveyDraftContent|undefined = file ? {filename:file.filename,csvText:file.csvText,originalCsvText:file.originalCsvText,
    sourceVersion:sourceVersion.trim(),mapping,siteSurvey} : undefined;
  const currentLink = linkedVersion!==undefined && linkedVersion===draftState?.draftVersion
    && draftState.baseRevision===snapshot.revision && working?.filename===linkedContent?.filename
    && working?.originalCsvText===linkedContent?.originalCsvText && working?.csvText===linkedContent?.csvText && working?.sourceVersion===linkedContent?.sourceVersion
    && mappingFields.every(([key])=>mapping[key]===linkedContent?.mapping[key])
    && [...textFields,...numberFields].every(([key])=>siteSurvey[key]===linkedContent?.siteSurvey?.[key]);
  useEffect(() => () => { request.current++; }, []);

  const last = snapshot.surveyImports?.at(-1);
  const currentReview = review?.preview.baseRevision === snapshot.revision ? review : undefined;
  const blocked = busy || dirty || draftBusy;
  const mappedColumns=Object.values(mapping).filter(Boolean);
  const completeMapping = mappingFields.every(([key]) => key==='z'||mapping[key])
    && new Set(mappedColumns).size === mappedColumns.length;
  const canPreview = !!file?.headers.length && !!sourceVersion.trim() && completeMapping && !blocked && !loading;

  function clear(status = '') {
    request.current++;
    setFile(undefined);
    setMapping(emptyMapping);
    setSourceVersion('1');
    setSiteSurvey({});
    setReview(undefined);
    setLoading(false);
    setMessage(status);
    setError('');
    setLinkedVersion(undefined); setLinkedContent(undefined);
  }

  async function draftAction(action:'save'|'open'|'discard') {
    if(!draftState || blocked || loading || !canEdit)return;
    setDraftBusy(true); setError(''); setMessage('');
    try {
      if(action==='save' && working) {
        const next=await call('save_design_survey_draft',{...working,expectedRevision:snapshot.revision,
          expectedDraftVersion:linkedVersion??draftState.draftVersion});
        setDraftState(next);setLinkedVersion(next.draftVersion);setLinkedContent(working);
        setMessage('Đã lưu nháp khảo sát riêng của bạn. Phiên bản thiết kế giữ nguyên.');
      } else if(action==='discard') {
        const next=await call('discard_design_survey_draft',{expectedDraftVersion:linkedVersion??draftState.draftVersion});
        setDraftState(next); clear('Đã xóa nháp khảo sát đã lưu.');
      } else if(action==='open') {
        const state:SavedSurveyDraft=await call('get_design_survey_draft',{});
        setDraftState(state);
        const draft=state.draft;
        if (!draft) {clear('Chưa có nháp khảo sát đã lưu.');return;}
        const restored:SurveyDraftContent = {filename:draft.filename,csvText:draft.csvText,originalCsvText:draft.originalCsvText,
          sourceVersion:draft.sourceVersion,mapping:draft.mapping,siteSurvey:draft.siteSurvey??{}};
        const headerRequest={...restored,expectedRevision:snapshot.revision,sourceVersion:draft.sourceVersion||'1'};
        await readPreview(headerRequest, preview=>{
          setFile({filename:draft.filename,csvText:draft.csvText,originalCsvText:draft.originalCsvText,headers:preview.headers});
          setMapping(draft.mapping);setSourceVersion(draft.sourceVersion);setSiteSurvey(restored.siteSurvey??{});
          setLinkedVersion(state.draftVersion);setLinkedContent(restored);
          setMessage('Đã mở nháp khảo sát · hồ sơ nền '+draft.baseRevision+'.');
          if(!preview.valid)setReview({input:headerRequest,preview});
        });
      }
    } catch(err){setError(problem(err));setRefresh(n=>n+1);}
    finally{setDraftBusy(false);}
  }

  async function readPreview(input: SurveyInput, receive: (preview: SurveyPreview) => void) {
    const ticket = ++request.current;
    setReview(undefined);
    setError('');
    setMessage('');
    setLoading(true);
    try {
      const preview = await call('preview_design_survey', input);
      if (ticket !== request.current) return;
      if (preview.projectId !== snapshot.projectId || preview.baseRevision !== input.expectedRevision) {
        throw new Error('Bản xem trước không khớp dự án và phiên bản đang mở. Hãy mở lại hồ sơ.');
      }
      receive(preview);
    } catch (err) {
      if (ticket === request.current) setError(problem(err));
    } finally {
      if (ticket === request.current) setLoading(false);
    }
  }

  async function chooseFile(selected: File) {
    const ticket = ++request.current;
    setFile({ filename: selected.name, csvText: '', headers: [] });
    setMapping(emptyMapping);
    setReview(undefined);
    setError('');
    setMessage('');
    setLoading(true);
    try {
      if (selected.size > 1024 ** 2) throw new Error('Tệp CSV vượt quá 1 MiB.');
      const bytes = await selected.arrayBuffer();
      if (ticket !== request.current) return;
      let csvText: string;
      try {
        csvText = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
      } catch {
        throw new Error('Hãy lưu lại tệp CSV bằng mã hóa UTF-8.');
      }
      const input = { filename: selected.name, csvText, expectedRevision: snapshot.revision, sourceVersion: '1', mapping: emptyMapping };
      await readPreview(input, preview => {
        setFile({ filename: selected.name, csvText, headers: preview.headers });
        const nextMapping = {...emptyMapping};
        for (const [key] of mappingFields) {
          const existing=mapping[key];
          if(existing&&preview.headers.includes(existing)) nextMapping[key]=existing;
        }
        for (const [key] of mappingFields) {
          const match=preview.headers.find(header=>header.toLowerCase()===key.toLowerCase()&&!Object.values(nextMapping).includes(header));
          if (!nextMapping[key]&&match) nextMapping[key]=match;
        }
        setMapping(nextMapping);
        if (!preview.headers.length) setReview({ input, preview });
      });
    } catch (err) {
      if (ticket === request.current) {
        setError(problem(err));
        setLoading(false);
      }
    }
  }

  function changeSite<K extends keyof SurveySite>(field: K, value: SurveySite[K]) {
    setSiteSurvey(previous => ({ ...previous, [field]: value }));
    setReview(undefined);
  }

  function siteValue(key: keyof SurveySite) {
    return (siteSurvey[key] === undefined ? snapshot.design.siteSurvey?.[key] : siteSurvey[key]) ?? '';
  }

  function correct(csvText: string) {
    if (!file || !currentReview || blocked || loading || !canEdit) return;
    const originalCsvText = file.originalCsvText ?? file.csvText;
    setFile({ ...file, csvText, originalCsvText });
    const input = { ...currentReview.input, csvText, originalCsvText };
    void readPreview(input, preview => setReview({ input, preview }));
  }

  async function commit() {
    if (!currentReview?.preview.valid || !canEdit || blocked || loading) return;
    setReview(undefined);
    if (linkedVersion!==undefined && !currentLink) return;
    if (await onCommit({...currentReview.input,...(currentLink?{draftVersion:linkedVersion}:{})})) {
      clear();setRefresh(n=>n+1);
    }
  }

  return <section className="dw-editor dw-survey" aria-labelledby="dw-survey-title">
    <h3 id="dw-survey-title">Nhập khảo sát thiết bị và cổng</h3>
    <div className="dw-survey-context">
      <span>Địa điểm · {snapshot.design.designBasis?.site || 'Chưa khai báo'}</span>
      {snapshot.design.designBasis?.sourceKind === 'synthetic' && <strong>Hồ sơ mẫu / giả định</strong>}
      <button type="button" className="button" onClick={onConditions}>Cơ sở thiết kế</button>
    </div>
    <p>Tệp CSV UTF-8 phân cách bằng dấu phẩy. Mỗi dòng ghi một cổng và đơn vị dài của tọa độ X, Y.</p>
    {!canEdit && <p>Quyền chỉ đọc · Có thể xem trước khảo sát.</p>}
    {dirty && <p role="status">Lưu hoặc hủy bản nháp thiết kế trước khi nhập khảo sát.</p>}
    {canEdit && draftState?.hasDraft && <div className="dw-survey-context">
      <strong>Nháp khảo sát cá nhân · bản {draftState.draftVersion} · hồ sơ nền {draftState.baseRevision}</strong>
      <button className="button" disabled={blocked||loading} onClick={()=>void draftAction('open')}>Mở nháp đã lưu</button>
      <button className="button" disabled={blocked||loading} onClick={()=>void draftAction('discard')}>Xóa nháp đã lưu</button>
    </div>}
    <form onSubmit={event => {
      event.preventDefault();
      if (!file || !canPreview) return;
      const input = {
        expectedRevision: snapshot.revision, filename: file.filename, csvText: file.csvText, originalCsvText: file.originalCsvText,
        mapping, sourceVersion: sourceVersion.trim(), siteSurvey,
      };
      void readPreview(input, preview => setReview({ input, preview }));
    }}>
      <fieldset disabled={blocked || loading}>
        <div className="dw-fields">
          <div className="dw-survey-picker">
            <label htmlFor="dw-survey-file">Tệp khảo sát CSV</label>
            <div className="dw-survey-file-control">
              <input id="dw-survey-file" type="file" accept=".csv,text/csv" aria-describedby="dw-survey-filename" onChange={event => {
                const selected = event.currentTarget.files?.[0];
                event.currentTarget.value = '';
                if (selected) void chooseFile(selected);
              }} />
              <span aria-hidden="true" className="button">Chọn tệp</span>
              <span id="dw-survey-filename" title={file?.filename}>{file?.filename ?? 'Chưa chọn tệp'}</span>
            </div>
          </div>
          <label>Phiên bản nguồn
            <input required maxLength={120} value={sourceVersion} onChange={event => {
              setSourceVersion(event.target.value);
              setReview(undefined);
            }} />
          </label>
        </div>
        {!!file?.headers.length && <div className="dw-fields" role="group" aria-label="Ánh xạ cột CSV">
          {mappingFields.map(([key, label]) => <label key={key}>{label}
            <select required={key!=='z'} value={mapping[key]??''} onChange={event => {
              const header = event.target.value;
              setMapping(previous => ({ ...previous, [key]: key==='z'&&!header ? undefined : header }));
              setReview(undefined);
            }}>
              <option value="">{key==='z'?'Giữ cao độ hiện có':'Chọn cột'}</option>
              {file.headers.map(header => <option key={header} value={header}
                disabled={mappingFields.some(([field]) => field !== key && mapping[field] === header)}>{header}</option>)}
            </select>
          </label>)}
          {mapping.z&&<p>Ô Z trống giữ cao độ đã lưu. Giá trị Z dùng đơn vị chiều dài của dòng khảo sát.</p>}
        </div>}
        <details>
          <summary>Điều kiện tại hiện trường</summary>
          <div className="dw-fields">
            {textFields.map(([key, label, maxLength]) => <label key={key}>{label}
              <input maxLength={maxLength} value={siteValue(key)}
                placeholder={key === 'timeZone' ? 'Asia/Ho_Chi_Minh' : undefined}
                onChange={event => changeSite(key, event.target.value)} />
            </label>)}
            {numberFields.map(([key, label]) => <label key={key}>{label}
              <input type="number" step="any" value={siteValue(key)}
                onChange={event => changeSite(key, event.target.value === '' ? null : event.target.valueAsNumber)} />
            </label>)}
          </div>
        </details>
        <div className="dw-fields">
          <button className="button" disabled={!canPreview}>Xem trước khảo sát</button>
          {canEdit && file && <button type="button" className="button"
            disabled={!draftState||!file.csvText||currentLink||(draftState.hasDraft&&linkedVersion===undefined)}
            onClick={()=>void draftAction('save')}>Lưu nháp khảo sát</button>}
          {currentReview?.preview.valid && <button type="button" className="button primary"
            disabled={!canEdit || loading || (linkedVersion!==undefined&&!currentLink)} onClick={() => void commit()}>Áp dụng nhập khảo sát</button>}
        </div>
      </fieldset>
      {linkedVersion!==undefined&&!currentLink&&<p>Nháp đã thay đổi. Lưu nháp trên phiên bản hiện tại trước khi áp dụng.</p>}
      {(file || loading || error || Object.keys(siteSurvey).length > 0 || sourceVersion !== '1') &&
        <button type="button" className="button" disabled={busy} onClick={() => clear('Đã hủy nhập khảo sát.')}>Hủy nhập</button>}
    </form>
    {loading && <p role="status">Đang kiểm tra tệp khảo sát…</p>}
    {message && <p role="status">{message}</p>}
    {error && <p role="alert">{error}</p>}
    {review && !currentReview && <p role="status">Hồ sơ đã đổi phiên bản. Xem trước lại trước khi áp dụng.</p>}
    {currentReview && <SurveyReview key={currentReview.preview.sha256} preview={currentReview.preview} csvText={currentReview.input.csvText}
      correct={canEdit && !blocked && !loading ? correct : undefined} />}
    {last && <details className="dw-survey-source">
      <summary>Lần nhập gần nhất · {last.filename} · hồ sơ {last.revision}</summary>
      <p>Phiên bản nguồn {last.sourceVersion} · đơn vị nguồn {last.units.join(', ')} · Thiết kế D{last.designRevision} · CAD {last.cadRevision}</p>
      <p className="mono">SHA-256 bảng đã nhập {last.sha256}</p>
      {last.originalSha256 && <p className="mono">SHA-256 tệp gốc {last.originalSha256}</p>}
    </details>}
  </section>;
}

function SurveyReview({ preview, csvText, correct }: { preview: SurveyPreview; csvText: string; correct?: (text: string) => void }) {
  const [edit, setEdit] = useState<{ row: number; column: string; cell: NonNullable<ReturnType<typeof surveyCell>> }>();
  const [value, setValue] = useState('');
  function editCell(row: number, column: string) {
    const cell = surveyCell(csvText, row, preview.headers.indexOf(column));
    if (cell) { setEdit({ row, column, cell }); setValue(cell.value); }
  }
  const [query,setQuery]=useState('');
  const term=query.trim().toLowerCase();
  const rows=term?preview.rows.filter(row=>String(row.row)===term||
    row.equipmentId.toLowerCase().includes(term)||row.portId.toLowerCase().includes(term)):preview.rows;
  const measuredZ=preview.rows.some(row=>row.sourceZ!==undefined);
  const changes = preview.rows.filter(row => row.action !== 'unchanged').length;
  const siteChanges = [...textFields, ...numberFields].filter(([key]) =>
    (preview.siteBefore?.[key] ?? '') !== (preview.siteAfter?.[key] ?? ''));
  return <section className="dw-survey-review" aria-label="Xem trước nhập khảo sát">
    <h4>Xem trước nhập khảo sát · hồ sơ {preview.baseRevision}</h4>
    {preview.valid ? <p role="status">{changes} cổng thêm hoặc đổi · {preview.rows.length - changes} giữ nguyên</p>
      : <p role="alert">{preview.issues.length} lỗi cần sửa. Sửa dữ liệu được chỉ ra rồi xem trước lại.</p>}
    {!!preview.issues.length && <SurveyTable title="Lỗi trong tệp khảo sát" headers={['Dòng', 'Cột', 'Lỗi cần sửa']} items={preview.issues}>
      {(issue, index) => <tr key={index}><td>{issue.row || '—'}</td><td>{issue.column === '$file' ? 'Tệp CSV' : issue.column}</td><td>{issue.message}
        {correct && issue.row > 1 && preview.headers.includes(issue.column) &&
          <button className="button" onClick={() => editCell(issue.row, issue.column)}>Sửa dòng {issue.row} · {issue.column}</button>}
      </td></tr>}
    </SurveyTable>}
    {edit && correct && <form className="dw-fields" onSubmit={event => {
      event.preventDefault(); correct(replaceSurveyCell(csvText, edit.cell, value)); setEdit(undefined);
    }}>
      <label>Dòng {edit.row} · {edit.column}<input autoFocus value={value} onChange={event => setValue(event.target.value)} /></label>
      <button className="button">Kiểm lại ô</button>
      <button type="button" className="button" onClick={() => setEdit(undefined)}>Hủy sửa ô</button>
    </form>}
    {preview.rows.length>pageSize&&<div className="dw-fields">
      <label>Tìm thiết bị, cổng hoặc dòng CSV<input type="search" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      {term&&<span role="status">Tìm thấy {rows.length} / {preview.rows.length} dòng</span>}
    </div>}
    {!!rows.length && <SurveyTable key={term} title="Chênh lệch cổng khảo sát" headers={[
      'Dòng', 'Thiết bị / Cổng', measuredZ?'X, Y, Z nguồn':'X, Y nguồn', 'Hiện tại (mm)', 'Sau nhập (mm)', 'Thay đổi',
    ]} items={rows}>
      {row => <tr key={row.row}>
        <td>{row.row}</td><td>{row.equipmentId} <small>{row.portId}</small></td>
        <td className="mono">{[row.sourceX,row.sourceY,...(measuredZ?[row.sourceZ??'—']:[])].join(', ')} {row.unit}</td>
        <td className="mono">{point(row.previous)}</td><td className="mono">{point({...row,zMm:row.zMm??row.previous?.zMm})}</td>
        <td>{rowActions[row.action]}</td>
      </tr>}
    </SurveyTable>}
    {!!siteChanges.length && <SurveyTable title="Thay đổi điều kiện tại hiện trường" headers={['Thông số', 'Hiện tại', 'Sau nhập']} items={siteChanges}>
      {([key, label]) => <tr key={key}><th scope="row">{label}</th>
        <td>{String(preview.siteBefore?.[key] ?? '') || '—'}</td><td>{String(preview.siteAfter?.[key] ?? '') || '—'}</td>
      </tr>}
    </SurveyTable>}
    <details className="dw-survey-source">
      <summary>Nguồn xem trước · {preview.filename} · phiên bản {preview.sourceVersion}</summary>
      <p className="mono">SHA-256 bảng xem trước {preview.sha256}</p>
      {preview.originalSha256 && <p className="mono">SHA-256 tệp gốc {preview.originalSha256}</p>}
    </details>
  </section>;
}

function SurveyTable<T>({ title, headers, items, children }: {
  title: string; headers: string[]; items: T[]; children: (item: T, index: number) => ReactNode;
}) {
  const [page, setPage] = useState(0);
  const first = page * pageSize;
  const end = Math.min(first + pageSize, items.length);
  return <div className="dw-survey-table">
    <div className="dw-tablewrap" tabIndex={0} role="region" aria-label={'Cuộn bảng ' + title}>
      <table aria-label={title}>
        <thead><tr>{headers.map(header => <th key={header} scope="col">{header}</th>)}</tr></thead>
        <tbody>{items.slice(first, end).map((item, index) => children(item, first + index))}</tbody>
      </table>
    </div>
    {items.length > pageSize && <div className="dw-fields" role="group" aria-label={'Trang bảng ' + title}>
      <button type="button" className="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Trang trước</button>
      <label>Dải dòng<select aria-label={'Dải dòng '+title} value={page} onChange={event=>setPage(Number(event.target.value))}>
        {Array.from({length:Math.ceil(items.length/pageSize)},(_,i)=>
          <option key={i} value={i}>{i*pageSize+1}–{Math.min((i+1)*pageSize,items.length)} / {items.length}</option>)}
      </select></label>
      <button type="button" className="button" disabled={end === items.length} onClick={() => setPage(page + 1)}>Trang sau</button>
    </div>}
  </div>;
}
