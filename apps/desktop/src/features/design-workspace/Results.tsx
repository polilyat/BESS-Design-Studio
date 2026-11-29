import { useState } from 'react';
import { Crosshair, FileDown } from 'lucide-react';
import type { Analysis, ExportFormat, Result, Snapshot, Thermal } from './contracts';
import type { ViewerSelection } from './EngineeringViewer';

type Focus=(selection:ViewerSelection)=>void;
const numberFormat = new Intl.NumberFormat('vi-VN', {maximumFractionDigits:4, useGrouping:false});
export const display=(value:unknown):string=>value==null?'—':typeof value==='number'?numberFormat.format(value):typeof value==='object'?JSON.stringify(value):String(value);
export const verdict=(state:string)=>({current:'Còn hiệu lực',unchanged:'Đầu vào còn nguyên',unchecked:'Chưa kiểm',stale:'Đã cũ',historical:'Lịch sử',modeled:'Đã tính',declared:'Đã khai báo',missing:'Thiếu dữ liệu',pass:'Đạt',fail:'Không đạt',insufficient:'Thiếu dữ liệu',unverified:'Chưa kiểm',blocked:'Bị chặn',ready:'Đủ điều kiện',draft:'Bản thiết kế',approved:'Đã duyệt kỹ thuật',step7:'Trả về bước 7',accepted:'Đã chấp thuận',declined:'Đã từ chối'}[state]??state);
export function ThermalConclusion({thermal}:{thermal:Thermal}) {
  const status=thermal.assessment??'unchecked';
  const label={pass:'Đạt tiêu chí nhiệt của ca hiện tại.',fail:'Không đạt tiêu chí nhiệt của ca hiện tại.',
    insufficient:'Chưa đủ cơ sở kết luận cho ca hiện tại.',unchecked:'Chưa có kết luận nhiệt đã kiểm cho phiên bản này.'};
  return <><p className="dw-thermal-status" role="status" data-assessment={status}>{label[status]}</p>
    {!!thermal.reasons?.length&&<ul className="dw-thermal-reasons">{thermal.reasons.map(reason=><li key={reason}>{reason}</li>)}</ul>}</>;
}
function verdictFor(row:Result,thermal:Thermal) {
  if(row.domain==='evidence'&&row.status==='pass')return verdict('declared');
  if(row.domain==='thermal'&&thermal.assessment==='insufficient')return 'Chưa đủ cơ sở';
  if(row.domain==='thermal'&&(!thermal.assessment||thermal.assessment==='unchecked'))return 'Chưa kiểm';
  return verdict(row.status);
}
function Rows({rows,thermal}:{rows:Result[];thermal:Thermal}){
  return <div className="dw-tablewrap"><table><thead><tr><th>Đối tượng / ca</th><th>Quy tắc</th><th>Giá trị</th><th>Ngưỡng</th><th>Ranh giới đo / nguồn</th><th>Kết luận</th></tr></thead>
  <tbody>{rows.map(r=><tr key={r.id}><td>{r.objectId}<small>{r.caseId} · {r.id}</small></td><td>{r.ruleId}<small>{r.ruleVersion}</small>{r.ruleSource&&<small>{r.ruleSource}</small>}</td><td>{display(r.value)} {r.unit}</td><td>{display(r.threshold)}</td><td>{display(r.boundary)}<small>{display(r.source)}</small></td><td>{verdictFor(r,thermal)}<small>{verdict(r.validity)}{r.checkedAt&&' · '+r.checkedAt}</small></td></tr>)}</tbody></table></div>;
}
export function Results({analysis,focus}:{analysis:Analysis;focus:Focus}){
  const {tmax,delta}=analysis.thermal;
  const peak = analysis.results.find(item=>item.domain==='thermal' && item.id.endsWith('/tmax'));
  const spread = analysis.results.find(item=>item.domain==='thermal' && item.id.endsWith('/delta'));
  return <section className="dw-editor"><h3>Kiểm tra điện và nhiệt</h3>
    <div className="dw-findings">{analysis.erc.map(r=><button className="dw-finding" key={r.id} data-status={r.status} onClick={()=>focus({kind:r.portId?'port':'route',id:r.portId||r.routeId,routeId:r.routeId,end:r.end})}>
      <Crosshair size={15}/><strong>{r.routeId}</strong><span>{r.portId||'Cổng chưa đấu'}</span><span>{r.message}</span><b>{verdict(r.status)}</b></button>)}</div>
    <ThermalConclusion thermal={analysis.thermal}/>
    {analysis.oemQualification&&analysis.oemQualification.status!=='not-required'&&
      <div className="dw-thermal-reasons">
        <p role="status">Đối chiếu OEM · {analysis.oemQualification.status==='insufficient'?'Chưa đủ bằng chứng':'Chưa xác minh độc lập'}</p>
        <ul>{analysis.oemQualification.reasons.map(reason=><li key={reason}>{reason}</li>)}</ul>
      </div>}
    <div className="dw-thermal"><button className="button" data-status={analysis.thermal.assessment==='insufficient'?'missing':peak?.status} disabled={!tmax} onClick={()=>tmax&&focus({kind:'cell',id:tmax.cellId,time:tmax.time,metric:'tmax'})}>Tmax {tmax?display(tmax.value)+' °C · '+tmax.cellId+' · '+tmax.time:'—'}{peak&&<b>{verdictFor(peak,analysis.thermal)}</b>}</button>
    <button className="button" data-status={analysis.thermal.assessment==='insufficient'?'missing':spread?.status} disabled={!delta} onClick={()=>delta&&focus({kind:'cell',id:delta.hotCellId,time:delta.time,metric:'delta'})}>ΔT {delta?display(delta.value)+' K · '+delta.hotCellId+' / '+delta.coldCellId+' · '+delta.time:'—'}{spread&&<b>{verdictFor(spread,analysis.thermal)}</b>}</button></div>
    <details><summary>Kết quả và căn cứ ({analysis.results.length})</summary><Rows rows={analysis.results} thermal={analysis.thermal}/></details>
  </section>;
}

