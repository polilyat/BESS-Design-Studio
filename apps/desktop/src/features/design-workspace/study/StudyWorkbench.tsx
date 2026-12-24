import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowLeft, Download, FolderOpen, RefreshCw, Thermometer, Zap } from 'lucide-react';
import type { Project, Snapshot, WorkspaceCall } from '../contracts';
import { problem } from '../transport';
import type { CaseId, StudySelection, WorkspaceStudy } from './studyTypes';
import { ProtectionStudy } from '../protection/ProtectionStudy';
import { ThermalStudy } from './ThermalStudy';
import { ElectricalStudy } from './ElectricalStudy';
import { frameThermal, selectedExtrema } from './thermalStudyMath';
import { StudyChat } from './StudyChat';
import './study.css';

type Mode='thermal'|'electrical';
type View={frame:number;caseId:CaseId;compare:boolean;selection:StudySelection};
const defaultView:View={frame:0,caseId:'A',compare:false,selection:null};
function loadView(projectId:string,mode:Mode,study?:WorkspaceStudy):View{
  if(!study)return defaultView;
  try{
    const stored=JSON.parse(sessionStorage.getItem('bess-study/'+projectId)||'null');
    if(stored?.hash!==study.artifactSha256)return defaultView;
    return validatedView(stored.view,study,mode);
  }catch{return defaultView;}
}
function validatedView(view:View,study:WorkspaceStudy,mode:Mode):View{
  const data=study.data;
  if(!view||!Number.isInteger(view.frame)||view.frame<0||view.frame>=data.frameSeconds.length||
    !['A','B'].includes(view.caseId)||typeof view.compare!=='boolean')throw Error('Lựa chọn không hợp lệ.');
  const s=view.selection;
  if(s&&(!['cell','tmax','delta','route','signal'].includes(s.kind)||!['A','B'].includes(s.caseId)||
    !Array.isArray(s.ids)||s.ids.some(id=>![...data.cellIds,data.electrical.routeId,data.electrical.from,data.electrical.to].includes(id))||
    (s.signal&&!['currentA','sourceV','dropV','lossW'].includes(s.signal))))throw Error('Đối tượng không có trong kết quả.');
  const matchesMode = s && ((s.kind==='route'||s.kind==='signal') === (mode==='electrical'));
  return {frame:view.frame,caseId:view.caseId,compare:view.compare,selection:matchesMode?s:null};
}
export function StudyWorkbench({project,initial,mode,onMode,onBack,onOpenCable,call,onSnapshot,chat,canImport,initialProtection=false}:{
  project:Project;initial:Snapshot;mode:Mode;initialProtection?:boolean;onMode:(value:Mode)=>void;onBack:()=>void;onOpenCable:(id:string)=>void;
  call:WorkspaceCall;onSnapshot:(s:Snapshot)=>void;chat:ReactNode;canImport:boolean;
}){
  const [saved,setSaved]=useState(initial),[view,setView]=useState<View>(()=>loadView(project.id,mode,initial.resultStudy));
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [variant,setVariant]=useState('results-ab');
  const [protection,setProtection]=useState(initialProtection);
  const [chatWidth,setChatWidth]=useState(()=>Math.max(238,Math.min(320,Math.round(window.innerWidth*.23))));
  const fileInput=useRef<HTMLInputElement>(null),sequence=useRef(0);
  const study=saved.resultStudy, data=study?.data;
  const stale=!!study&&(saved.designRevision!==study.boundDesignRev||saved.cadRevision!==study.boundCadRev);
  const reload=useCallback(async()=>{
    const current=++sequence.current;setBusy(true);setError('');
    try{
      const latest=await call('get_design_workspace',{});
      if(latest.projectId!==project.id)throw Error('Bộ kết quả thuộc dự án khác.');
      if(current===sequence.current){setSaved(latest);onSnapshot(latest);}
    }catch(err){if(current===sequence.current)setError(problem(err));}
    finally{if(current===sequence.current)setBusy(false);}
  },[call,onSnapshot,project.id]);
  useEffect(()=>{void reload();return()=>{sequence.current++;};},[reload]);
  useEffect(()=>{if(study)sessionStorage.setItem('bess-study/'+project.id,JSON.stringify({hash:study.artifactSha256,view}));},[project.id,study,view]);
  function select(selection:StudySelection){setView(v=>({...v,caseId:selection?.caseId??v.caseId,selection}));}
  function change(frame:number,caseId:CaseId){
    if(!data)return;
    setView(v=>{
      let pick=v.selection?{...v.selection,caseId}:null;
      if(pick?.kind==='tmax'||pick?.kind==='delta'){
        const metrics=frameThermal(data,caseId,frame);
        const ids=selectedExtrema(metrics,pick.kind);
        pick=ids.length&&metrics.sampleCount===metrics.totalCount?{...pick,ids}:null;
      }
      return {...v,frame,caseId,selection:pick};
    });
  }
  async function importStudy(){
    setBusy(true);setError('');
    try{const next=await call('import_design_fixture',{expectedRevision:saved.revision,fixture:variant});setSaved(next);onSnapshot(next);setView(defaultView);}
    catch(err){setError(problem(err));}finally{setBusy(false);}
  }
  function exportView(){
    if(!study)return;
    const result={format:'bess-study-view/1',projectId:project.id,projectName:project.title,runId:study.runId,
      workspaceRevision:saved.revision,currentDesignRev:saved.designRevision,currentCadRev:saved.cadRevision,
      sourceLabel:study.sourceLabel,source:'synthetic',solverRun:false,stale,mode,view,study,
      units:{coordinates:'mm',time:'s',temperature:'°C',temperatureDifference:'K',current:'A',voltage:'V',loss:'W',loopResistance:'Ω'}};
    const blob=new Blob([JSON.stringify(result,null,2)],{type:'application/json;charset=utf-8'});
    const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='BESS-study-'+project.id+'-r'+saved.revision+'.json';
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);setNotice('Đã xuất JSON kết quả và lựa chọn.');
  }
  async function openView(file?:File){
    if(!file||!study)return;
    try{
      if(file.size>2000000)throw Error('Tệp lựa chọn vượt giới hạn 2 MB.');
      const record=JSON.parse(await file.text());
      if(record.format!=='bess-study-view/1'||record.projectId!==project.id||record.runId!==study.runId||
        record.study?.artifactSha256!==study.artifactSha256||!['thermal','electrical'].includes(record.mode))throw Error('Tệp không khớp dự án hoặc lần chạy hiện tại.');
      const next=validatedView(record.view,study,record.mode);setView(next);onMode(record.mode);setNotice('Đã mở lại lựa chọn trên kết quả của dự án.');
    }catch(err){setNotice(problem(err));}
    if(fileInput.current)fileInput.current.value='';
  }
  const supported=!!study&&study.data.schemaVersion===1&&study.data.source==='synthetic'&&study.data.solverRun===false;
  const activeMode=(m:Mode)=>{setProtection(false);if(m!==mode){onMode(m);select(null);}};
  return <main className="rs-workbench" aria-label="Kết quả dự án" onKeyDown={e=>{if(e.key==='Escape')select(null);}}>
    <header className="rs-command"><button className="button" onClick={onBack}><ArrowLeft size={15}/>Workspace</button><h1>Kết quả</h1>
      <nav aria-label="Bộ môn"><button aria-pressed={mode==='electrical'&&!protection} onClick={()=>activeMode('electrical')}><Zap size={16}/>Điện</button>
        <button aria-pressed={mode==='electrical'&&protection} onClick={()=>{activeMode('electrical');setProtection(true);}}>Phối hợp bảo vệ</button>
        <button aria-pressed={mode==='thermal'} onClick={()=>activeMode('thermal')}><Thermometer size={16}/>Nhiệt</button></nav>
      <div className="rs-actions"><button className="button" title="Đọc lại bộ kết quả" aria-label="Đọc lại bộ kết quả" disabled={busy} onClick={()=>void reload()}><RefreshCw size={15}/></button>
        {study&&!protection&&<><button className="button" onClick={()=>fileInput.current?.click()}><FolderOpen size={15}/>Mở JSON</button><input ref={fileInput} hidden type="file" accept=".json" onChange={e=>void openView(e.target.files?.[0])}/>
          <button className="button" disabled={!!error||busy} onClick={exportView}><Download size={15}/>Xuất JSON</button></>}</div></header>
    {protection&&mode==='electrical'?<ProtectionStudy key={project.id} projectId={project.id} revision={saved.revision}
      editable={project.role!=='viewer'} call={call}/>:error?<div className="rs-empty" role="alert"><h2>Chưa đọc được kết quả</h2><p>{error}</p><button className="button" onClick={()=>void reload()}>Thử lại</button></div>:
      !supported||!study||!data?<div className="rs-empty"><h2>{study?'Phiên bản kết quả chưa được hỗ trợ':'Dự án chưa có kết quả A/B'}</h2>
        {canImport&&!study&&<><p>Nạp bộ minh họa để xem mặt cắt nhiệt và tín hiệu điện của cùng thiết kế.</p><label>Bộ dữ liệu
          <select value={variant} onChange={e=>setVariant(e.target.value)}><option value="results-ab">R1 · hai phương án làm mát</option><option value="results-ab-incomplete">R1 · thiếu một cell ở ca B</option></select></label>
          <button className="button primary" disabled={busy} onClick={()=>void importStudy()}>Nạp kết quả minh họa</button></>}
        {!canImport&&!study&&<p>Tạo dự án trống để nạp bộ minh họa. Hồ sơ này chưa có bộ kết quả đã đăng ký.</p>}</div>:
      <><div className="rs-meta"><strong>{project.title}</strong><span>Hồ sơ {saved.revision} · thiết kế {saved.designRevision} · CAD {saved.cadRevision}</span><span title={data.projectId}>Nguồn R{data.designRev} / CAD {data.cadRev}</span>
        <span className="rs-provenance">{study.sourceLabel}</span></div>
      {stale&&<div className="rs-warning" role="status">Kết quả cũ · thuộc thiết kế {study.boundDesignRev}, CAD {study.boundCadRev}. Cần kết quả cho phiên bản hiện tại.</div>}
      <div className="rs-columns" style={{gridTemplateColumns:'minmax(0,1fr) 6px '+chatWidth+'px'}}><section className="rs-view" aria-label="Viewer kết quả">
        <header className="rs-view-head"><div><h2>{mode==='thermal'?'Mặt cắt nhiệt':'Tín hiệu điện'}</h2>
          <small>{mode==='thermal'?data.rackId+' · Z = '+data.slice.positionMm+' mm':data.electrical.from+' → '+data.electrical.to}</small></div>
          {mode==='thermal'&&<div className="rs-case" role="group" aria-label="Phương án">{(['A','B'] as const).map(c=><button key={c} aria-pressed={view.caseId===c} onClick={()=>change(view.frame,c)}>Ca {c}</button>)}
            <label><input type="checkbox" checked={view.compare} onChange={e=>setView(v=>({...v,compare:e.target.checked}))}/>So A/B</label></div>}</header>
        <div className="rs-canvas">{mode==='thermal'?<ThermalStudy data={data} frameIndex={view.frame} caseId={view.caseId} compare={view.compare} selection={view.selection} onSelect={select} stale={stale}/>:
        <ElectricalStudy data={data} frameIndex={view.frame} onFrame={f=>change(f,view.caseId)} selection={view.selection} onSelect={select} caseId={view.caseId} stale={stale}
          onOpenCable={id=>{if(saved.design.routes.some(r=>r.id===id))onOpenCable(id);else setNotice('Tuyến không còn trong phiên bản CAD hiện tại.');}}/>}</div>
        <div className="rs-timeline"><label htmlFor="rs-frame">Thời điểm <strong>{data.frameSeconds[view.frame]} s</strong></label><div><input id="rs-frame" type="range" min={0} max={data.frameSeconds.length-1} value={view.frame} aria-valuetext={data.frameSeconds[view.frame]+' giây'} onChange={e=>change(Number(e.target.value),view.caseId)}/>
          <div className="rs-ticks">{data.frameSeconds.map((time,i)=><button key={time} aria-pressed={i===view.frame} onClick={()=>change(i,view.caseId)}>{time} s</button>)}</div></div></div>
        {notice&&<small className="rs-notice" role="status">{notice}</small>}
      </section><div className="rs-divider" role="separator" tabIndex={0} aria-label="Chỉnh chiều rộng viewer" aria-orientation="vertical"
        aria-valuemin={220} aria-valuemax={430} aria-valuenow={chatWidth}
        onPointerDown={e=>e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))setChatWidth(Math.min(430,Math.max(220,e.currentTarget.parentElement!.getBoundingClientRect().right-e.clientX)));}}
        onKeyDown={e=>{if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();setChatWidth(w=>Math.max(220,Math.min(430,w+(e.key==='ArrowRight'?-12:12))));}}}/>
      <StudyChat key={study.runId} snapshot={saved} call={call} onOpenCable={onOpenCable} onOpenCad={onBack} study={study} frameIndex={view.frame} caseId={view.caseId} selection={view.selection} mode={mode} stale={stale} chat={chat}/></div></>}
  </main>;
}
