import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Box, Cable, CheckCheck, CircuitBoard, ClipboardCheck, Eye, FolderInput, Layers3, Redo2, RotateCcw, Save, SlidersHorizontal, Undo2, X } from 'lucide-react';
import { EngineeringViewer, type ViewerSelection } from './EngineeringViewer';
import { CadAssemblyEditor, cadOriginLabel, emptyCadModel } from './CadAssemblyEditor';
import { CadInspection } from './CadInspection';
import { protectedCadBranches } from './CadLayers';
import { CableElevation } from './CableElevation';
import { CableBends } from './CableBends';
import { Conditions } from './Conditions';
import { StudyWorkbench } from './study/StudyWorkbench';
import { DesignAssistant } from './DesignAssistant';
import { EquipmentEditor, PointsEditor, RouteEditor } from './ModelEditor';
import { SurveyImport } from './SurveyImport';
import { Results, Review, display, verdict, type ResultDomain } from './Results';
import { DeliveryPanel } from './DeliveryPanel';
import { WorkspaceCatalog, type CatalogDestination } from './WorkspaceCatalog';
import { ProjectEvidenceWorkbench } from './evidence/ProjectEvidenceWorkbench';
import { SolverJobsPanel } from '../simulation';
import { downloadVerifiedExport } from './verifiedExport';
import { problem, workspaceCall } from './transport';
import type { CadGeometry, CadModel, CadVector, Design, ExportFormat, PointMm, Project, Snapshot, SurveyInput, WaypointProposal } from './contracts';
import './workspace.css';

