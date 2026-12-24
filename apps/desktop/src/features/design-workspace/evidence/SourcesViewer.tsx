import { useEffect, useRef, useState } from 'react';
import type { Snapshot, WorkspaceCall } from '../contracts';
import { problem } from '../transport';
import type { OpenedSource, SourceInput, SourceList, SourceSummary } from './contracts';
import { downloadJSON } from './helpers';
import { SourceForm } from './SourceForm';

const statusText={active:'Đang áp dụng',replaced:'Đã thay thế',withdrawn:'Đã thu hồi'};

export function SourcesViewer({snapshot,call,assetIds,canEdit,focusVersion}:{
  snapshot:Snapshot;call:WorkspaceCall;assetIds:string[];canEdit:boolean;focusVersion?:string;
}) {
  const [history,setHistory]=useState(false),[filterSelection,setFilterSelection]=useState(!!assetIds.length);
  const [list,setList]=useState<SourceList>();
  const [open,setOpen]=useState<OpenedSource>();
  const [busy,setBusy]=useState(true),[message,setMessage]=useState(''),[error,setError]=useState('');
  const [form,setForm]=useState<SourceSummary|'add'>();
  const [refresh,setRefresh]=useState(0);
  const sequence=useRef(0);
  const projectId=snapshot.projectId,selectionKey=JSON.stringify(assetIds);
  const visibleOpen=open?.projectId===projectId?open:undefined;

  useEffect(()=>{
    const request=++sequence.current;
    setList(undefined);setOpen(undefined);setForm(undefined);setBusy(true);setError('');setMessage('');
    const scoped=filterSelection?JSON.parse(selectionKey) as string[]:[];
    async function load() {
      const fetched=await call('find_design_sources',{assetIds:scoped,includeHistorical:history||!!focusVersion});
      if(fetched.projectId!==projectId)throw Error('Kết quả tri thức thuộc dự án khác.');
      if(sequence.current!==request)return;
      setList(fetched);
      if(focusVersion&&fetched.items.some(item=>item.versionId===focusVersion)){
        const source=await call('open_design_source',{versionId:focusVersion});
        if(sequence.current===request&&source.projectId===projectId)setOpen(source);
      }
    }
    void load().catch(e=>{if(sequence.current===request)setError(problem(e));})
      .finally(()=>{if(sequence.current===request)setBusy(false);});
    return ()=>{sequence.current++;};
  },[call,projectId,snapshot.revision,selectionKey,filterSelection,history,refresh,focusVersion]);

  async function openSource(versionId:string,exportFile=false) {
    const request=++sequence.current;
    setError('');setMessage('');setBusy(true);
    if(!exportFile)setOpen(undefined);
    try {
      const source=await call('open_design_source',{versionId,export:exportFile});
      if(sequence.current!==request)return;
      if(source.projectId!==projectId)throw Error('Nguồn thuộc dự án khác.');
      setOpen(source);
      if(exportFile){
        downloadJSON('BESS-source-'+source.documentId+'-'+source.editionKey+'.json',{format:'bess-project-source/1',...source});
        setMessage('Đã xuất nguồn '+source.versionId+'.');
      }
    }catch(e){
      if(sequence.current===request){setOpen(undefined);setError(problem(e));}
    }finally{if(sequence.current===request)setBusy(false);}
  }

  async function save(data:SourceInput) {
    const request=++sequence.current;
    setBusy(true);setError('');setMessage('');
    try{
      const source=await call('save_design_source',{expectedRevision:snapshot.revision,...data});
      if(source.projectId!==projectId)throw Error('Nguồn trả về thuộc dự án khác.');
      const latest=await call('find_design_sources',{assetIds:filterSelection?assetIds:[],includeHistorical:history||!!focusVersion});
      if(sequence.current!==request)return;
      if(latest.projectId!==projectId)throw Error('Danh mục nguồn thuộc dự án khác.');
      setList(latest);setOpen(source);setForm(undefined);setMessage('Đã lưu '+source.versionId+'.');
    }catch(e){if(sequence.current===request)setError(problem(e));}
    finally{if(sequence.current===request)setBusy(false);}
  }
  const current=visibleOpen&&list?.items.find(item=>item.versionId===visibleOpen.versionId);
  return <section className="ev-panel" aria-label="Nguồn kỹ thuật theo dự án">
    <div className="ev-actions">
      <button className="button" disabled={busy} onClick={()=>setRefresh(n=>n+1)}>Tải lại nguồn</button>
      {canEdit&&<button className="button" disabled={busy||!!form} onClick={()=>setForm('add')}>Thêm nguồn</button>}
      {!!assetIds.length&&<label className="ev-inline"><input type="checkbox" checked={filterSelection} onChange={e=>setFilterSelection(e.target.checked)}/>Theo lựa chọn</label>}
      <label className="ev-inline"><input type="checkbox" checked={history} onChange={e=>setHistory(e.target.checked)}/>Lịch sử ấn bản</label>
    </div>
    {!!assetIds.length&&<p className="ev-identity">Lựa chọn viewer · {assetIds.join(' / ')}</p>}
    {error&&<p className="dw-warning" role="alert">{error}</p>}
    {message&&<p role="status">{message}</p>}
    {busy&&<p role="status">Đang đọc nguồn…</p>}
    {list&&<ul className="ev-sources">{list.items.map(item=><li key={item.versionId}>
      <button type="button" className="button ev-source" disabled={busy} aria-pressed={visibleOpen?.versionId===item.versionId}
        onClick={()=>void openSource(item.versionId)}><b>{item.title}</b>
        <span>{item.edition} · {item.locator}</span><small>{statusText[item.validity]}</small></button>
    </li>)}</ul>}
    {!!list&&!list.items.length&&!busy&&<p>Chưa có nguồn được phép đọc trong phạm vi này.</p>}
    {visibleOpen&&<article className="ev-source-reader" aria-label="Đoạn nguồn">
      <h3>{visibleOpen.title}</h3>
      <div className="ev-identity"><b>{visibleOpen.edition} · {statusText[visibleOpen.validity]}</b>
        {visibleOpen.documentId.startsWith('studio-fixture-')&&<span>Dữ liệu minh họa</span>}</div>
      <dl className="ev-details">
        <dt>Vị trí</dt><dd>{visibleOpen.locator}</dd><dt>Phát hành</dt><dd>{visibleOpen.publisher} · {visibleOpen.effectiveDate}</dd>
        <dt>Phạm vi</dt><dd>{visibleOpen.scope}</dd><dt>Quyền</dt><dd>{visibleOpen.license}</dd>
        <dt>Đối tượng</dt><dd>{visibleOpen.assetIds.join(' / ')||'Toàn dự án'}</dd>
        <dt>Bản trước</dt><dd>{visibleOpen.replacesVersionId&&list?.items.some(item=>item.versionId===visibleOpen.replacesVersionId)?
          <button className="button" disabled={busy} onClick={()=>void openSource(visibleOpen.replacesVersionId!)}>{visibleOpen.replacesVersionId}</button>:
          visibleOpen.replacesVersionId??'—'}</dd>
      </dl>
      {visibleOpen.excerpt&&<blockquote>{visibleOpen.excerpt}</blockquote>}
      <details><summary>Phiên bản và mã băm</summary><dl className="ev-details">
        <dt>Định danh</dt><dd>{visibleOpen.versionId}</dd><dt>Thiết kế lúc khai báo</dt><dd>{visibleOpen.designRevision} · CAD {visibleOpen.cadRevision}</dd>
        {visibleOpen.sourceSha256&&<><dt>SHA-256 nguồn</dt><dd className="ev-hash">{visibleOpen.sourceSha256}</dd></>}
        {visibleOpen.studyArtifactSha256&&<><dt>SHA-256 bộ kết quả</dt><dd className="ev-hash">{visibleOpen.studyArtifactSha256}</dd></>}
        <dt>SHA-256 bản ghi</dt><dd className="ev-hash">{visibleOpen.artifactSha256}</dd>
      </dl></details>
      <div className="ev-actions"><button className="button" disabled={busy||!visibleOpen.canExport}
        onClick={()=>void openSource(visibleOpen.versionId,true)}>Xuất nguồn JSON</button>
        {!visibleOpen.canExport&&<small>Quyền hiện tại giới hạn ở việc đọc.</small>}
        {canEdit&&current&&current.validity==='active'&&!current.documentId.startsWith('studio-fixture-')&&
          <button className="button" disabled={busy||!!form} onClick={()=>setForm(current)}>Thay phiên bản hoặc thu hồi</button>}
      </div>
    </article>}
    {form&&<><SourceForm key={form==='add'?'add':form.versionId} snapshot={snapshot} selection={assetIds}
      latest={form==='add'?undefined:form} busy={busy} onSave={save}/>
      <button className="button" disabled={busy} onClick={()=>setForm(undefined)}>Hủy nhập nguồn</button></>}
  </section>;
}
