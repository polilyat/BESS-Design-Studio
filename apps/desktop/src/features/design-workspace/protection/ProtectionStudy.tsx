import { useEffect, useState } from 'react';
import type { WorkspaceCall } from '../contracts';
import { problem } from '../transport';
import { downloadJSON } from '../evidence/helpers';
import { blank, example } from './inputs';
import type { Curve, CurrentUnit, HistoryRow, ProtectionInput, Receipt, TimeUnit } from './contracts';
import './protection.css';

const status = {pass:'Đủ khoảng cách', fail:'Không đạt', uncertain:'Chưa bảo đảm khoảng thời gian yêu cầu', insufficient:'Thiếu dữ liệu'};
const number = new Intl.NumberFormat('vi-VN', {maximumSignificantDigits:6});
const display = (n:number|null)=>n===null?'—':number.format(n);
const band = (value:[number,number]|null)=>value?value.map(display).join(' – '):'—';
function Numeric({value,onChange,label}:{value:number|null;onChange:(n:number|null)=>void;label:string}) {
  return <input aria-label={label} type="number" step="any" min="0" value={value??''}
    onChange={e=>onChange(e.target.value===''?null:e.target.valueAsNumber)}/>;
}

function Device({heading,value,onChange}:{heading:string;value:Curve;onChange:(value:Curve)=>void}) {
  function set<K extends keyof Curve>(key:K,v:Curve[K]){onChange({...value,[key]:v});}
  return <fieldset><legend>{heading}</legend>
    <div className="protection-fields">
      <label>Mã thiết bị<input value={value.device} onChange={e=>set('device',e.target.value)}/></label>
      <label>Loại đặc tuyến<select value={value.characteristic} onChange={e=>set('characteristic',e.target.value as Curve['characteristic'])}>
        <option value="unknown">Chưa xác định</option><option value="total-clearing">Thời gian cắt hoàn toàn</option>
        <option value="initial-operation">Thời gian bắt đầu tác động</option></select></label>
      <label>Nguồn đặc tuyến<input value={value.source} onChange={e=>set('source',e.target.value)}/></label>
      <label>Phiên bản tài liệu<input value={value.edition} onChange={e=>set('edition',e.target.value)}/></label>
      <label>Đơn vị dòng<select value={value.currentUnit} onChange={e=>set('currentUnit',e.target.value as CurrentUnit)}><option>A</option><option>kA</option></select></label>
      <label>Đơn vị thời gian<select value={value.timeUnit} onChange={e=>set('timeUnit',e.target.value as TimeUnit)}><option>s</option><option>ms</option></select></label>
      <label>Nội suy<select value={value.interpolation} onChange={e=>set('interpolation',e.target.value as Curve['interpolation'])}>
        <option value="tabulated">Chỉ dùng điểm đã nhập</option><option value="log-log">Log–log giữa hai điểm</option></select></label>
    </div>
    <table className="data-table"><thead><tr><th>Dòng ({value.currentUnit})</th><th>Sớm nhất ({value.timeUnit})</th><th>Muộn nhất ({value.timeUnit})</th><th/></tr></thead>
      <tbody>{value.points.map((p,i)=><tr key={i}>{(['current','earliest','latest'] as const).map((key,j)=><td key={key}>
        <Numeric label={heading+' · '+['Dòng','Sớm nhất','Muộn nhất'][j]+' '+(i+1)} value={p[key]}
          onChange={v=>set('points',value.points.map((a,k)=>k===i?{...a,[key]:v}:a))}/></td>)}
        <td><button type="button" aria-label={'Xóa điểm '+(i+1)+' '+heading} onClick={()=>set('points',value.points.filter((_,k)=>i!==k))}>Xóa</button></td></tr>)}</tbody></table>
    <button type="button" className="button" disabled={value.points.length>=128}
      onClick={()=>set('points',[...value.points,{current:null,earliest:null,latest:null}])}>Thêm điểm</button>
  </fieldset>;
}

