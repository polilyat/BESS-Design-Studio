import { useEffect, useRef, useState } from 'react';
import { Check, Download, RotateCw } from 'lucide-react';
import { errorMessage, number, request } from '../../desktop';
import type { C1Changes, C1Review, Survey } from '../../shared/c1Review';
import { Plan } from './Plan';
import { ThermalSection, type ThermalMetric } from './ThermalSection';
import './review.css';

const surveyFields: [keyof Survey, string][] = [
  ['site','Địa điểm'], ['service','Mục tiêu vận hành'], ['demand','Nguồn phụ tải'],
  ['layout','Bản vẽ mặt bằng'], ['equipment','Hồ sơ thiết bị'], ['pe','Hồ sơ PE'], ['ambient','Nhiệt độ môi trường (°C)'],
];
const sample: Survey = { site:'DN-01 · ca mẫu', service:'Dịch chuyển phụ tải PV', demand:'MOCK-LOAD-01',
  layout:'MOCK-LAYOUT-01', equipment:'MOCK-INTERFACE-01', pe:'MOCK-PE-01', ambient:'30' };
const tabs = ['Khảo sát','Bảng cáp','Kiểm tra','Đề xuất'] as const;
const dims = [['rackOffset','Dịch Rack 05',-400,850],['moduleOffset','Dịch module',-250,250],
  ['p1Y','Tọa độ Y · P1',1250,2378],['p2Y','Tọa độ Y · P2',1250,2378]] as const;

function inputs(r:C1Review):C1Changes {
  return { cad:{...r.cad},survey:{...r.survey},currentA:r.currentA,thermalProfile:r.thermalProfile };
}

