import { useEffect, useRef, useState } from 'react';
import { Search, X } from 'lucide-react';
import atlasUrl from './review06.json?url';
import './atlas.css';

export type Destination = 'cable'|'checks'|'thermal'|'survey'|'proposal'|'scene'|'installation'|'simulations'|'knowledge'|'research'|'chat';
type Mark = ['r',number,number,number,number,string,number,string|null] | ['o',number,number,number,string,string|null]
  | ['l',number,number,number,number,string,number,boolean] | ['i',number,number,number,number,string]
  | ['t',number,number,number,number,string[],number,string,boolean,string];
type Board = {id:string;title:string;group:string;state:string;entry:string;view:string;action:string;feedback:string;
  fields:[string,string][];fixture:{kind:string;note:string;details?:[string,string][]};art:Mark[];separateFields?:boolean;profile:string};
type Atlas = {groups:Record<string,string>;boards:Board[];assets:Record<string,string>;profiles:Record<string,{title:string;conventions:string[];sources:string[]}>;
  sources:Record<string,{title:string;url:string;scope:string}>};
let cache:Atlas|undefined;
const mapped:Record<string,[Destination,string]> = {
  E09:['cable','Mở sơ đồ và tuyến C1'],E10:['cable','Mở Bảng cáp C1'],E11:['cable','Sửa đầu nối C1'],E12:['cable','Sửa điểm dẫn hướng'],
  E13:['cable','Xem thử tuyến C1'],E14:['checks','Mở kiểm tra C1'],E15:['checks','Kiểm hình học tuyến C1'],E16:['checks','Định vị lỗi C1'],
  E17:['checks','Xem căn cứ tại lỗi C1'],E29:['proposal','Xuất tuyến DXF C1'],E35:['thermal','Mở ca nhiệt E38'],E38:['thermal','Xem Tmax và ΔT'],
  'RG-01':['survey','Mở khảo sát C1'],'WF-04':['proposal','Mở quyết định C1'],
  E01:['scene','Mở mô hình 3D'],E03:['scene','Mở mô hình 3D'],E04:['scene','Mở mô hình 3D'],
  E30:['installation','Mở lắp đặt'],E31:['installation','Mở lắp đặt'],E32:['installation','Mở lắp đặt'],
  E33:['simulations','Mở mô phỏng'],E34:['simulations','Mở mô phỏng'],E36:['simulations','Mở mô phỏng'],
};
const fold=(s:string)=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replaceAll('đ','d');
const color=(s:string|null)=>s?'#'+s:'none';
function Art({b,assets}:{b:Board;assets:Atlas['assets']}) {
  return <svg className="atlas-art" role="img" aria-label={b.view} viewBox={'261 236 925 '+(b.separateFields?'320':'472')}>
    {b.art.map((m,i)=>{
      const [,x,y,w]=m;
      if(m[0]==='r')return <rect key={i} x={x} y={y} width={w} height={m[4]} fill={color(m[5])} rx={m[6]} stroke={color(m[7])}/>;
      if(m[0]==='o')return <circle key={i} cx={x+w/2} cy={y+w/2} r={w/2} fill={color(m[4])} stroke={color(m[5])}/>;
      if(m[0]==='l')return <line key={i} x1={x} y1={y} x2={w} y2={m[4]} stroke={color(m[5])} strokeWidth={m[6]} strokeDasharray={m[7]?'5 4':undefined}/>;
      if(m[0]==='i')return <image key={i} x={x} y={y} width={w} height={m[4]} href={assets[m[5]]}/>;
      const [, , , ,height,lines,size,ink,bold,align]=m;
      const tx=x+(align==='center'?w/2:align==='right'?w:0), step=size*1.23, ty=y+height/2-(lines.length-1)*step/2+size*.34;
      return <text key={i} fontSize={size} fontWeight={bold?600:400} fill={color(ink)} textAnchor={align==='center'?'middle':align==='right'?'end':'start'}>
        {lines.map((text,n)=><tspan key={n} x={tx} y={ty+n*step}>{text}</tspan>)}</text>;
    })}</svg>;
}
export function ReferenceAtlas({close,navigate,available}:{close:()=>void;navigate:(dest:Destination)=>void;available:Destination[]}) {
  const ref=useRef<HTMLDialogElement>(null);
  const [data,setData]=useState(cache),[failure,setFailure]=useState(''),[retry,setRetry]=useState(0);
  const [query,setQuery]=useState(''),[group,setGroup]=useState(''),[selected,setSelected]=useState('E10');
  useEffect(()=>{if(ref.current&&!ref.current.open)ref.current.showModal();},[]);
  useEffect(()=>{
    if(cache){setData(cache);return;}
    const ctrl=new AbortController();setFailure('');
    fetch(atlasUrl,{signal:ctrl.signal}).then(async r=>{if(!r.ok)throw Error();const d:Atlas=await r.json();cache=d;if(!ctrl.signal.aborted)setData(d);})
      .catch(()=>{if(!ctrl.signal.aborted)setFailure('Chưa tải được danh mục offline.');});
    return ()=>ctrl.abort();
  },[retry]);
  const words=fold(query.trim()).split(/\s+/);
  const rows=data?.boards.filter(b=>(!group||group===b.group)&&words.every(w=>fold([b.id,b.title,b.view,b.entry,b.state].join(' ')).includes(w)))??[];
  const b=rows.find(r=>r.id===selected)??rows[0], p=b&&data?.profiles[b.profile];
  const direct=b?mapped[b.id]:undefined;
  return <dialog ref={ref} className="studio-atlas" onCancel={close} aria-label="Danh mục 224 chức năng">
    <header><div><small>Review 06 · Tham chiếu thiết kế</small><h2>Danh mục chức năng</h2></div>
      <button className="icon-button" onClick={close} aria-label="Đóng danh mục"><X size={18}/></button></header>
    {failure?<p role="alert">{failure} <button className="button" onClick={()=>setRetry(n=>n+1)}>Thử lại</button></p>:!data?<p role="status">Đang mở danh mục…</p>:
    <div className="atlas-columns"><aside><label className="atlas-search"><Search size={15}/><input autoFocus aria-label="Tìm chức năng" placeholder="Tìm theo mã hoặc tên…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <select aria-label="Nhóm chức năng" value={group} onChange={e=>setGroup(e.target.value)}><option value="">Tất cả nhóm</option>
        {Object.entries(data.groups).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select>
      <small>{rows.length} / {data.boards.length} chức năng</small><nav aria-label="Các màn tham chiếu">
        {rows.map(r=><button key={r.id} aria-current={r.id===b?.id?'page':undefined} onClick={()=>setSelected(r.id)}><code>{r.id}</code>{r.title}</button>)}</nav></aside>
      {b&&p?<article key={b.id}><small>{data.groups[b.group]} · {b.id}</small><h3>{b.title}</h3><p>{b.entry}</p>
        <div className="atlas-board-caption"><strong>{b.view}</strong><span>{b.state}</span></div><Art b={b} assets={data.assets}/>
        <dl>{b.fields.map(([key,value],i)=><div key={i}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
        <p><strong>{b.action}</strong> · {b.feedback}</p><p className="atlas-note">{b.fixture.kind} · {b.fixture.note}</p>
        {direct&&available.includes(direct[0])&&<button className="button primary" onClick={()=>navigate(direct[0])}>{direct[1]} →</button>}
        <details><summary>Quy ước dữ liệu và căn cứ · {p.title}</summary><ul>{p.conventions.map(s=><li key={s}>{s}</li>)}</ul>
          {p.sources.map(key=>{const source=data.sources[key];return source?<p key={key}><strong>{source.title}</strong><br/>{source.scope}<br/><small>{source.url}</small></p>:null;})}
          {b.fixture.details?.map(([label,value])=><p key={label}><strong>{label}</strong> · {value}</p>)}</details>
      </article>:<p>Không có chức năng khớp bộ lọc.</p>}</div>}
  </dialog>;
}