const tabs=[['survey','Khảo sát',FolderInput],['cad','Bố trí CAD',Box],['equipment','Thiết bị',Layers3],['cables','Bảng cáp',Cable],['conditions','Điều kiện',SlidersHorizontal],['checks','Kiểm tra',CircuitBoard],['jobs','Job mô phỏng',Layers3],['review','Phê duyệt',ClipboardCheck]] as const;
type Tab=typeof tabs[number][0];
type Draft = { design: Design; cadGeometry?: CadGeometry };
type DraftHistory = { past: Draft[]; future: Draft[] };
const emptyHistory: DraftHistory = { past: [], future: [] };
const electricalColumns=[['lengthM','Chiều dài (m)'],['resistanceMilliohm','R (mΩ)'],['voltageDropV','ΔU (V)'],['lossW','Tổn hao (W)']] as const;
export function ProjectWorkspace({project,chat,onDirty,onProjects,actorId,personal=false,initialTab='equipment'}:{onProjects:()=>void;actorId?:string;personal?:boolean;project:Project;chat:ReactNode;onDirty?:(dirty:boolean)=>void;initialTab?:'review'|'survey'|'equipment'}){
  const call=useMemo(()=>workspaceCall(project.id,personal),[project.id,personal]);
  const [snapshot,setSnapshot]=useState<Snapshot>();
  const [history,setHistory]=useState<DraftHistory>(emptyHistory);
  const [preview,setPreview]=useState<Snapshot>();
  const [proposal,setProposal]=useState<WaypointProposal>();
  const [sidePanel,setSidePanel]=useState<'assistant'|'chat'>('assistant');
  const [recoveryVisit,setRecoveryVisit]=useState(0);
  const [tab,setTab]=useState<Tab>(initialTab);
  const [checksDomain,setChecksDomain]=useState<ResultDomain>('all');
  const [mode,setMode]=useState<'sld'|'plan'|'thermal'>('sld');
  const [selection,setSelection]=useState<ViewerSelection|null>(null);
  const [busy,setBusy]=useState(false),pending=useRef(false);
  const [error,setError]=useState(''),[notice,setNotice]=useState('');
  const [fixture,setFixture]=useState('');
  const [report,setReport]=useState('');
  const [studyMode,setStudyMode]=useState<'thermal'|'electrical'|'protection'|null>(null);
  const [evidenceMode,setEvidenceMode]=useState<'twin'|'sources'|null>(null);
  const [reload,setReload]=useState(0);
  const alive=useRef(false);
  const cableTable=useRef<HTMLTableElement>(null);
  const inspectionPanel=useRef<HTMLDetailsElement>(null);
  const [openInspection,setOpenInspection]=useState(0);
  useEffect(()=>{
    if(!openInspection||!inspectionPanel.current)return;
    inspectionPanel.current.open=true;
    inspectionPanel.current.querySelector('summary')?.focus({preventScroll:true});
    inspectionPanel.current.scrollIntoView({block:'nearest'});
  },[openInspection]);
  const latestDraft=history.past.at(-1);
  const dirty=!!latestDraft;
  const design=latestDraft?.design??snapshot?.design;
  const cadGeometry=latestDraft ? (preview?.cadGeometry??latestDraft.cadGeometry) : snapshot?.cadGeometry;
  const cadLocks=useMemo(()=>protectedCadBranches(design?.cadModel??undefined,snapshot?.design.cadModel??undefined),[design?.cadModel,snapshot?.design.cadModel]);
  const editAllowed=project.role!=='viewer';
  const surveyWriteAllowed=project.role ? ['owner','reviewer','editor'].includes(project.role) : personal;
  const analysis=preview?.analysis??(!dirty?snapshot?.analysis:undefined);
  const route=design?.routes.find(r=>r.id===(selection?.routeId??(selection?.kind==='route'?selection.id:undefined)))??design?.routes[0];
  const selectedRouteId=selection?.routeId??(selection?.kind==='route'?selection.id:undefined);
  const selectedPoint=selection?.waypointIndex??(route?.points.length===3?1:undefined);
  const activeProposal=!dirty&&snapshot?.revision===proposal?.baseRevision&&proposal?.routeId===selectedRouteId&&proposal?.waypointIndex===selectedPoint?proposal:undefined;
  useEffect(()=>{setProposal(undefined);},[selectedRouteId,selectedPoint,snapshot?.revision,dirty,sidePanel]);
  useEffect(()=>{setReport('');},[snapshot?.revision]);
  useEffect(()=>{
    let active=true;alive.current=true;setBusy(true);setError('');
    call('get_design_workspace',{}).then(result=>{
      if(active){setSnapshot(result);setHistory(emptyHistory);setPreview(undefined);}
    },err=>{if(active)setError(problem(err));}).finally(()=>{if(active)setBusy(false);});
    return ()=>{active=false;alive.current=false;};
  },[call,reload]);
  useEffect(()=>{onDirty?.(dirty);if(!dirty)return;
    const guard=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue='';};
    window.addEventListener('beforeunload',guard);return ()=>window.removeEventListener('beforeunload',guard);
  },[dirty,onDirty]);
  useEffect(()=>{
    if(tab==='cables'&&selection?.routeId){
      const row=cableTable.current?.querySelector('tr[data-selected="true"]');
      row?.scrollIntoView({block:'nearest',inline:'nearest'});
    }
  },[selection,tab]);
  const edit=useCallback((next:Design)=>{
    if(!editAllowed || pending.current)return;
    const geometry=next.cadModel===design?.cadModel&&next.equipment===design?.equipment ? cadGeometry : undefined;
    setHistory(h=>({past:[...h.past,{design:next,cadGeometry:geometry}],future:[]}));
    setPreview(undefined);setNotice('');setError('');
  },[cadGeometry,design,editAllowed]);
  function undo(){
    if(busy||pending.current)return;
    setHistory(h=>{
      const last=h.past.at(-1);
      return last ? {past:h.past.slice(0,-1),future:[last,...h.future]} : h;
    });
    setPreview(undefined);setError('');setNotice('Đã hoàn tác thao tác cuối.');
  }
  function redo(){
    if(busy||pending.current)return;
    setHistory(h=>{
      const [next,...future]=h.future;
      return next ? {past:[...h.past,next],future} : h;
    });
    setPreview(undefined);setError('');setNotice('Đã làm lại thao tác vừa hoàn tác.');
  }
  function cancel(){
    if(busy||pending.current)return;
    setHistory(emptyHistory);setPreview(undefined);setNotice('Đã hủy bản nháp.');setError('');
  }
  async function run(action:()=>Promise<void>){
    if(pending.current)return;
    pending.current=true;setBusy(true);setError('');setNotice('');
    try{await action();}catch(err){if(alive.current)setError(problem(err));}
    finally{pending.current=false;if(alive.current)setBusy(false);}
  }
  function accept(result:Snapshot,text:string){
    if(!alive.current)return;
    setSnapshot(result);setHistory(emptyHistory);setPreview(undefined);setNotice(text);
  }
  function selectCad(id?:string){
    setSelection(id?{kind:'cad',id}:null);setMode('plan');setTab('cad');
  }
  async function stageCad(cadModel:CadModel,id?:string){
    if(!editAllowed||!design||!snapshot||busy||pending.current)return false;
    let staged=false;
    await run(async()=>{
      const next=await call('preview_design_workspace',{expectedRevision:snapshot.revision,design:{...design,cadModel}});
      if(!alive.current)return;
      setHistory(h=>({past:[...h.past,{design:next.design,cadGeometry:next.cadGeometry}],future:[]}));
      setPreview(next);selectCad(id);setNotice('Đang xem trước CAD. Lưu phiên bản để áp dụng.');
      staged=true;
    });
    return staged;
  }
  function moveCad(id:string,positionMm:CadVector,expectedDesign:Design){
    if(design!==expectedDesign||!editAllowed||busy||pending.current||!design.cadModel)return;
    const model=design.cadModel;
    const instance=model.instances.find(item=>item.id===id);
    if(!instance||instance.anchorPortId||instance.positionMm.every((value,index)=>value===positionMm[index]))return;
    void stageCad({...model,instances:model.instances.map(item=>item.id===id?{...item,positionMm}:item)},id);
  }
  async function commitSurvey(input:SurveyInput){
    if(!surveyWriteAllowed||dirty||busy||pending.current||!snapshot||snapshot.revision!==input.expectedRevision)return false;
    let applied=false;
    await run(async()=>{
      const result=await call('commit_design_survey',input);
      const unchanged=result.revision===snapshot.revision;
      accept(result,unchanged?'Tệp đã được áp dụng. Phiên bản hồ sơ giữ nguyên.':'Đã lưu khảo sát · hồ sơ '+result.revision+'.');
      if(alive.current&&result.cadRevision!==snapshot.cadRevision)setMode('plan');
      applied=true;
    });
    return applied;
  }
  const choose=(s:ViewerSelection)=>{
    if(s.kind==='cad'){selectCad(s.id);return;}
    setSelection(s.kind==='route'?{...s,routeId:s.id}:s);
    if(s.kind==='route'||s.routeId)setTab('cables');
  };
  function focus(s:ViewerSelection){
    if(s.kind==='cad'){selectCad(s.id);return;}
    setSelection(s);if(s.kind==='cell')setMode('thermal');else{setMode('sld');setTab('cables');}
  }
  function move(id:string,index:number,point:PointMm){
    if(!design)return;edit({...design,routes:design.routes.map(r=>r.id===id?{...r,points:r.points.map((p,i)=>i===index?{...p,...point}:p)}:r)});
    setSelection({kind:'route',id,routeId:id,waypointIndex:index});setTab('cables');
  }
  function recheck(){
    if(!snapshot)return;
    void run(async()=>{const next=await call('check_design_workspace',{expectedRevision:snapshot.revision});accept(next,'Đã kiểm tra phiên bản hiện tại.');setTab('checks');});
  }
  function readReport(){
    if(!snapshot||dirty)return;
    void run(async()=>{
      const file=await call('export_design_workspace',{expectedRevision:snapshot.revision,format:'html'});
      if(alive.current)setReport(file.content);
    });
  }
  const [receipt,setReceipt]=useState<import('./contracts').ExportReceipt>();
  async function download(format:ExportFormat,sourceRevision?:number){
    if(!snapshot)return;await run(async()=>{
      const file=await call('export_design_workspace',{expectedRevision:snapshot.revision,sourceRevision,format});
      if(!alive.current)return;
      const proof=await downloadVerifiedExport(file,format,snapshot.projectId,sourceRevision??snapshot.revision);
      if(!alive.current)return;
      setReceipt(proof);
      setNotice('Đã xuất '+file.filename);
    });
  }
  if(!snapshot||!design)return <section className="dw-loading"><h2>{busy?'Đang mở workspace…':'Chưa mở được workspace'}</h2>{error&&<p role="alert">{error}</p>}<button className="button" disabled={busy} onClick={()=>setReload(n=>n+1)}>Tải lại</button></section>;
  const fixtureAllowed=!dirty&&![design.routes,design.cells,design.frames,design.equipment,design.profiles,design.evidence,design.cadModel?.definitions].some(list=>list?.length);
  const selectedCad=selection?.kind==='cad'?cadGeometry?.instances.find(item=>item.id===selection.id):undefined;
  const displayedSelection=selection?.kind==='cad'&&!design.cadModel?.instances.some(item=>item.id===selection.id)?null:selection;
  const hasSavedPorts=snapshot.design.equipment.some(item=>item.ports.length>0);
  const hasSavedSolids=snapshot.cadGeometry?.instances.some(item=>item.kind==='part');
  const hasSavedDrawing=hasSavedPorts||snapshot.design.routes.length>0||!!snapshot.cadGeometry?.instances.length;
  const hasSavedBom=!!snapshot.cadGeometry?.bom.length;
  function openResults(domain:Exclude<ResultDomain,'all'>){
    if(snapshot?.resultStudy){setStudyMode(domain);return;}
    setReport('');setChecksDomain(domain);setTab('checks');setMode(domain==='thermal'?'thermal':'sld');
  }
  function jump(target:CatalogDestination){
    setReport('');
    if(target==='electrical'||target==='thermal'){openResults(target);return;}
    if(target==='twin'||target==='sources'){setEvidenceMode(target);return;}
    if(target==='projects'){onProjects();return;}
    if(target==='recovery'){setTab('review');setRecoveryVisit(value=>value+1);return;}
    if(target==='chat'){setSidePanel('chat');return;}
    if(target==='checks')setChecksDomain('all');
    if(target==='sld'){setMode('sld');setTab('cables');return;}
    if(target==='cad')setMode('plan');
    setTab(target);
  }
  if(evidenceMode)return <ProjectEvidenceWorkbench key={project.id} project={project} snapshot={snapshot} call={call}
    mode={evidenceMode} selection={displayedSelection} onBack={()=>setEvidenceMode(null)} chat={chat}/>;
  if(studyMode) return <StudyWorkbench project={project} initial={snapshot} mode={studyMode==='protection'?'electrical':studyMode} initialProtection={studyMode==='protection'}
    onMode={setStudyMode} onBack={()=>setStudyMode(null)} onOpenCable={id=>{
      setStudyMode(null);setReport('');choose({kind:'route',id,routeId:id});setMode('sld');setTab('cables');
    }} call={call} onSnapshot={setSnapshot} chat={chat} canImport={fixtureAllowed&&editAllowed}/>;
  return <main className="dw-workspace"  aria-label="Workspace thiết kế">
    <header className="dw-command"><div><div className="dw-caption">Không gian kỹ thuật</div><h1>{design.name||project.title}</h1></div><div className="dw-version" data-testid="design-identity"><b>Thiết kế D{snapshot.designRevision}</b><span>CAD {snapshot.cadRevision}</span><small>{project.id}</small></div>
    <div className="dw-actions">
      <div className="study-entry" role="group" aria-label="Danh mục kết quả"><span>Kết quả</span>
        <button className="button" disabled={dirty||busy} onClick={()=>openResults('electrical')}>Điện</button>
        <button className="button" disabled={dirty||busy} onClick={()=>setStudyMode('protection')}>Phối hợp bảo vệ</button>
        <button className="button" disabled={dirty||busy} onClick={()=>openResults('thermal')}>Nhiệt</button>
        {fixtureAllowed&&editAllowed&&<button className="button" disabled={busy} onClick={()=>setStudyMode('thermal')}>Minh họa A/B</button>}
        <button className="button" disabled={dirty||busy} onClick={()=>setEvidenceMode('twin')}>Digital twin</button>
        <button className="button" disabled={dirty||busy} onClick={()=>setEvidenceMode('sources')}>Kho tri thức</button></div>
      <button className="button" disabled={busy||!dirty} onClick={undo}><Undo2 size={14}/>Hoàn tác</button>
      <button className="button" disabled={busy||!history.future.length} onClick={redo}><Redo2 size={14}/>Làm lại</button>
      <button className="button" disabled={busy||(!dirty&&!history.future.length)} onClick={cancel}><X size={14}/>Hủy nháp</button>
      <button className="button" disabled={busy||!dirty} onClick={()=>void run(async()=>{const p=await call('preview_design_workspace',{expectedRevision:snapshot.revision,design});setPreview(p);setNotice('Đã tính chênh lệch bản nháp.');})}><Eye size={14}/>Xem chênh lệch</button>
      <button className="button primary" disabled={busy||!dirty||!editAllowed} onClick={()=>void run(async()=>accept(await call('save_design_workspace',{expectedRevision:snapshot.revision,design}),'Đã lưu phiên bản thiết kế.'))}><Save size={14}/>Lưu phiên bản</button>
      <button className="button" disabled={busy||dirty||!editAllowed} onClick={recheck}><CheckCheck size={15}/>Chạy kiểm tra</button>
    </div></header>
    <div className="dw-statusline"><span className={'dw-state '+(dirty?'pending':'')}>{dirty?'Bản nháp chưa lưu':verdict(snapshot.state)}</span><span>{snapshot.checked&&!dirty?'Kết quả còn hiệu lực':snapshot.check?'Kết quả cũ':'Chưa kiểm'}</span><span>Hồ sơ {snapshot.revision}</span>
      <button className="dw-reload" title="Mở lại phiên bản đã lưu" disabled={busy||dirty} onClick={()=>setReload(n=>n+1)}><RotateCcw size={13}/>Mở lại</button>
      {busy&&<span role="status">Đang xử lý…</span>}{notice&&<span role="status">{notice}</span>}
    </div>
    {error&&<p className="dw-warning" role="alert">{error}</p>}
    <WorkspaceCatalog personal={personal} locked={dirty||busy} onJump={jump}/>
    <div className="dw-content"><div className="dw-main-column">
      {report&&<section className="dw-report"><header><strong>Hồ sơ đề xuất · phiên bản {snapshot.revision}</strong><button className="button" onClick={()=>setReport('')}>Quay lại thẩm tra</button></header>
        <iframe sandbox="" title="Báo cáo đề xuất kỹ thuật" srcDoc={report}/></section>}
      <div className="dw-work-area" hidden={!!report}>
      <section className="dw-figure"><header className={mode==='plan'?'dw-cad-heading':undefined}><nav aria-label="Chế độ bản vẽ">{([['sld','Sơ đồ SLD'],['plan','Mặt bằng CAD'],['thermal','Trường nhiệt']] as const).map(([id,title])=><button key={id} aria-pressed={mode===id} onClick={()=>setMode(id)}>{title}</button>)}</nav>
      {mode==='plan'&&<div className="dw-actions dw-cad-exports" role="group" aria-label="Xuất bản vẽ và vật tư">
        {cadGeometry?.instances.some(item=>item.kind==='part')&&<button className="button" onClick={()=>{
          setTab('cad');setOpenInspection(value=>value+1);
        }}>Mặt cắt / 3D</button>}
        <button className="button dw-cad-export" disabled={busy||dirty||!hasSavedDrawing} title={dirty?'Lưu phiên bản trước khi xuất':'Xuất mặt bằng theo tọa độ mm của bản đã lưu'} onClick={()=>void download('dxf')}>Xuất DXF</button>
        <button className="button dw-cad-export" disabled={busy||dirty||!hasSavedBom} title={dirty?'Lưu phiên bản trước khi xuất':'Xuất số lượng theo bản đã lưu'} onClick={()=>void download('bom-csv')}>Xuất BOM (CSV)</button>
        <button className="button dw-cad-export" disabled={busy||dirty||!hasSavedSolids} title="Xuất cụm cơ khí với tọa độ lắp và đơn vị mm" onClick={()=>void download('step')}>Xuất STEP</button>
        <button className="button dw-cad-export" disabled={busy||dirty||!hasSavedSolids} title="Xuất các khối hộp tham số ở tọa độ lắp, đơn vị mm" onClick={()=>void download('scad')}>Xuất OpenSCAD</button>
      </div>}
      <span className="mono">{design.caseId}</span></header>
      <EngineeringViewer design={design} analysis={analysis??null} selection={displayedSelection} mode={mode} onSelect={choose} onMoveRoutePoint={move}
        cadGeometry={cadGeometry} cadDraft={dirty&&cadGeometry!==snapshot.cadGeometry} savedCadGeometry={dirty?snapshot.cadGeometry:undefined}
        canMoveCad={editAllowed&&!busy} cadLocks={cadLocks} onMoveCad={moveCad}
        proposedRoute={activeProposal?.preview.design.routes.find(r=>r.id===activeProposal.routeId)}/>
      </section>
      <div className="dw-detail"><nav className="dw-tabs" aria-label="Bảng kỹ thuật">{tabs.map(([id,title,Icon])=><button key={id} aria-pressed={tab===id} onClick={()=>{
        if(id==='cables'&&route&&!selection?.routeId)choose({kind:'route',id:route.id,routeId:route.id});
        else{setTab(id);if(id==='cad')setMode('plan');if(id==='checks')setChecksDomain('all');}
      }}><Icon size={15}/>{title}</button>)}</nav>
        {preview&&tab!=='cad'&&<section className="dw-delta" aria-label="Chênh lệch bản nháp"><h3>Chênh lệch bản nháp</h3>{preview.analysis.electrical.map(e=>{
          const old=snapshot.analysis.electrical.find(r=>r.routeId===e.routeId);
          return <p key={e.routeId}><b>{e.routeId}</b> {electricalColumns.map(([key,label])=><span key={key}>{label} {display(old?.[key])} → {display(e[key])}</span>)}</p>;
        })}{!preview.analysis.electrical.length&&<p>{snapshot.design.equipment.length} → {preview.design.equipment.length} thiết bị · {snapshot.design.cells.length} → {preview.design.cells.length} cell</p>}</section>}
        <div hidden={tab!=='survey'}><SurveyImport snapshot={snapshot} call={call} active={tab==='survey'} canEdit={surveyWriteAllowed}
          busy={busy} dirty={dirty} onCommit={commitSurvey} onConditions={()=>setTab('conditions')}/></div>
        {tab==='cad'&&cadGeometry&&<CadInspection key={snapshot.projectId+'-'+snapshot.revision+'-'+history.past.length}
          detailsRef={inspectionPanel} geometry={cadGeometry} selectionId={selectedCad?.id} onSelect={selectCad}
          measure={dirty?undefined:(firstId,secondId)=>call('measure_design_cad_clearance',{expectedRevision:snapshot.revision,firstId,secondId})}/>}
        {tab==='cad'&&<CadAssemblyEditor model={design.cadModel??emptyCadModel} savedModel={snapshot.design.cadModel??undefined} equipment={design.equipment}
          geometry={cadGeometry} savedGeometry={snapshot.cadGeometry} locked={busy} canEdit={editAllowed}
          selectedId={displayedSelection?.kind==='cad'?displayedSelection.id:undefined} select={selectCad} stage={stageCad}/>}
        {tab==='equipment'&&<fieldset disabled={!editAllowed||busy}><EquipmentEditor design={design} edit={edit} select={choose}/>
          <details className="dw-fixtures"><summary><FolderInput size={15}/>Nạp bộ dữ liệu hồi quy</summary><form onSubmit={e=>{e.preventDefault();if(!fixture)return;
            if(!fixtureAllowed)return;
            void run(async()=>{accept(await call('import_design_fixture',{expectedRevision:snapshot.revision,fixture}),'Đã nạp bộ dữ liệu mẫu.');setSelection(null);setTab('cables');});
          }}><label>Bộ dữ liệu mẫu<select required value={fixture} onChange={e=>setFixture(e.target.value)}><option value="">Chọn bộ dữ liệu</option><option value="an-phu-ready">An Phú · đủ bằng chứng mẫu</option><option value="an-phu-hold">An Phú · thiếu ca nóng</option></select></label><button className="button" disabled={!fixture||!fixtureAllowed} title={fixtureAllowed?undefined:'Bộ mẫu chỉ nạp vào dự án trống.'}>Nạp bộ dữ liệu</button></form></details>
        </fieldset>}
        {tab==='cables'&&<><div className="dw-tablewrap"><table ref={cableTable} aria-label="Bảng cáp"><thead><tr><th>Mã tuyến</th><th>Đi → đến</th>{electricalColumns.map(([key,label])=><th key={key}>{label}</th>)}</tr></thead><tbody>
          {design.routes.map(r=>{const values=analysis?.electrical.find(e=>e.routeId===r.id);return <tr key={r.id} data-selected={selection?.routeId===r.id} onClick={()=>choose({kind:'route',id:r.id,routeId:r.id})}><td><button onClick={()=>choose({kind:'route',id:r.id,routeId:r.id})}>{r.id}</button></td><td>{(['from','to'] as const).map((end,i)=>{
              const actual=end==='from'?r.fromPortId:r.toPortId,expected=end==='from'?r.expectedFromPortId:r.expectedToPortId;
              const focused=selection?.kind==='port'&&selection.id===expected&&route?.id===r.id;
              return <span key={end}>{i===1&&' → '}<button className="dw-endpoint" aria-pressed={focused} onClick={e=>{e.stopPropagation();focus({kind:'port',id:expected,routeId:r.id,end});}}>
                {actual||'∅'}{actual!==expected&&' ('+expected+')'}</button></span>;
            })}</td>{electricalColumns.map(([key])=><td key={key}>{display(values?.[key])}</td>)}</tr>;})}
          {!design.routes.length&&<tr><td colSpan={6}>Chưa có tuyến cáp.</td></tr>}</tbody></table></div>
           {analysis?.referenceCircuits?.length ? <details className="dw-editor"><summary>Mạch đối chiếu ({analysis.referenceCircuits.length})</summary>{analysis.referenceCircuits.map(c=><p key={c.id}><b>{c.id}</b> · {c.routeId} · {c.resistanceMilliohm} mΩ · {c.voltageDropV} V · {c.lossW} W · {c.source}</p>)}</details>:null}
          <fieldset disabled={!editAllowed||busy}><RouteEditor design={design} edit={edit} route={route} onChoose={id=>choose({kind:'route',id,routeId:id})}/>
          {route&&<PointsEditor design={design} edit={edit} route={route} selectedIndex={selection?.waypointIndex}
            locate={i=>{setMode('plan');choose({kind:'route',id:route.id,routeId:route.id,waypointIndex:i});}}/>}</fieldset>
          {route&&<CableBends key={route.id} route={route} result={analysis?.bends?.find(b=>b.routeId===route.id)} locked={busy||!editAllowed}
            edit={next=>edit({...design,routes:design.routes.map(r=>r.id===next.id?next:r)})}
            locate={i=>{setMode('plan');choose({kind:'route',id:route.id,routeId:route.id,waypointIndex:i});}}/>}
          {route&&<CableElevation route={route} ports={design.equipment.flatMap(e=>e.ports)} result={analysis?.electrical.find(e=>e.routeId===route.id)}
            select={s=>{setMode('plan');choose(s);}}/>}</>}
        {tab==='conditions'&&<fieldset disabled={!editAllowed||busy}><Conditions key={reload} design={design} edit={edit}
          replaceThermalDataset={input=>void run(async()=>{
            const result=await call('save_design_workspace',{expectedRevision:snapshot.revision,design:input,replaceThermalDataset:true});
            accept(result,'Đã lưu bộ dữ liệu thay thế. Chạy kiểm tra trên phiên bản mới.');
          })}
          importDesign={input=>void run(async()=>{
          const validated=await call('preview_design_workspace',{expectedRevision:snapshot.revision,design:input});
          setHistory(h=>({past:[...h.past,{design:validated.design,cadGeometry:validated.cadGeometry}],future:[]}));
          setPreview(validated);setNotice('Đã nạp và kiểm tra cấu trúc mô hình.');
        })}/></fieldset>}
        {tab==='checks'&&(analysis?<>{checksDomain!=='electrical'&&<div className="dw-checkcounts">{design.thermalDataKind==='synthetic'?'Dữ liệu mẫu':'Dữ liệu cung cấp'} · {analysis.sampleCount} giá trị nhiệt · {analysis.checkedSampleCount??0} đã kiểm bằng quy tắc · {analysis.independentlyVerifiedSampleCount??0} đã xác minh độc lập · {analysis.checkedCount} kết quả đã kiểm</div>}<Results analysis={analysis} design={design} focus={focus} domain={checksDomain}/>
          {snapshot.check&&<details className="dw-editor"><summary>Các kết quả tính lại ({snapshot.check.recheckedResultIds.length}) · hồ sơ {snapshot.check.revision}</summary><p>{snapshot.check.at}</p><ul>{snapshot.check.recheckedResultIds.map(id=><li key={id}>{id}</li>)}</ul></details>}</>:<p className="dw-hint">Xem chênh lệch để tính lại bản nháp.</p>)}
        {tab==='jobs'&&<SolverJobsPanel key={project.id} call={call} designRevision={snapshot.designRevision}
          cadRevision={snapshot.cadRevision} editable={editAllowed&&!dirty&&!busy} projectId={project.id}/>}
        {tab==='review'&&<>{personal&&<p className="dw-hint">Máy trạm cục bộ mô phỏng hai vai trò ký duyệt.</p>}
          <Review key={snapshot.decisions.length} snapshot={snapshot} actorId={actorId} role={project.role??'viewer'} locked={busy||dirty} decide={(action,note)=>void run(async()=>accept(await call('decide_design_workspace',{expectedRevision:snapshot.revision,action,note}),'Đã ghi quyết định.'))} download={download} readReport={readReport}/>
          {snapshot.state==='step7'&&editAllowed&&<button className="button dw-resume" onClick={()=>setTab('conditions')}>Bổ sung điều kiện và bằng chứng ở bước 7</button>}
          <DeliveryPanel recoveryVisit={recoveryVisit} key={snapshot.projectId+'-'+snapshot.revision} snapshot={snapshot} download={download}
            locked={busy||dirty} receipt={receipt} role={project.role??'viewer'} personal={personal}/></>}
      </div></div></div>
      <aside className="dw-chat" aria-label="Trao đổi cạnh bản vẽ">
        <nav aria-label="Chat cạnh viewer" className="dw-side-tabs"><button aria-pressed={sidePanel==='assistant'} onClick={()=>setSidePanel('assistant')}>Trợ lý</button><button aria-pressed={sidePanel==='chat'} onClick={()=>setSidePanel('chat')}>Chat dự án</button></nav>
        {displayedSelection&&<div className="dw-chat-context">Đang chọn <strong>{displayedSelection.id}</strong>{displayedSelection.waypointIndex!==undefined&&' · P'+displayedSelection.waypointIndex}{displayedSelection.time&&<span> · {displayedSelection.time}</span>}
          {selectedCad&&<div>{selectedCad.label} · {cadOriginLabel(selectedCad.worldOriginMm)} · {dirty?'Bản nháp':'CAD '+snapshot.cadRevision}</div>}</div>}
        <div hidden={sidePanel!=='assistant'} className="dw-side-body"><DesignAssistant snapshot={snapshot} selection={displayedSelection} cadObject={selectedCad} proposal={activeProposal} disabled={busy} dirty={dirty} canEdit={editAllowed} call={call}
          onPreview={p=>{setProposal(p);if(p){setMode('plan');setReport('');}}} onSave={accept} onCheck={recheck} onRun={run}
          onFocus={(s,plan)=>{setReport('');if(plan){choose(s);setMode('plan');}else focus(s);}}/></div>
        <div hidden={sidePanel!=='chat'} className="dw-side-body">{chat}</div>
      </aside>
    </div>
  </main>;
}
