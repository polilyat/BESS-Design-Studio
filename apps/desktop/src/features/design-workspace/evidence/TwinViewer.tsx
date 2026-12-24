import { useEffect, useRef, useState } from 'react';
import type { Snapshot, WorkspaceCall } from '../contracts';
import { problem } from '../transport';
import type { EvidenceSelection, Replay, ReplayInput, TwinContext, TwinResponse } from './contracts';
import { downloadJSON, modelObjects, readingText } from './helpers';

const zones = [
  ['UTC','UTC'],['Asia/Ho_Chi_Minh','Việt Nam (UTC+07:00)'],['America/New_York','New York'],
] as const;
const seconds = (replay:Replay,index:number) => (Date.parse(replay.frames[index].timestamp)-Date.parse(replay.frames[0].timestamp))/1000;
const displayTime = (stamp:string,zone:string) => new Intl.DateTimeFormat('vi-VN',{
  timeZone:zone,dateStyle:'short',timeStyle:'long',
}).format(new Date(stamp));

export function TwinViewer({snapshot,call,selection,canEdit,onContext,preferredReplayId}:{
  snapshot:Snapshot;call:WorkspaceCall;selection?:EvidenceSelection|null;canEdit:boolean;onContext?:(value:TwinContext|null)=>void;
  preferredReplayId?:string;
}) {
  const [response,setResponse]=useState<TwinResponse>();
  const [replayId,setReplayId]=useState(preferredReplayId);
  const [assetId,setAssetId]=useState(selection?.id??'');
  const [frameIndex,setFrameIndex]=useState(0);
  const [zone,setZone]=useState<string>(snapshot.design.timeZone.includes('+07')?'Asia/Ho_Chi_Minh':'UTC');
  const [error,setError]=useState(''),[busy,setBusy]=useState(true),[reload,setReload]=useState(0);
  const upload=useRef<HTMLInputElement>(null);
  const sequence=useRef(0);
  const replay=response?.replay;
  const frame=replay?.frames[frameIndex];
  const binding=replay?.bindings.find(x=>x.assetId===assetId)??replay?.bindings[0];
  const projectId=snapshot.projectId;
  const objects=modelObjects(snapshot);
  const selectedInstant=selection?.time?.includes("T")?Date.parse(selection.time):NaN;
  const missingSelectionTime=Number.isFinite(selectedInstant)&&!replay?.frames.some(item=>Date.parse(item.timestamp)===selectedInstant);

  useEffect(()=>{
    const request=++sequence.current;
    setBusy(true);setError('');
    void call('get_design_twin',replayId?{replayId}:{}).then(value=>{
      if(sequence.current!==request)return;
      if(value.projectId!==projectId)throw Error('Phản hồi replay thuộc dự án khác.');
      setResponse(value);
      const cursor=value.replay?.frames.findIndex(item=>Date.parse(item.timestamp)===selectedInstant);
      setFrameIndex(typeof cursor==='number'&&cursor>=0?cursor:0);
    }).catch(e=>{if(sequence.current===request){setResponse(undefined);setError(problem(e));}})
      .finally(()=>{if(sequence.current===request)setBusy(false);});
    return ()=>{sequence.current++;};
  },[call,projectId,snapshot.revision,replayId,reload,selectedInstant]);
  useEffect(()=>{if(selection?.id)setAssetId(selection.id);},[selection?.id]);
  useEffect(()=>{
    onContext?.(replay&&frame&&binding?{replay,frame,binding}:null);
  },[onContext,replay,frame,binding]);

  function template() {
    const id=objects.includes(selection?.id??'')?selection!.id:objects[0];
    if(!id)return;
    const designRevision=snapshot.designRevision,cadRevision=snapshot.cadRevision;
    const demo:ReplayInput={
      id:'replay-01',label:'Bộ đo minh họa',boundProjectId:projectId,designRevision,cadRevision,
      sourceKind:'synthetic',measurementSource:'Tín hiệu giả lập',simulationSource:'Dữ liệu đối chiếu giả lập',
      boundary:'Điểm cảm biến trên đối tượng '+id,supersedes:null,
      bindings:[{assetId:id,sensorId:'S-01',unit:'°C'}],
      frames:[
        {timestamp:'2026-11-29T08:00:00Z',measurements:{'S-01':{value:30.5,quality:'good'}},simulation:{[id]:{value:30,quality:'good'}}},
        {timestamp:'2026-11-29T08:01:00Z',measurements:{'S-01':{value:null,quality:'missing'}},simulation:{[id]:{value:32,quality:'good'}}},
        {timestamp:'2026-11-29T08:02:00Z',measurements:{'S-01':{value:35,quality:'suspect'}},simulation:{[id]:{value:34,quality:'good'}}},
      ],
    };
    downloadJSON('BESS-replay-template.json',demo);
  }

  async function importFile(file:File|undefined) {
    if(!file || busy)return;
    const request=++sequence.current;
    setBusy(true);setError('');
    try{
      if(file.size>4_000_000)throw Error('Tệp replay vượt 4 MB.');
      const data=JSON.parse(await file.text());
      if(!data||Array.isArray(data)||typeof data!=='object')throw Error('Tệp replay phải chứa một đối tượng JSON.');
      const result=await call('import_design_twin',{...data,expectedRevision:snapshot.revision});
      if(sequence.current!==request)return;
      if(result.projectId!==projectId||!result.replay)throw Error('Không nhận được replay của dự án.');
      setResponse(result);setReplayId(result.replay.id);setFrameIndex(0);
    }catch(e){if(sequence.current===request)setError(problem(e));}
    finally{if(sequence.current===request)setBusy(false);}
  }

  const actual=frame&&binding?frame.measurements[binding.sensorId]:undefined;
  const model=frame&&binding?frame.simulation[binding.assetId]:undefined;
  const compared = !replay?.stale && !!binding && actual?.quality==='good'&&model?.quality==='good' && actual.value!==null && model.value!==null;
  const gap = actual?.value==null;
  return <section className="ev-panel" aria-label="Replay digital twin">
    <div className="ev-actions">
      <button className="button" disabled={busy} onClick={()=>setReload(x=>x+1)}>Tải lại replay</button>
      {canEdit&&<><button className="button" disabled={!objects.length} onClick={template}>Tải JSON mẫu</button>
        <button className="button" disabled={!objects.length||busy} onClick={()=>upload.current?.click()}>Nhập replay JSON</button>
        <input type="file" accept=".json,application/json" hidden ref={upload} onChange={e=>{const file=e.currentTarget.files?.[0];e.currentTarget.value='';void importFile(file);}}/></>}
    </div>
    {error&&<p className="dw-warning" role="alert">{error}</p>}
    {busy&&<p role="status">Đang đọc replay…</p>}
    {!busy&&!replay&&!error&&<p>{objects.length?'Chưa có bộ replay. Nạp JSON đã gắn với thiết kế hiện tại hoặc mở bộ minh họa A/B.':'Thêm đối tượng vào dự án để ánh xạ cảm biến.'}</p>}
    {!!response?.items.length&&<label>Bộ replay<select value={replay?.id??''} disabled={busy} onChange={e=>setReplayId(e.target.value)}>
      {response.items.map(item=><option key={item.id} value={item.id}>{item.label} · {item.id}{item.mappingState==='replaced'?' · bản đã thay':''}</option>)}
    </select></label>}
    {replay&&binding&&frame&&<>
      <div className="ev-identity"><b>{replay.sourceKind==='synthetic'?'Dữ liệu minh họa':'Dữ liệu đo do người nhập khai báo'}</b>
        <span>Thiết kế {replay.designRevision} · CAD {replay.cadRevision}</span><span>Chỉ đọc vận hành</span></div>
      {replay.stale&&<p className="dw-warning" role="status">Replay thuộc phiên bản thiết kế hoặc CAD cũ.</p>}
      {selection?.id&&binding.assetId!==selection.id&&<p className="dw-warning" role="status">Viewer đang chọn {selection.id}. Replay đang hiển thị {binding.assetId}.</p>}
      {missingSelectionTime&&<p className="dw-warning" role="status">Bộ replay này thiếu khung đúng thời điểm đang chọn trong viewer.</p>}
      {replay.mappingState==='replaced'&&<p className="dw-warning" role="status">Đang xem ánh xạ đã được thay thế.</p>}
      <div className="ev-fields">
        <label>Đối tượng và cảm biến<select value={binding.assetId} onChange={e=>setAssetId(e.target.value)}>
          {replay.bindings.map(item=><option key={item.assetId} value={item.assetId}>{item.assetId} → {item.sensorId} ({item.unit})</option>)}
        </select></label>
        <label>Múi giờ hiển thị<select value={zone} onChange={e=>setZone(e.target.value)}>
          {zones.map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      </div>
      <label>Thời điểm replay <b>{seconds(replay,frameIndex)} s</b>
        <input aria-label="Tua replay" aria-valuetext={seconds(replay,frameIndex)+' giây'} type="range"
          min={0} max={replay.frames.length-1} value={frameIndex} onChange={e=>setFrameIndex(Number(e.target.value))}/>
      </label>
      {replay.frames.length<=12&&<div className="ev-actions" role="group" aria-label="Khung replay">
        {replay.frames.map((item,index)=><button className="button" key={item.timestamp} aria-pressed={frameIndex===index} onClick={()=>setFrameIndex(index)}>{seconds(replay,index)} s</button>)}
      </div>}
      <time dateTime={frame.timestamp} title={frame.timestamp}>{displayTime(frame.timestamp,zone)}</time>
      <table className="ev-table">
        <thead><tr><th scope="col">Đối tượng</th><th scope="col">Cảm biến</th><th scope="col">Đo</th><th scope="col">Mô phỏng</th><th scope="col">Đo − mô phỏng</th></tr></thead>
        <tbody><tr><th scope="row">{binding.assetId}</th><td>{binding.sensorId}</td>
          <td>{readingText(actual,binding.unit)}</td><td>{replay.simulationSource?readingText(model,binding.unit):'Chưa có mẫu đối chiếu'}</td>
          <td>{compared?(actual.value!-model.value!).toLocaleString('vi-VN',{maximumFractionDigits:8})+' '+(binding.unit==='°C'?'K':binding.unit):'—'}</td></tr></tbody>
      </table>
      {gap&&<p className="dw-warning" role="status">Thiếu mẫu ở {binding.sensorId} tại thời điểm đã chọn.</p>}
      <dl className="ev-details"><dt>Nguồn đo</dt><dd>{replay.measurementSource}</dd><dt>Nguồn mô phỏng</dt><dd>{replay.simulationSource??'Chưa khai báo'}</dd>
        <dt>Ranh giới</dt><dd>{replay.boundary}</dd><dt>Ánh xạ thay thế</dt><dd>{replay.supersedes??'—'}</dd>
        {replay.sourceSha256&&<><dt>SHA-256 nguồn</dt><dd className="ev-hash">{replay.sourceSha256}</dd></>}
        <dt>SHA-256 replay</dt><dd className="ev-hash">{replay.artifactSha256}</dd></dl>
    </>}
  </section>;
}
