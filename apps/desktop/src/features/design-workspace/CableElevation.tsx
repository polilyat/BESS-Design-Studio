import type { Electrical, PointMm, Port, Route } from './contracts';
import { display } from './Results';

export function CableElevation({route, ports, result, select}:{
  route:Route; ports:Port[]; result?:Electrical; select:(selection:{kind:'route'|'port';id:string;routeId:string;waypointIndex?:number})=>void;
}) {
  if (!result?.geometryMode) return null;
  if (result.geometryMode === 'incomplete-xyz') return <section className="dw-editor" aria-label="Cao độ tuyến">
    <h3>Thiếu cao độ tuyến · {route.id}</h3><p>Bổ sung Z (mm) để tính chiều dài không gian và kết quả điện.</p>
    <div className="dw-tags">{result.missingElevations?.map(gap=>gap.kind==='port'
      ? <button key={'port/'+gap.portId} onClick={()=>select({kind:'port',id:gap.portId,routeId:route.id})}>Cổng {gap.portId}</button>
      : <button key={'p/'+gap.pointIndex} onClick={()=>select({kind:'route',id:route.id,routeId:route.id,waypointIndex:gap.pointIndex})}>P{gap.pointIndex}</button>)}</div>
  </section>;
  const from = ports.find(p=>p.id===route.fromPortId), to = ports.find(p=>p.id===route.toPortId);
  const vertices: {point:PointMm;label:string;port?:boolean;index?:number}[] = [
    ...(from ? [{point:from,label:from.id,port:true}] : []),
    ...route.points.map((point,index)=>({point,label:'P'+index,index})),
    ...(to ? [{point:to,label:to.id,port:true}] : []),
  ];
  if (vertices.some(v=>v.point.zMm==null)) return null;
  let station = 0;
  const profile = vertices.map((v,i) => {
    if (i) station += Math.hypot(v.point.xMm-vertices[i-1].point.xMm,v.point.yMm-vertices[i-1].point.yMm);
    return {...v,station,z:v.point.zMm!};
  });
  const zs = profile.map(p=>p.z), lo = Math.min(...zs), hi = Math.max(...zs);
  const x = (s:number)=> 50 + s/Math.max(station,1)*500;
  const y = (z:number)=> hi===lo ? 65 : 108 - (z-lo)/(hi-lo)*83;
  return <section className="dw-editor" aria-label="Cao độ tuyến"><h3>Trắc dọc tuyến · {route.id}</h3>
    <p>Chiều dài qua các điểm neo {display(result.geometryMm)} mm · đoạn nối tới cổng {display(result.leadLengthMm)} mm.</p>
    <svg viewBox="0 0 600 142" style={{width:'100%',maxHeight:172}} aria-label="Trắc dọc Z theo lý trình chiếu bằng">
      <path d="M50 16V110H552" fill="none" stroke="var(--hairline)"/>
      <polyline fill="none" stroke="var(--accent)" strokeWidth="2" points={profile.map(p=>x(p.station)+','+y(p.z)).join(' ')}/>
      {profile.map((p,i)=><circle key={i} cx={x(p.station)} cy={y(p.z)} r="3.5" fill="var(--accent)"><title>{p.label} · Z {display(p.z)} mm</title></circle>)}
      <g fontSize="10" fill="var(--ink-muted)"><text x="6" y="16">Z (mm)</text><text x="4" y={y(hi)}>{display(hi)}</text>
        {lo!==hi&&<text x="4" y={y(lo)}>{display(lo)}</text>}<text x="50" y="132">0</text><text x="550" y="132" textAnchor="end">Lý trình chiếu bằng {display(station)} mm</text></g>
    </svg>
    <div className="dw-tags" aria-label="Điểm trên trắc dọc">{profile.map((p,i)=><button key={i}
      onClick={()=>select({kind:p.port?'port':'route',id:p.port?p.label:route.id,routeId:route.id,waypointIndex:p.index})}>
      {p.label} · Z {display(p.z)} mm</button>)}</div>
  </section>;
}