export type ReviewFocus = { saved:C1Review; selected:string };
export function C1ReviewPanel({ projectId, projectRole, target, onFocus }: { projectId?:string; projectRole?:string; target?:{id:string;sequence:number; step?:typeof tabs[number]}; onFocus?:(value:ReviewFocus|null)=>void }) {
  const [saved, setSaved] = useState<C1Review>();
  const [draft, setDraft] = useState<C1Changes>();
  const [preview,setPreview] = useState<{key:string; result:C1Review}>();
  const [tab, setTab] = useState<(typeof tabs)[number]>('Bảng cáp');
  const [selected, select] = useState('rack-05-dc-plus');
  const viewer = useRef<HTMLDivElement>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [failure, setFailure] = useState('');
  const lock = useRef(false);
  useEffect(()=>{if(target){select(target.id);setTab(target.step??'Bảng cáp');}},[target]);
  function accept(r:C1Review) { setSaved(r); setDraft(inputs(r)); setPreview(undefined); }
  useEffect(()=>{
    let alive=true;
    request('get_c1_review',{projectId}).then(r=>{if(alive) accept(r);},e=>{if(alive) setFailure(errorMessage(e));});
    return ()=>{alive=false;};
  },[projectId]);
  useEffect(()=>{ if(saved)onFocus?.({saved,selected}); return ()=>onFocus?.(null); },[saved,selected,onFocus]);
  async function perform(action:()=>Promise<void>) {
    if(lock.current)return;
    lock.current=true;setBusy(true);setFailure('');setMessage('');
    try { await action(); } catch(e) { setFailure(errorMessage(e)); }
    finally { lock.current=false;setBusy(false); }
  }
  function reload() {
    return perform(async()=>{accept(await request('get_c1_review',{projectId}));setMessage('Đã tải bản đang lưu.');});
  }
  if(!saved || !draft)return <section className="c1-review"><h2>Tuyến Rack 05 → PCS</h2>
    {failure?<><p role="alert">{failure}</p><button className="button" disabled={busy} onClick={reload}>Thử lại</button></>:<p role="status">Đang tải hồ sơ C1…</p>}</section>;
  const currentDraft=draft, revision=saved.revision, draftKey=JSON.stringify(draft);
  const dirty=JSON.stringify(inputs(saved))!==draftKey;
  const candidate=dirty&&preview?.key===draftKey?preview.result:undefined;
  const analysis=candidate?.analysis??saved.analysis;
  const canReview=!projectId||projectRole==='reviewer'||projectRole==='owner';
  const canEdit=canReview||projectRole==='editor';
  const invalid=!Number.isFinite(draft.currentA)||dims.some(([k])=>!Number.isFinite(draft.cad[k]));
  function previewDraft(){
    return perform(async()=>{const result=await request('preview_c1_review',{projectId,expectedRevision:revision,...currentDraft});
      setPreview({key:draftKey,result});setMessage('Viewer đang hiển thị bản nháp. Bản lưu vẫn là r'+revision+'.');});
  }
  const selectedPort=analysis.ports[selected], obstacle=analysis.obstacles.find(o=>o.id===selected);
  const intersection=analysis.conflicts.find(c=>c.objectId===selected);
  const showThermal=tab==='Kiểm tra'&&(selected==='e38-max'||selected==='e38-delta');
  function focusViewer(id:string) {
    select(id);
    viewer.current?.scrollIntoView({block:'nearest'});
  }
  function chooseThermal(metric:ThermalMetric) { focusViewer('e38-'+metric); }
  const status=dirty?'Bản nháp chưa lưu':saved.decision?.decision==='approve'?'Đã duyệt concept':saved.decision?.decision==='hold'?'Đang tạm giữ':
    !saved.checked?'Chưa kiểm':saved.conceptReady?'Có thể duyệt concept':'Cần xử lý';
  function save() {
    return perform(async()=>{const r=await request('save_c1_review',{projectId,expectedRevision:revision,...currentDraft});
      accept(r);setMessage('Đã lưu thiết kế r'+r.revision+'.');});
  }
  function check() {
    return perform(async()=>{const r=await request('check_c1_review',{projectId,expectedRevision:revision});accept(r);setTab('Kiểm tra');setMessage('Đã kiểm r'+r.revision+'.');});
  }
  function decide(decision:'hold'|'approve') {
    if(!saved)return;
    const previous=saved.decision;
    return perform(async()=>{const r=await request('decide_c1_review',{projectId,expectedRevision:revision,decision,note:note.trim(),
      expectedDecision:previous?{decision:previous.decision,note:previous.note}:null});
      accept(r);setNote('');setMessage('Đã ghi quyết định cho r'+r.revision+'.');});
  }
  function download(format:'dxf'|'html') {
    return perform(async()=>{const file=await request('export_c1_review',{projectId,expectedRevision:revision,format});
      const uri=URL.createObjectURL(new Blob([file.content],{type:format==='dxf'?'application/dxf':'text/html;charset=utf-8'}));
      const link=document.createElement('a');link.href=uri;link.download=file.filename;link.click();
      setTimeout(()=>URL.revokeObjectURL(uri),5000);setMessage('Đã tạo '+file.filename);});
  }
  return <section className="c1-review" aria-label="Hồ sơ tuyến C1">
    <header><div className="c1-eyebrow"><span>40HC / C1</span><span>r{revision}</span></div>
      <h2>Tuyến Rack 05 → PCS</h2><p className="c1-state" role="status">{status}</p></header>
    <nav className="c1-nav" aria-label="Các bước rà soát">{tabs.map(t=><button key={t} aria-current={tab===t?'step':undefined} onClick={()=>setTab(t)}>{t}</button>)}</nav>
    {(failure||message)&&<div className="c1-feedback" role={failure?'alert':'status'}>{failure||message}
      {failure&&<button className="button" disabled={busy} onClick={reload}>Nạp lại bản lưu</button>}</div>}
    {tab==='Khảo sát'&&<fieldset disabled={busy}><legend>Hồ sơ đầu vào</legend><div className="c1-fields">
      {surveyFields.map(([key,label])=><label key={key}>{label}<input value={draft.survey[key]??''} maxLength={480}
        onChange={e=>setDraft({...draft,survey:{...draft.survey,[key]:e.target.value}})}/></label>)}</div>
      <button className="button" onClick={()=>{const filled={...draft.survey};for(const [k] of surveyFields)if(!filled[k]?.trim())filled[k]=sample[k];setDraft({...draft,survey:filled});}}>Điền mẫu vào ô trống</button></fieldset>}
    {(tab==='Bảng cáp'||tab==='Kiểm tra')&&<div ref={viewer}>
      {tab==='Kiểm tra'&&<div className="c1-diagram" aria-label="Chọn viewer kiểm tra">
        <button aria-pressed={!showThermal} onClick={()=>select('dc-route-01')}>Tuyến điện</button>
        <button aria-pressed={showThermal} onClick={()=>chooseThermal('max')}>Mặt cắt nhiệt E38</button></div>}
      {showThermal?<ThermalSection thermal={analysis.thermal} metric={selected==='e38-delta'?'delta':'max'} choose={chooseThermal}/>:<>
      <div className="c1-sld" aria-label="Sơ đồ điện một sợi">
        <button aria-pressed={selected==='rack-05-dc-plus'} onClick={()=>select('rack-05-dc-plus')}>Rack 05 DC+</button>
        <button className="c1-connection" aria-pressed={selected==='dc-route-01'} onClick={()=>select('dc-route-01')}>dc-route-01</button>
        <div>{Object.entries(analysis.ports).filter(([id])=>id.startsWith('pcs-')).map(([id,p])=><button key={id} aria-pressed={selected===id}
          data-connected={analysis.route.vertexIds.at(-1)===id} onClick={()=>select(id)}>{p.label} {analysis.route.vertexIds.at(-1)===id?'●':'○'}</button>)}</div>
      </div>
      <Plan analysis={analysis} selected={selected} choose={select}/>
      <div className="c1-evidence" aria-live="polite"><strong>{selectedPort?.label||obstacle?.label||selected}</strong>
        <span>{selectedPort?selectedPort.point.join(' / ')+' mm · '+selectedPort.provenance:intersection?intersection.point.map(v=>number(v)).join(' / ')+' mm · '+intersection.locator:obstacle?.locator||analysis.registration.locator}</span>
        <details><summary>Căn cứ của đối tượng</summary><p>{analysis.registration.source}</p><p>{obstacle?.locator||selectedPort?.provenance||analysis.registration.locator}</p>
        <small>Hệ {analysis.frameId} · sai số quy đổi tối đa {number(analysis.registration.maxResidualMm)} mm. Các đầu cực được đặt theo mặt thiết bị của mô hình concept.</small></details></div>
      {tab==='Kiểm tra'&&<button className="button" onClick={()=>setTab('Bảng cáp')}>Sửa tuyến dc-route-01 trong Bảng cáp →</button>}
      </>}</div>}
    {tab==='Bảng cáp'&&<fieldset disabled={busy}><legend>Chỉnh tuyến · dc-route-01</legend>
      <p>{candidate?'Chiều dài nháp':'Chiều dài bản lưu'} <strong>{number(analysis.route.lengthMm)} mm</strong>
        {candidate&&<> · bản lưu {number(saved.analysis.route.lengthMm)} mm</>}</p>
      <div className="c1-fields">{dims.map(([key,label,min,max])=><label key={key}>{label} (mm)<input type="number" step="1" min={min} max={key==='p2Y'&&draft.cad.wallOpening?2357:max}
        value={Number.isFinite(draft.cad[key])?draft.cad[key]:''} onChange={e=>setDraft({...draft,cad:{...draft.cad,[key]:e.target.valueAsNumber}})}/></label>)}
        <label>Đầu đích<select value={draft.cad.targetPort??''} onChange={e=>setDraft({...draft,cad:{...draft.cad,targetPort:e.target.value}})}>
          <option value="">Hở mạch</option>{Object.entries(analysis.ports).filter(([id])=>id.startsWith('pcs-')).map(([id,p])=><option value={id} key={id}>{p.label}</option>)}</select></label>
        <label>Dòng khảo sát (A)<input type="number" min="0.01" max="10000" step="any" value={Number.isFinite(draft.currentA)?draft.currentA:''}
          onChange={e=>setDraft({...draft,currentA:e.target.valueAsNumber})}/></label></div>
      <label className="c1-check"><input type="checkbox" checked={draft.cad.wallOpening} onChange={e=>setDraft({...draft,cad:{...draft.cad,wallOpening:e.target.checked}})}/> Đề xuất lỗ xuyên vách 120 × 120 mm</label>
    </fieldset>}
    {tab==='Kiểm tra'&&<><fieldset disabled={busy}><legend>Điện và hình học</legend>
      <p>{analysis.route.connected?(analysis.route.polarityPass?'Đúng cực tính DC':'Sai cực tính DC'):'Thiếu cổng đích'} · {number(analysis.electrical.resistanceMilliOhm)} mΩ · {number(analysis.electrical.dropV)} V · {number(analysis.electrical.lossW)} W</p>
      {analysis.rules.map(r=><button className="c1-rule" aria-pressed={selected===r.objectId} key={r.id} onClick={()=>focusViewer(r.objectId)}><span>{r.label}</span><b className={r.pass?'c1-ok':'c1-warn'}>{r.pass?'Đạt':'Cần xử lý →'}</b></button>)}</fieldset>
      <fieldset disabled={busy}><legend>Ca nhiệt · E38 / 120 s</legend><label>Bộ ngưỡng<select value={draft.thermalProfile} onChange={e=>setDraft({...draft,thermalProfile:e.target.value as C1Changes['thermalProfile']})}><option value="strict">Chặt · 33 °C / 8 K</option><option value="wide">Rộng · 36 °C / 10 K</option></select></label>
      <div className="c1-diagram">{(['max','delta'] as const).map(k=><button key={k} aria-pressed={selected==='e38-'+k} onClick={()=>chooseThermal(k)}>{k==='max'?'Tmax '+number(analysis.thermal.tMaxC)+' °C':'ΔT '+number(analysis.thermal.deltaTK)+' K'} · {(k==='max'?analysis.thermal.maxPass:analysis.thermal.deltaPass)?'Đạt':'Cảnh báo'}</button>)}</div>
      <small>{analysis.thermal.source}</small></fieldset></>}
    {tab==='Đề xuất'&&<fieldset disabled={busy}><legend>Quyết định sơ bộ · r{revision}</legend>
      <p>{saved.conceptReady?'Đủ điều kiện duyệt concept.':'Cần đủ hồ sơ khảo sát và một lần kiểm đạt trên bản đã lưu.'}</p>
      <p>Phát hành kỹ thuật chờ đầu cực OEM, số đo công trình và phê duyệt xuyên vách.</p>
      {saved.decision&&<p><strong>{saved.decision.decision==='approve'?'Đã duyệt concept':'Đã tạm giữ'}</strong> · {saved.decision.note}</p>}
      <label>Ghi chú quyết định<textarea value={note} maxLength={1000} onChange={e=>setNote(e.target.value)}/></label>
      {!canReview&&<small>Quyết định do người duyệt hoặc chủ dự án ghi.</small>}
      <div className="c1-actions"><button className="button" disabled={!canReview||dirty||!note.trim()} onClick={()=>decide('hold')}>Tạm giữ</button>
      <button className="button primary" disabled={!canReview||dirty||!saved.conceptReady||!note.trim()} onClick={()=>decide('approve')}>Duyệt concept</button></div>
      <div className="c1-actions"><button className="button" disabled={dirty} onClick={()=>download('html')}><Download size={14}/> Báo cáo HTML</button>
        <button className="button" disabled={dirty||!analysis.route.polarityPass||!analysis.route.connected} onClick={()=>download('dxf')}><Download size={14}/> Tuyến DXF</button></div>
      </fieldset>}
    <footer className="c1-actions">{dirty&&<button className="button" disabled={busy} onClick={()=>setDraft(inputs(saved))}>Bỏ sửa nháp</button>}
      {dirty&&<button className="button" disabled={busy||invalid} onClick={previewDraft}>Xem trước trên CAD</button>}
      {dirty&&<button className="button primary" disabled={busy||invalid||!canEdit} onClick={save}><Check size={14}/> Lưu thay đổi</button>}
      {!dirty&&<button className="button" disabled={busy||!canEdit} onClick={check}><RotateCw size={14}/> Chạy kiểm tra r{revision}</button>}</footer>
  </section>;
}