export function Review({snapshot,role,locked,decide,download,readReport,actorId}:{actorId?:string;snapshot:Snapshot;role:string;locked:boolean;decide:(action:string,note:string)=>void;download:(format:ExportFormat)=>void;readReport:()=>void}){
  const [note,setNote]=useState('');
  const {state,checked,technicalReady,decisions}=snapshot;
  const canReview=role==='reviewer'||role==='owner', canDecide=role==='owner'&&(!actorId||decisions.at(-1)?.actorId!==actorId);
  return <section className="dw-editor"><h3>Phê duyệt và hồ sơ</h3>
    <p><strong>{verdict(state)}</strong> · {checked?'Kết quả còn hiệu lực':snapshot.check?'Kết quả phiên bản trước':'Chưa có kết quả đã kiểm'}</p>
    {snapshot.analysis.blockers.length>0&&<ul className="dw-blockers">{snapshot.analysis.blockers.map((s,i)=><li key={i}>{display(s)}</li>)}</ul>}
    <button className="button dw-read-report" disabled={locked} onClick={readReport}>Đọc báo cáo đề xuất</button>
    <label>Ý kiến quyết định<textarea value={note} onChange={e=>setNote(e.target.value)} rows={2} maxLength={2000} placeholder="Ghi căn cứ duyệt hoặc nội dung cần bổ sung"/></label>
    <div className="dw-subgrid"><div><h4>Kỹ sư trưởng</h4>
    <button className="button" disabled={locked||!canReview||!checked||!technicalReady||!note.trim()||decisions.length>0} onClick={()=>decide('approve',note)}>Duyệt kỹ thuật</button>
    <button className="button" disabled={locked||!canReview||!note.trim()||decisions.length>0} onClick={()=>decide('return',note)}>Trả về bước 7</button></div>
    <div><h4>Chủ đầu tư</h4><button className="button" disabled={locked||!canDecide||state!=='approved'||!note.trim()} onClick={()=>decide('accept',note)}>Chấp thuận</button>
    <button className="button" disabled={locked||!canDecide||state!=='approved'||!note.trim()} onClick={()=>decide('decline',note)}>Từ chối</button></div></div>
    {decisions.length>0&&<details open><summary>Lịch sử quyết định</summary>{decisions.map((r,i)=><p key={i}><strong>{{approve:'Duyệt kỹ thuật',return:'Trả về bước 7',accept:'Chấp thuận',decline:'Từ chối'}[r.action]??r.action}</strong> · {r.actorId} · {r.at} · {r.note}</p>)}</details>}
    <div className="dw-download"><button className="button" disabled={locked} onClick={()=>download('pdf')}><FileDown size={14}/>Xuất báo cáo PDF</button>
    <button className="button" disabled={locked} onClick={()=>download('html')}><FileDown size={14}/>Xuất báo cáo HTML</button>
    <button className="button" disabled={locked} onClick={()=>download('json')}><FileDown size={14}/>Xuất hồ sơ JSON</button>
    <button className="button" disabled={locked||!(snapshot.design.routes.length||snapshot.design.equipment.some(e=>e.ports.length)||snapshot.cadGeometry?.instances.length)} onClick={()=>download('dxf')}><FileDown size={14}/>Xuất bản vẽ DXF</button>
    <button className="button" disabled={locked||!snapshot.cadGeometry?.bom.length} onClick={()=>download('bom-csv')}><FileDown size={14}/>Xuất bảng vật tư CAD</button></div>
  </section>;
}