export function ProtectionStudy({projectId,revision,editable,call}:{projectId:string;revision:number;editable:boolean;call:WorkspaceCall}) {
  const [input,setInput]=useState<ProtectionInput>(blank);
  const [record,setRecord]=useState<Receipt|null>(null),[history,setHistory]=useState<HistoryRow[]>([]);
  const [offset,setOffset]=useState(0),[refresh,setRefresh]=useState(0),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [saved,setSaved]=useState(false);
  useEffect(()=>{
    let active=true;
    call('list_design_protection',{offset}).then(rows=>{if(active)setHistory(rows);}).catch(e=>{if(active)setError(problem(e));});
    return ()=>{active=false;};
  },[call,offset,refresh]);
  function change(value:ProtectionInput){setInput(value);setRecord(null);setSaved(false);setError('');}
  function set<K extends keyof ProtectionInput>(key:K,value:ProtectionInput[K]){change({...input,[key]:value});}
  async function run(save:boolean) {
    if(!input.title.trim()){setError('Nhập tên phép kiểm.');return;}
    if([input.downstream,input.upstream].some(c=>c.points.some(p=>p.current===null||p.current<=0))){
      setError('Nhập dòng dương cho từng điểm đặc tuyến.');return;
    }
    setBusy(true);setError('');
    try{
      const r=await call(save?'save_design_protection':'calculate_design_protection',{expectedRevision:revision,study:input});
      setRecord(r);setSaved(save);if(save){setOffset(0);setRefresh(n=>n+1);}
    }catch(e){setError(problem(e));}finally{setBusy(false);}
  }
  async function open(id:string){
    setBusy(true);setError('');
    try{
      const r=await call('get_design_protection',{receiptId:id});setInput(r.artifact.inputs);setRecord(r);setSaved(true);
    }catch(e){setError(problem(e));}finally{setBusy(false);}
  }
  const result=record?.artifact.result;
  return <section className="protection-study" aria-label="Nghiên cứu phối hợp bảo vệ">
    <h2>Phối hợp bảo vệ</h2><p>So thời gian cắt hoàn toàn của thiết bị hạ lưu với thời gian bắt đầu tác động của thiết bị thượng lưu tại từng dòng sự cố.</p>
    <fieldset disabled={busy} className="protection-editor"><legend>Đầu vào · hồ sơ R{revision}</legend>
      <div className="protection-actions"><button type="button" className="button" onClick={()=>change(blank())}>Nhập ca mới</button>
        <button type="button" className="button" onClick={()=>change(example())}>Nạp ví dụ tổng hợp</button></div>
      <div className="protection-fields">
        <label>Tên phép kiểm<input value={input.title} onChange={e=>set('title',e.target.value)}/></label>
        <label>Mạch bảo vệ<input value={input.circuit} onChange={e=>set('circuit',e.target.value)}/></label>
        <label>Loại dữ liệu<select value={input.basis} onChange={e=>set('basis',e.target.value as ProtectionInput['basis'])}>
          <option value="project">Dữ liệu người dùng nhập</option><option value="synthetic">Ví dụ tổng hợp</option></select></label>
        <label>Đường dòng sự cố<select value={input.faultBasis} onChange={e=>set('faultBasis',e.target.value as ProtectionInput['faultBasis'])}>
          <option value="unknown">Chưa xác nhận</option><option value="same-series-current">Hai thiết bị nối tiếp, cùng dòng</option></select></label>
      </div><div className="protection-devices"><Device heading="Thiết bị hạ lưu" value={input.downstream} onChange={c=>set('downstream',c)}/>
        <Device heading="Thiết bị thượng lưu" value={input.upstream} onChange={c=>set('upstream',c)}/></div>
      <fieldset><legend>Dòng sự cố và khoảng thời gian phối hợp</legend><table className="data-table">
        <thead><tr><th>Vị trí sự cố</th><th>Dòng</th><th>Đơn vị</th><th>Nguồn tính dòng</th><th/></tr></thead>
        <tbody>{input.faults.map((f,i)=>{
          const update=(v:Partial<typeof f>)=>set('faults',input.faults.map((item,k)=>i===k?{...item,...v}:item));
          return <tr key={i}><td><input aria-label={'Vị trí sự cố '+(i+1)} value={f.location} onChange={e=>update({location:e.target.value})}/></td>
            <td><Numeric value={f.current} label={'Dòng sự cố '+(i+1)} onChange={v=>update({current:v})}/></td>
            <td><select aria-label={'Đơn vị dòng sự cố '+(i+1)} value={f.currentUnit} onChange={e=>update({currentUnit:e.target.value as CurrentUnit})}><option>A</option><option>kA</option></select></td>
            <td><input aria-label={'Nguồn dòng sự cố '+(i+1)} value={f.source} onChange={e=>update({source:e.target.value})}/></td>
            <td><button type="button" onClick={()=>set('faults',input.faults.filter((_,k)=>k!==i))}>Xóa</button></td></tr>;
        })}</tbody></table>
        <button type="button" className="button" disabled={input.faults.length>=64}
          onClick={()=>set('faults',[...input.faults,{location:'',current:null,currentUnit:'A',source:''}])}>Thêm dòng sự cố</button>
        <div className="protection-fields"><label>Khoảng thời gian yêu cầu<Numeric label="Khoảng thời gian yêu cầu" value={input.requiredMargin} onChange={v=>set('requiredMargin',v)}/></label>
          <label>Đơn vị<select value={input.marginUnit} onChange={e=>set('marginUnit',e.target.value as TimeUnit)}><option>s</option><option>ms</option></select></label>
          <label>Nguồn giới hạn<input value={input.marginSource} onChange={e=>set('marginSource',e.target.value)}/></label></div>
      </fieldset><div className="protection-actions"><button type="button" className="button primary" onClick={()=>void run(false)}>Tính phối hợp</button>
        {editable&&<button type="button" className="button" onClick={()=>void run(true)}>Tính và lưu biên nhận</button>}</div>
    </fieldset>
    {error&&<p role="alert">{error}</p>}
    {record&&result&&<section className="protection-result" aria-label="Kết quả phối hợp"><h3>{status[result.status]}</h3>
      <p>{record.artifact.inputs.basis==='synthetic'?'Ví dụ tổng hợp':'Dữ liệu người dùng nhập'} · R{record.artifact.revision} · {saved?'Đã lưu':'Chưa lưu'}
        {record.artifact.revision!==revision?' · Thuộc phiên bản trước':''}</p><p>{result.scope}</p>
      {result.missing.map(s=><p key={s}>{s}</p>)}
      <table className="data-table"><thead><tr><th>Vị trí</th><th>Dòng (A)</th><th>Hạ lưu (s)</th><th>Thượng lưu (s)</th><th>Khoảng cách (s)</th><th>Đánh giá</th></tr></thead>
        <tbody>{result.rows.map((r,i)=><tr key={i}><td>{r.location}</td><td>{display(r.currentA)}</td><td>{band(r.downstreamS)}</td><td>{band(r.upstreamS)}</td>
          <td>{r.minimumMarginS===null?'—':display(r.minimumMarginS)+' – '+display(r.maximumMarginS)}</td>
          <td>{status[r.status]}{r.missing.map(s=><small key={s}>{s}</small>)}</td></tr>)}</tbody></table>
      <small>SHA-256 {record.receiptId}</small><button type="button" className="button"
        onClick={()=>downloadJSON('BESS-protection-'+projectId+'-r'+record.artifact.revision+'.json',record)}>Xuất JSON</button>
    </section>}
    <section className="protection-history" aria-label="Biên nhận đã lưu"><h3>Biên nhận đã lưu</h3>
      {!history.length&&<p>Chưa có biên nhận ở trang này.</p>}
      {history.map(h=><button type="button" className="button" key={h.receiptId} disabled={busy}
        onClick={()=>void open(h.receiptId)}>R{h.revision} · {h.title} · {h.receiptId.slice(0,10)}</button>)}
      {(offset>0||history.length===25)&&<div className="protection-actions">
        <button type="button" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-25))}>Trang trước</button>
        <button type="button" disabled={history.length<25} onClick={()=>setOffset(n=>n+25)}>Trang sau</button></div>}
    </section>
  </section>;
}
