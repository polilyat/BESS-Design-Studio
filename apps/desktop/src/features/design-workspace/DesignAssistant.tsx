import { useState } from 'react';
import type { ViewerSelection } from './EngineeringViewer';
import type { CadPlaced, MissingDimensions, Snapshot, WaypointProposal, WorkspaceCall } from './contracts';
import { display, ThermalConclusion, verdict } from './Results';
import { waypointCoordinates } from './waypointCoordinates';
import { SourcesViewer } from './evidence/SourcesViewer';

type Props = {
  snapshot: Snapshot;
  selection: ViewerSelection|null;
  cadObject?: CadPlaced;
  proposal?: WaypointProposal;
  disabled: boolean;
  canEdit: boolean;
  dirty: boolean;
  call: WorkspaceCall;
  onPreview: (proposal?: WaypointProposal)=>void;
  onSave: (snapshot: Snapshot, notice: string)=>void;
  onFocus: (selection: ViewerSelection, plan?: boolean)=>void;
  onRun: (action: ()=>Promise<void>)=>Promise<void>;
  onCheck: ()=>void;
};
const normalize = (text:string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/đ/g,'d');
const pointLabel = (p:{xMm:number;yMm:number}) => '('+display(p.xMm)+', '+display(p.yMm)+') mm';
const changedValues = [['lengthM','Chiều dài','m'],['voltageDropV','Sụt áp','V'],['lossW','Tổn hao','W']] as const;

