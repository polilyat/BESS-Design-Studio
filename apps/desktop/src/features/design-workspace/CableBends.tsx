import { useState, type FormEvent } from 'react';
import type { BendResult, Route } from './contracts';
import { display, verdict } from './Results';

export function CableBends({route,result,locked,edit,locate}:{route:Route;result?:BendResult;locked:boolean;
  edit:(next:Route)=>void;locate:(pointIndex:number)=>void}) {
  const [expanded,setExpanded] = useState(!!route.bendRequirement);
  const req=route.bendRequirement;
  function apply(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data=new FormData(e.currentTarget);
    const field=(name:string)=>String(data.get(name)??'').trim();
    const radius=(name:string)=>field(name)===''?null:Number(field(name));
    edit({...route,bendRequirement:{minimumRadiusMm:radius('minimum'),documentId:field('document'),
      edition:field('edition'),locator:field('locator'),radiusBasis:field('basis')==='centerline'?'centerline':'unknown',
      planarAssumption:data.has('xy')?'xy':null},
      points:route.points.map((p,i)=>i===0||i===route.points.length-1?p:{...p,bendRadiusMm:radius('r'+i)})});
  }
  return <details className="dw-editor" open={expanded} onToggle={e=>setExpanded(e.currentTarget.open)}>
    <summary>Kiểm tra bán kính uốn · {route.id}</summary>
    <p>Kiểm tra bán kính thiết kế tại các điểm uốn giữa tuyến. Chiều dài điện đang tính theo đường gấp khúc.</p>
    <form key={JSON.stringify([req,route.points])} onSubmit={apply}>
      <fieldset disabled={locked}><div className="dw-fields">
        <label>Bán kính tối thiểu (mm)<input name="minimum" type="number" step="any" min="0" defaultValue={req?.minimumRadiusMm??''}/></label>
        <label>Căn cứ bán kính<select name="basis" defaultValue={req?.radiusBasis??'unknown'}>
          <option value="unknown">Chưa xác nhận</option><option value="centerline">Bán kính theo tim cáp</option>
        </select></label>
        <label>Mã tài liệu cáp<input name="document" maxLength={120} defaultValue={req?.documentId}/></label>
        <label>Ấn bản tài liệu<input name="edition" maxLength={120} defaultValue={req?.edition}/></label>
        <label>Trang, bảng hoặc mục<input name="locator" maxLength={240} defaultValue={req?.locator}/></label>
        <label><input name="xy" type="checkbox" defaultChecked={req?.planarAssumption==='xy'}/>Tuyến nằm trên một mặt phẳng XY</label>
      </div>
      <div className="dw-fields">{route.points.slice(1,-1).map((p,i)=><label key={i}>Bán kính khai báo P{i+1} (mm)
        <input name={'r'+(i+1)} type="number" step="any" min="0" defaultValue={p.bendRadiusMm??''}/></label>)}
        <button className="button">Đặt điều kiện uốn</button>
      </div></fieldset>
    </form>
    {result&&<section aria-label="Kết quả bán kính uốn">
      <p><strong>{verdict(result.status)}</strong> · {result.geometryMode.toUpperCase()} · {result.ruleId} / {result.ruleVersion}</p>
      {result.reasons.map((reason,i)=><p key={i}>{reason}</p>)}
      <div className="dw-tablewrap"><table aria-label="Bán kính tại điểm uốn"><thead><tr>
        {['Điểm','Góc đổi hướng (°)','R khai báo (mm)','Tiếp tuyến (mm)','Kết quả'].map(text=><th key={text}>{text}</th>)}</tr></thead>
        <tbody>{result.corners.map(c=><tr key={c.pointIndex}><th><button onClick={()=>locate(c.pointIndex)}>P{c.pointIndex}</button></th>
          <td>{display(c.turnDeg)}</td><td>{display(c.declaredRadiusMm)}</td><td>{display(c.tangentMm)}</td>
          <td>{c.status==='straight'?'Thẳng':verdict(c.status)} {c.reasons.join(' · ')}</td></tr>)}</tbody></table></div>
      {result.segments.filter(s=>s.status!=='pass').map(s=><p key={s.startIndex}>
        <button className="button" onClick={()=>locate(s.startIndex)}>P{s.startIndex} → P{s.endIndex}</button>
        {' '+verdict(s.status)+' · '+s.reasons.join(' · ')}</p>)}
    </section>}
  </details>;
}
