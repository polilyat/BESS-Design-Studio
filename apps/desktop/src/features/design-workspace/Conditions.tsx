import { useState, type FormEvent } from 'react';
import { BasisEditor } from './BasisEditor';
import { OemBasisEditor } from './OemBasisEditor';
import type { Design } from './contracts';

type Props={design:Design;edit:(design:Design)=>void;importDesign:(input:Design)=>void;replaceThermalDataset:(input:Design)=>void};
export function Conditions({design,edit,importDesign,replaceThermalDataset}:Props){
  const [error,setError]=useState('');
  function submit(event:FormEvent<HTMLFormElement>,action:(get:(k:string)=>string)=>void){
    event.preventDefault();const data=new FormData(event.currentTarget);
    try{action(k=>String(data.get(k)??'').trim());setError('');}catch(reason){setError(String(reason));}
  }
  return <><BasisEditor basis={design.designBasis}
    apply={designBasis=>edit({...design,designBasis})}/><OemBasisEditor basis={design.oemBasis}
    apply={oemBasis=>edit({...design,oemBasis})}/><section className="dw-editor"><h3>Điều kiện tính và bằng chứng</h3>
  <form className="dw-fields" key={[design.name,design.caseId,design.timeZone,design.thermalSource,design.thermalDataKind].join('|')} onSubmit={e=>submit(e,get=>edit({...design,name:get('name'),caseId:get('case'),timeZone:get('zone'),thermalSource:get('source'),thermalBoundary:get('boundary'),scope:get('scope'),frameCoverage:get('coverage') as Design['frameCoverage'],thermalDataKind:get('dataKind') as Design['thermalDataKind']}))}>
    <label>Tên phương án<input name="name" defaultValue={design.name} required/></label><label>Mã ca tính<input name="case" defaultValue={design.caseId} required/></label>
    <label>Múi giờ<input name="zone" defaultValue={design.timeZone} required/></label><label>Nguồn trường nhiệt<input name="source" defaultValue={design.thermalSource}/></label>
    <label>Ranh giới nhiệt<input name="boundary" defaultValue={design.thermalBoundary}/></label>
    <label>Loại dữ liệu nhiệt<select name="dataKind" defaultValue={design.thermalDataKind??'supplied'}><option value="supplied">Dữ liệu do kỹ sư cung cấp</option><option value="synthetic">Dữ liệu mẫu giả định</option></select></label>
    <label>Phạm vi thiết kế<input name="scope" defaultValue={design.scope}/></label>
    <label>Độ phủ khung nhiệt<select name="coverage" defaultValue={design.frameCoverage}><option value="all-cells">Toàn bộ cell</option><option value="reported-group-extrema">Cực trị từng nhóm</option></select></label>
    <button className="button">Áp dụng điều kiện</button>
  </form>
  <h4>Tiêu chí nhiệt</h4>
  {design.profiles.length>0&&<label>Tiêu chí đang dùng<select value={design.profileId} onChange={e=>edit({...design,profileId:e.target.value})}>{design.profiles.map(p=><option key={p.id}>{p.id}</option>)}</select></label>}
  <form className="dw-fields" key={design.profileId+'-'+JSON.stringify(design.profiles)} onSubmit={e=>submit(e,get=>{
    const profile={id:get('id'),maxC:Number(get('maxC')),maxDeltaK:Number(get('delta')),version:get('version'),source:get('source')};
    edit({...design,profileId:profile.id,profiles:[...design.profiles.filter(p=>p.id!==profile.id),profile]});
  })}>
    <label>Mã tiêu chí<input name="id" required defaultValue={design.profileId}/></label>
    <label>Giới hạn Tmax (°C)<input type="number" step="any" name="maxC" required defaultValue={design.profiles.find(p=>p.id===design.profileId)?.maxC}/></label>
    <label>Giới hạn ΔT (K)<input type="number" step="any" min="0" name="delta" required defaultValue={design.profiles.find(p=>p.id===design.profileId)?.maxDeltaK}/></label>
    <label>Phiên bản tiêu chí<input name="version" required defaultValue={design.profiles.find(p=>p.id===design.profileId)?.version??'1'}/></label>
    <label>Căn cứ giới hạn<input name="source" required defaultValue={design.profiles.find(p=>p.id===design.profileId)?.source}/></label>
    <button className="button">Áp dụng tiêu chí</button>
  </form>
  <h4>Dữ liệu theo cell và thời điểm</h4>
  <details><summary>Thay bộ dữ liệu nhiệt</summary>
    <p>Nhập toàn bộ danh sách cell và khung của ca đo hiện tại. Hồ sơ trước vẫn xem được trong lịch sử.</p>
    <p>Ranh giới đo · {design.thermalBoundary || 'Chưa khai báo'}</p>
    <form onSubmit={e=>submit(e,get=>{
      const imported=JSON.parse(get('replacement'));
      const dataset=imported?.design ?? imported;
      if(!Array.isArray(dataset?.cells)||!dataset.cells.length||!Array.isArray(dataset?.frames)||!dataset.frames.length)
        throw Error('Bộ thay thế cần đủ danh sách cells và frames.');
      replaceThermalDataset({...design,cells:dataset.cells,frames:dataset.frames,thermalSource:get('replacementSource')});
    })}>
      <label>Nguồn mới và phiên bản dữ liệu<input name="replacementSource" required maxLength={1200}/></label>
      <label>Toàn bộ cells và frames (JSON)<textarea name="replacement" required rows={6}/></label>
      <button className="button">Thay toàn bộ khung và lưu phiên bản</button>
    </form>
  </details>
  <form className="dw-fields" onSubmit={e=>submit(e,get=>{
    const id=get('id'),time=get('time'),value=Number(get('temperature'));
    const frame=design.frames.find(row=>row.time===time);
    const groupId=get('group')||design.cells.find(c=>c.id===id)?.groupId||'default';
    const next={...frame,time,temperatures:{...frame?.temperatures,[id]:value}};
    edit({...design,cells:design.cells.some(c=>c.id===id)?design.cells.map(c=>c.id===id?{...c,groupId}:c):[...design.cells,{id,groupId}],
      frames:frame?design.frames.map(f=>f.time===time?next:f):[...design.frames,next]});
  })}><label>Mã cell<input name="id" list="dw-cell-ids" required/><datalist id="dw-cell-ids">{design.cells.map(c=><option key={c.id}>{c.id}</option>)}</datalist></label>
  <label>Nhóm cell<input name="group"/></label><label>Thời điểm mẫu<input name="time" required placeholder="HH:MM"/></label><label>Nhiệt độ cell (°C)<input type="number" step="any" name="temperature" required/></label>
  <button className="button">Ghi mẫu nhiệt</button></form>
  {design.frames.length>0&&<details><summary>{design.frames.length} thời điểm · {design.cells.length} cell</summary><div className="dw-tablewrap"><table><thead><tr><th>Thời điểm</th>{design.cells.map(c=><th key={c.id}>{c.id} (°C)</th>)}</tr></thead><tbody>{design.frames.map(f=><tr key={f.time}><td>{f.time}</td>{design.cells.map(c=><td key={c.id}>{f.temperatures[c.id]??'—'}</td>)}</tr>)}</tbody></table></div></details>}
  <h4>Danh mục tài liệu do dự án khai báo</h4>
  {design.evidence.map(item=><label className="dw-evidence" key={item.id}><input type="checkbox" checked={item.available} onChange={e=>edit({...design,evidence:design.evidence.map(row=>row.id===item.id?{...row,available:e.target.checked}:row)})}/>{item.label} <small>{item.source}</small></label>)}
  <form className="dw-fields" onSubmit={e=>submit(e,get=>{
    const evidence={id:get('id'),label:get('label'),source:get('source'),available:get('available')==='on'};
    edit({...design,evidence:[...design.evidence.filter(item=>item.id!==evidence.id),evidence]});
  })}><label>Mã bằng chứng<input name="id" required/></label><label>Tên bằng chứng<input name="label" required/></label><label>Nguồn bằng chứng<input name="source" required/></label>
  <label className="dw-check"><input type="checkbox" name="available"/>Đã có tài liệu</label><button className="button">Ghi bằng chứng</button></form>
  <details><summary>Nhập mô hình thiết kế JSON</summary><form onSubmit={e=>submit(e,get=>{
    const parsed=JSON.parse(get('model'));const data=parsed.design??parsed;
    if(typeof data.name!=='string'||typeof data.caseId!=='string'||!['equipment','routes','cells','frames','profiles','evidence'].every(key=>Array.isArray(data[key])))throw Error('Thiếu trường trong mô hình thiết kế.');
    if(data.equipment.some((eq:{ports?:unknown})=>!Array.isArray(eq?.ports))||data.routes.some((r:{points?:unknown})=>!Array.isArray(r?.points))||data.frames.some((f:{temperatures?:unknown})=>!f?.temperatures))throw Error('Cấu trúc thiết bị, tuyến hoặc mẫu nhiệt không hợp lệ.');
    importDesign(data);
  })}><label>Dữ liệu thiết kế<textarea name="model" required rows={6}/></label><button className="button">Nạp bản nháp JSON</button></form></details>
  {error&&<p role="alert">{error}</p>}</section></>;
}