export function DesignAssistant({snapshot,selection,cadObject,proposal,disabled,canEdit,dirty,call,onPreview,onSave,onFocus,onRun,onCheck}:Props) {
  const [intent,setIntent]=useState<'move'|'erc'|'thermal'|'sources'|'help'|null>(null);
  const [request,setRequest]=useState('');
  const [x,setX]=useState(''), [y,setY]=useState('');
  const {design,analysis}=snapshot;
  const routeId=selection?.routeId ?? (selection?.kind==='route'?selection.id:undefined);
  const route=design.routes.find(r=>r.id===routeId);
  const index=selection?.waypointIndex ?? (route?.points.length===3?1:undefined);
  const point=index!==undefined ? route?.points[index] : undefined;
  const interior=Boolean(route && index!==undefined && index>0 && index<route.points.length-1);
  const pending=proposal?.baseRevision===snapshot.revision && proposal.routeId===routeId && proposal.waypointIndex===index && !dirty ? proposal : undefined;
  const previous=snapshot.analysis.electrical.find(r=>r.routeId===routeId);
  const next=pending?.preview.analysis.electrical.find(r=>r.routeId===routeId);
  const [feedback,setFeedback]=useState({text:'',revision:snapshot.revision});
  const message=feedback.revision===snapshot.revision?feedback.text:'';
  const setMessage=(text:string,revision=snapshot.revision)=>setFeedback({text,revision});
  const reset=()=>{onPreview(undefined);setMessage('');};
  const selectPoint=(id:string,i?:number)=>{
    reset();setX('');setY('');
    onFocus({kind:'route',id,routeId:id,waypointIndex:i},true);
  };
  function ask(text:string) {
    reset();setRequest('');
    const q=normalize(text);
    if (/\b(nguon|tai lieu|trich dan|citation)\b/.test(q)) {setIntent('sources');return;}
    if (cadObject && /\b(cad|cum|chi tiet|cau kien|rack|vi tri|toa do)\b/.test(q)) {
      setIntent('help');
      const frame=cadObject.parentId ? 'Cụm cha '+cadObject.parentId
        : cadObject.anchorPortId ? 'Cổng khảo sát '+cadObject.anchorPortId : 'Mốc bản vẽ';
      setMessage(cadObject.id+' · '+cadObject.label+' · XYZ bản vẽ '+cadObject.worldOriginMm.map(display).join(' / ')+' mm'
        +' · Góc Z '+display(cadObject.worldYawDeg)+'° · '+frame+'. Mở Bố trí CAD để chỉnh vị trí.');
      return;
    }
    if (/\b(rack|pack|tu dien|thiet bi)\b/.test(q)&&/doi|move|dich/.test(q)) {
      setIntent('help');setMessage('Lệnh dời hiện hỗ trợ điểm giữa của tuyến cáp. Chọn tuyến trên CAD để đề xuất tọa độ.');return;
    }
    const wantsMove=/\b(doi|sua|move|dich|chuyen)\b/.test(q)&&/\b(neo|tuyen|waypoint|xy|p\d+)\b|toa do/.test(q);
    if (wantsMove) {
      setIntent('move');setX('');setY('');
      const named=design.routes.filter(r=>q.split(/[\s,;:()]+/).includes(normalize(r.id)));
      const namedObject=q.match(/\b[a-z][a-z0-9]*[-_.][a-z0-9][a-z0-9_.-]*\b/);
      if(named.length>1||(!named.length&&namedObject)) {
        setIntent('help');setMessage('Chưa xác định được một tuyến của dự án từ yêu cầu này. Hãy chọn tuyến trên CAD rồi bấm Dời điểm neo.');return;
      }
      const target=named.length===1?named[0]:route??(design.routes.length===1?design.routes[0]:undefined);
      const idx=q.match(/\bp(\d+)\b/);
      if(target) onFocus({kind:'route',id:target.id,routeId:target.id,waypointIndex:idx?Number(idx[1]):(target.id===routeId?index:undefined)},true);
      try {
        const coordinates=waypointCoordinates(text);
        setX(coordinates.x);setY(coordinates.y);
      } catch(error) {setMessage(error instanceof Error?error.message:String(error));}
    } else if (/nhiet|tmax|δt|delta|nong/.test(q)) {
      setIntent('thermal');
    } else if (/erc|dien|cong|ket noi/.test(q)) {
      setIntent('erc');
      if (/chay|kiem tra lai/.test(q) && canEdit && !dirty) onCheck();
    } else {
      setIntent('help');setMessage('Bạn muốn định vị kết quả điện, xem nhiệt theo cell hay dời một điểm neo của tuyến cáp?');
    }
  }
  const missing:MissingDimensions=[];
  if(!x.trim())missing.push('xMm');
  if(!y.trim())missing.push('yMm');
  const cannotWrite=disabled||dirty||!canEdit;
  async function preview() {
    if(cannotWrite||!route||!interior||index===undefined||missing.length)return;
    await onRun(async()=>{
      const value=await call('preview_design_assistant_waypoint',{expectedRevision:snapshot.revision,routeId:route.id,waypointIndex:index,xMm:Number(x),yMm:Number(y)});
      onPreview(value);
    });
  }
  async function confirm() {
    if(cannotWrite||!pending)return;
    await onRun(async()=>{
      try {
        const saved=await call('confirm_design_assistant_waypoint',{expectedRevision:pending.baseRevision,routeId:pending.routeId,waypointIndex:pending.waypointIndex,...pending.after,token:pending.token});
        onSave(saved,'Đã áp dụng đề xuất vào CAD '+saved.cadRevision+'.');
        setIntent(null);setX('');setY('');
      } catch(error) {
        onPreview(undefined);
        const head=await call('get_design_workspace',{});
        if(head.revision!==pending.baseRevision) {
          const current=head.design.routes.find(r=>r.id===pending.routeId)?.points[pending.waypointIndex];
          onSave(head,'Bản nền đã đổi từ hồ sơ '+pending.baseRevision+' sang '+head.revision+'.');
          setMessage('Điểm nền khi đề xuất '+pointLabel(pending.before)+'. Hiện tại '+(current?pointLabel(current):'đã bỏ điểm')+'. Hãy xem trước lại trên phiên bản mới.',head.revision);
          return;
        }
        throw error;
      }
    });
  }
  const erc=analysis.erc.filter(r=>!routeId||r.routeId===routeId);
  const {tmax,delta}=analysis.thermal;
  const changes=snapshot.assistantHistory??(snapshot.assistantChange?[snapshot.assistantChange]:[]);
  return <section className="dw-assistant" aria-label="Trợ lý thiết kế">
    <header><h2>Trợ lý thiết kế</h2><small>Công cụ tại máy · Hồ sơ {snapshot.revision}</small></header>
    <div className="dw-assistant-body">
      {cadObject&&<button type="button" className="button" onClick={()=>onFocus({kind:'cad',id:cadObject.id},true)}>
        Định vị {cadObject.id} trên CAD
      </button>}
      {dirty&&<p role="status">Lưu hoặc hủy bản nháp để đề xuất trên bản CAD hiện hành.</p>}
      <div className="dw-assistant-tools">
        <button onClick={()=>ask('Dời điểm neo')} aria-pressed={intent==='move'}>Dời điểm neo</button>
        <button onClick={()=>ask('ERC')} aria-pressed={intent==='erc'}>Tra ERC</button>
        <button onClick={()=>ask('nhiệt')} aria-pressed={intent==='thermal'}>Tra nhiệt</button>
        <button onClick={()=>ask('Nguồn')} aria-pressed={intent==='sources'}>Mở nguồn</button>
      </div>
      {message&&<p role="status">{message}</p>}
      {intent==='sources'&&<SourcesViewer snapshot={snapshot} call={call} assetIds={selection?[selection.id]:[]} canEdit={false}/>}
      {intent==='move'&&<div className="dw-assistant-panel">
        <h3>Đề xuất dời điểm neo</h3>
        {!design.routes.length?<p>Thêm tuyến trong Bảng cáp để chọn điểm neo.</p>:<>
          <label>Tuyến cần dời<select disabled={disabled} value={routeId??''} onChange={e=>selectPoint(e.target.value)}><option value="" disabled>Chọn tuyến trên bản vẽ hoặc tại đây</option>{design.routes.map(r=><option key={r.id}>{r.id}</option>)}</select></label>
          {route&&<>{route.points.length<3?<p>Tuyến {route.id} chỉ có hai đầu. Thêm điểm giữa ở Bảng cáp.</p>:<>
            <label>Điểm giữa tuyến<select disabled={disabled} value={interior?index:''} onChange={e=>selectPoint(route.id,Number(e.target.value))}><option value="" disabled>Chọn điểm neo giữa tuyến</option>{route.points.slice(1,-1).map((p,i)=><option key={i} value={i+1}>P{i+1} · {pointLabel(p)}</option>)}</select></label>
            {interior&&point&&<>{pending?<section className="dw-proposal" aria-label="Đề xuất chờ xác nhận">
              <h3>Trước và sau · P{index}</h3><p>{pointLabel(pending.before)} → <b>{pointLabel(pending.after)}</b></p>
              <p>Nét đứt trên CAD biểu diễn tuyến đề xuất.</p>
              <dl>{changedValues.map(([key,label,unit])=><div key={key}><dt>{label} ({unit})</dt><dd>{display(previous?.[key])} → {display(next?.[key])}</dd></div>)}</dl>
              <details><summary>Phép kiểm chịu ảnh hưởng ({pending.preview.analysis.affectedResultIds.length})</summary>{pending.preview.analysis.affectedResultIds.map(id=><p key={id}>{id}</p>)}</details>
              <button className="button primary" disabled={cannotWrite} onClick={()=>void confirm()}>Áp dụng đề xuất</button>
              <button className="button" disabled={disabled} onClick={reset}>Sửa đề xuất</button>
              <button className="button" disabled={disabled} onClick={()=>{reset();setIntent(null);setMessage('Đã hủy đề xuất. CAD '+snapshot.cadRevision+' giữ nguyên.');}}>Hủy đề xuất</button>
            </section>:<form onSubmit={e=>{e.preventDefault();void preview();}}>
              <p>Điểm P{index} hiện ở {pointLabel(point)}. Nhập tọa độ đích trên mặt bằng XY.</p>
              <div className="dw-assistant-xy">{(['X','Y'] as const).map((axis,i)=><label key={axis}>{axis} đích (mm)<input required type="number" step="any" disabled={cannotWrite} value={i?y:x} onChange={e=>(i?setY:setX)(e.target.value)}/></label>)}</div>
              <button className="button primary" disabled={cannotWrite||!!missing.length}>Xem trước trên CAD</button>
              {!!missing.length&&<button type="button" className="button" disabled={cannotWrite} onClick={()=>void onRun(async()=>{
                const saved=await call('record_design_assistant_waypoint_input',{expectedRevision:snapshot.revision,routeId:route.id,waypointIndex:index!,missingDimensions:missing});
                onSave(saved,'Đã ghi người phụ trách và kích thước cần bổ sung.');setIntent(null);
              })}>Chưa biết · ghi việc cần bổ sung</button>}
            </form>}</>}
          </>}</>}
        </>}
      </div>}
      {intent==='erc'&&<div className="dw-assistant-panel"><h3>Đầu nối {routeId??'trong dự án'}</h3>
        <p>{snapshot.checked?'Đã kiểm':'Kết quả dự tính'} · CAD {snapshot.cadRevision}</p>
        {erc.map(r=><button key={r.id} className="dw-probe" onClick={()=>onFocus({kind:r.portId?'port':'route',id:r.portId||r.routeId,routeId:r.routeId,end:r.end})}><b>{r.routeId} · {r.portId||'Cổng hở'}</b><span>{verdict(r.status)} · {r.message}</span></button>)}
        {!erc.length&&<p>Chưa có đầu nối để tra trong phạm vi này.</p>}
        <button className="button" disabled={cannotWrite} onClick={onCheck}>Chạy kiểm tra phiên bản này</button>
      </div>}
      {intent==='thermal'&&<div className="dw-assistant-panel"><h3>Nhiệt theo cell</h3>
        <p>{design.caseId} · {design.timeZone} · {design.thermalDataKind==='synthetic'?'Dữ liệu mẫu':'Dữ liệu cung cấp'}</p>
        <ThermalConclusion thermal={analysis.thermal}/>
        {tmax&&<button className="dw-probe" onClick={()=>onFocus({kind:'cell',id:tmax.cellId,time:tmax.time,metric:'tmax'})}><b>Tmax · {display(tmax.value)} °C</b>{tmax.cellId} · {tmax.time}</button>}
        {delta&&<button className="dw-probe" onClick={()=>onFocus({kind:'cell',id:delta.hotCellId,time:delta.time,metric:'delta'})}><b>ΔT · {display(delta.value)} K</b>{delta.hotCellId} / {delta.coldCellId} · {delta.time}</button>}
        <small>{design.thermalSource}</small>
      </div>}
      {!!changes.length&&<details><summary>Lịch sử đề xuất đã áp dụng ({changes.length})</summary>{changes.map(audit=><article key={audit.revision}><p>{audit.routeId} · P{audit.waypointIndex} · {pointLabel(audit.before)} → {pointLabel(audit.after)}</p><small>Hồ sơ {audit.revision} · CAD {audit.cadRevision} · {audit.actorId} · {audit.at}</small></article>)}</details>}
      {!!snapshot.assistantInputRequests?.length&&<details><summary>Lịch sử yêu cầu bổ sung ({snapshot.assistantInputRequests.length})</summary>{snapshot.assistantInputRequests.map(r=><p key={r.revision}>{r.routeId} · P{r.waypointIndex} · cần {r.missingDimensions.map(d=>d==='xMm'?'X':'Y').join(', ')} (mm) · {r.actorId} · hồ sơ {r.baseRevision}</p>)}</details>}
    </div>
    <form className="dw-assistant-prompt" onSubmit={e=>{e.preventDefault();if(request.trim())ask(request);}}>
      <label>Yêu cầu theo bản vẽ<textarea rows={2} maxLength={800} placeholder="Ví dụ: dời P1 đến X 1600 Y 650" value={request} onChange={e=>setRequest(e.target.value)}/></label>
      <button className="button" disabled={disabled||!request.trim()}>Tra trên dự án</button>
    </form>
  </section>;
}
