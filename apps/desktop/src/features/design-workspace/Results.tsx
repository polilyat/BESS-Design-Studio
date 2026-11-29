import { useState } from 'react';
import { Crosshair, FileDown } from 'lucide-react';
import type { Analysis, Result, Snapshot } from './contracts';
import type { ViewerSelection } from './EngineeringViewer';

type Focus=(selection:ViewerSelection)=>void;
export const display=(value:unknown):string=>value==null?'—':typeof value==='object'?JSON.stringify(value):String(value);
export const verdict=(state:string)=>({pass:'Đạt',fail:'Không đạt',insufficient:'Thiếu dữ liệu',unverified:'Chưa kiểm',blocked:'Bị chặn',ready:'Đủ điều kiện',draft:'Bản thiết kế',approved:'Đã duyệt kỹ thuật',step7:'Trả về bước 7',accepted:'Đã chấp thuận',declined:'Đã từ chối'}[state]??state);
function Rows({rows}:{rows:Result[]}){
  return <div className="dw-tablewrap"><table><thead><tr><th>Đối tượng / ca</th><th>Quy tắc</th><th>Giá trị</th><th>Ngưỡng</th><th>Ranh giới đo / nguồn</th><th>Kết luận</th></tr></thead>
  <tbody>{rows.map(r=><tr key={r.id}><td>{r.objectId}<small>{r.caseId} · {r.id}</small></td><td>{r.ruleId}<small>{r.ruleVersion}</small></td><td>{display(r.value)} {r.unit}</td><td>{display(r.threshold)}</td><td>{display(r.boundary)}<small>{display(r.source)}</small></td><td>{verdict(r.status)}</td></tr>)}</tbody></table></div>;
}
export function Results({analysis,focus}:{analysis:Analysis;focus:Focus}){
  const {tmax,delta}=analysis.thermal;
  return <section className="dw-editor"><h3>Kiểm tra điện và nhiệt</h3>
    <div className="dw-findings">{analysis.erc.map(r=><button className="dw-finding" key={r.id} data-status={r.status} onClick={()=>focus({kind:r.portId?'port':'route',id:r.portId||r.routeId,routeId:r.routeId,end:r.end})}>
      <Crosshair size={15}/><strong>{r.routeId}</strong><span>{r.portId||'Cổng chưa đấu'}</span><span>{r.message}</span><b>{verdict(r.status)}</b></button>)}</div>
    <div className="dw-thermal"><button className="button" disabled={!tmax} onClick={()=>tmax&&focus({kind:'cell',id:tmax.cellId,time:tmax.time,metric:'tmax'})}>Tmax {tmax?display(tmax.value)+' °C · '+tmax.cellId+' · '+tmax.time:'—'}</button>
    <button className="button" disabled={!delta} onClick={()=>delta&&focus({kind:'cell',id:delta.hotCellId,time:delta.time,metric:'delta'})}>ΔT {delta?display(delta.value)+' K · '+delta.hotCellId+' / '+delta.coldCellId+' · '+delta.time:'—'}</button></div>
    <details><summary>Kết quả và căn cứ ({analysis.results.length})</summary><Rows rows={analysis.results}/></details>
  </section>;
}

export function Review({snapshot,role,locked,decide,download}:{snapshot:Snapshot;role:string;locked:boolean;decide:(action:string,note:string)=>void;download:(format:'html'|'json')=>void}){
  const [note,setNote]=useState('');
  const {state,checked,technicalReady,decisions}=snapshot;
  const canReview=role==='reviewer'||role==='owner', canDecide=role==='owner';
  return <section className="dw-editor"><h3>Phê duyệt và hồ sơ</h3>
    <p><strong>{verdict(state)}</strong> · {checked?'Kết quả còn hiệu lực':snapshot.check?'Kết quả phiên bản trước':'Chưa có kết quả đã kiểm'}</p>
    {snapshot.analysis.blockers.length>0&&<ul className="dw-blockers">{snapshot.analysis.blockers.map((s,i)=><li key={i}>{display(s)}</li>)}</ul>}
    <label>Ý kiến quyết định<textarea value={note} onChange={e=>setNote(e.target.value)} rows={2}/></label>
    <div className="dw-subgrid"><div><h4>Kỹ sư trưởng</h4>
    <button className="button" disabled={locked||!canReview||!checked||!technicalReady||!note.trim()||['approved','accepted','declined'].includes(state)} onClick={()=>decide('approve',note)}>Duyệt kỹ thuật</button>
    <button className="button" disabled={locked||!canReview||!note.trim()||['accepted','declined'].includes(state)} onClick={()=>decide('return',note)}>Trả về bước 7</button></div>
    <div><h4>Chủ đầu tư</h4><button className="button" disabled={locked||!canDecide||state!=='approved'||!note.trim()} onClick={()=>decide('accept',note)}>Chấp thuận</button>
    <button className="button" disabled={locked||!canDecide||state!=='approved'||!note.trim()} onClick={()=>decide('decline',note)}>Từ chối</button></div></div>
    {decisions.length>0&&<details open><summary>Lịch sử quyết định</summary>{decisions.map((r,i)=><p key={i}><strong>{r.action}</strong> · {r.actorId} · {r.note}</p>)}</details>}
    <div className="dw-download"><button className="button" disabled={locked} onClick={()=>download('html')}><FileDown size={14}/>Xuất báo cáo HTML</button>
    <button className="button" disabled={locked} onClick={()=>download('json')}><FileDown size={14}/>Xuất hồ sơ JSON</button></div>
  </section>;
}
