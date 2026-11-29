import { useState, type FormEvent, type ReactNode } from 'react';
import { Plus } from 'lucide-react';
import type { Design, Route } from './contracts';
import type { ViewerSelection } from './EngineeringViewer';

type Edit = (design: Design) => void;
type FormProps = {design:Design;edit:Edit};
const val = (form:FormData,name:string) => String(form.get(name)??'').trim();
const num = (form:FormData,name:string) => Number(val(form,name));
const elevation = (form:FormData) => ({zMm:val(form,'z') === '' ? null : num(form,'z')});
function entry(event:FormEvent<HTMLFormElement>){event.preventDefault();return new FormData(event.currentTarget);}
function unique(id:string, ids:string[]){if(!id || ids.includes(id)) throw Error('Mã trống hoặc trùng: '+id);}
function Field({label,name,number,initial,required=true}:{label:string;name:string;number?:boolean;initial?:string|number;required?:boolean}){
  return <label>{label}<input name={name} type={number?'number':'text'} step={number?'any':undefined} required={required} defaultValue={initial}/></label>;
}
function AddForm({children,submit,label}:{children:ReactNode;submit:(form:FormData)=>void;label:string}){
  const [error,setError]=useState('');
  return <form className="dw-fields" onSubmit={event=>{
    const form=entry(event); try {submit(form);setError('');event.currentTarget.reset();}catch(reason){setError(String(reason));}
  }}>{children}<button className="button" type="submit"><Plus size={14}/>{label}</button>{error&&<span role="alert">{error}</span>}</form>;
}

export function EquipmentEditor({design,edit,select}:{select:(s:ViewerSelection)=>void}&FormProps){
  const [target,setTarget]=useState('');
  const [portId,setPortId]=useState('');
  const selectedPort=design.equipment.find(eq=>eq.id===target)?.ports.find(p=>p.id===portId);
  const current=design.equipment.some(e=>e.id===target)?target:design.equipment[0]?.id??'';
  return <section className="dw-editor"><h3>Thiết bị và cổng đấu nối</h3>
    <div className="dw-subgrid"><div><AddForm label="Thêm thiết bị" submit={form=>{
      const id=val(form,'id');unique(id,design.equipment.map(e=>e.id));
      edit({...design,equipment:[...design.equipment,{id,ports:[]}]});setTarget(id);select({kind:'equipment',id});
    }}><Field name="id" label="Mã thiết bị"/></AddForm></div>
    <div><AddForm key={JSON.stringify([target,selectedPort])} label={selectedPort?'Cập nhật cổng':'Thêm cổng'} submit={form=>{
      const id=val(form,'port');if(id!==selectedPort?.id)unique(id,design.equipment.flatMap(e=>e.ports.map(p=>p.id)));
      if(!current)throw Error('Chọn thiết bị trước khi thêm cổng.');
      const point={id,xMm:num(form,'x'),yMm:num(form,'y'),...elevation(form)};
      edit({...design,equipment:design.equipment.map(e=>e.id===current?{...e,ports:selectedPort?e.ports.map(p=>p.id===selectedPort.id?point:p):[...e.ports,point]}:e)});select({kind:'port',id});
    }}><label>Thiết bị<select value={current} onChange={e=>{setTarget(e.target.value);setPortId('');}} required>{!current&&<option value="">Chọn thiết bị</option>}{design.equipment.map(e=><option key={e.id}>{e.id}</option>)}</select></label>
    <label>Cổng đang sửa<select value={selectedPort?.id??''} onChange={e=>{setTarget(current);setPortId(e.target.value);}}><option value="">Cổng mới</option>{design.equipment.find(eq=>eq.id===current)?.ports.map(p=><option key={p.id}>{p.id}</option>)}</select></label>
    <label>Mã cổng<input name="port" required readOnly={!!selectedPort} defaultValue={selectedPort?.id}/></label><Field name="x" label="X cổng (mm)" number initial={selectedPort?.xMm??0}/><Field name="y" label="Y cổng (mm)" number initial={selectedPort?.yMm??0}/>
    <Field name="z" label="Z cổng (mm, nếu biết)" number required={false} initial={selectedPort?.zMm??undefined}/></AddForm></div></div>
    <div className="dw-tags">{design.equipment.map(eq=><div key={eq.id}><button onClick={()=>{setTarget(eq.id);select({kind:'equipment',id:eq.id});}}>{eq.id}</button>
    {eq.ports.map(p=><button key={p.id} onClick={()=>{setTarget(eq.id);setPortId(p.id);select({kind:'port',id:p.id});}}>{p.id} · {p.xMm}, {p.yMm}{p.zMm!=null&&', '+p.zMm} mm</button>)}</div>)}</div>
  </section>;
}

export const routeNumbers = [
  ['baseLengthM','Chiều dài cơ sở (m)'],['returnLengthM','Chiều dài hồi (m)'],['referenceGeometryMm','Chiều dài hình học cơ sở (mm)'],
  ['tailMm','Đuôi cáp (mm)'],['currentA','Dòng điện có dấu (A)'],['temperatureC','Nhiệt độ dây (°C)'],
  ['conductorMilliohmPerM','Điện trở dây (mΩ/m)'],['fixedMilliohm','Điện trở cố định (mΩ)'],
] as const;
export function RouteEditor({design,edit,route,onChoose}:{route?:Route;onChoose:(id:string)=>void}&FormProps){
  const [creating,setCreating]=useState(false);
  const chosen=creating?undefined:route;
  const ports=design.equipment.flatMap(e=>e.ports);
  const [error,setError]=useState('');
  return <section className="dw-editor"><div className="dw-row"><h3>Thông số tuyến cáp</h3><button className="button" onClick={()=>{setCreating(!creating);setError('');}}>{creating?'Quay lại tuyến':'Tuyến mới'}</button></div>
    <form className="dw-fields" key={JSON.stringify(chosen??null)} onSubmit={event=>{
      const form=entry(event);try {
        const id=val(form,'id');if(!chosen)unique(id,design.routes.map(r=>r.id));
        const from=val(form,'fromPortId'),to=val(form,'toPortId');
        const ef=val(form,'expectedFromPortId'),et=val(form,'expectedToPortId');
        const endpoints=[ef,et].map(id=>ports.find(p=>p.id===id));
        if(endpoints.some(p=>!p))throw Error('Cần chọn hai cổng thiết kế.');
        const points=chosen?.points??endpoints.map(p=>({xMm:p!.xMm,yMm:p!.yMm,...(p!.zMm!=null?{zMm:p!.zMm}:{})}));
        const numbers = Object.fromEntries(routeNumbers.map(([key])=>[key,num(form,key)])) as Pick<Route,typeof routeNumbers[number][0]>;
        const reference = val(form,'referenceTemperatureC'), coefficient=val(form,'temperatureCoefficientPerK');
        const intent = val(form,'dimensionIntent');
        const allowed = val(form,'allowedA');
        const documentId = val(form,'ampacityDocument'), edition = val(form,'ampacityEdition');
        const locator = val(form,'ampacityLocator'), installationConditions = val(form,'installationConditions');
        const hasAmpacity = [allowed,documentId,edition,locator,installationConditions].some(Boolean);
        const exclusion = val(form,'ampacityExclusion');
        if (hasAmpacity && exclusion) throw Error('Chọn một phạm vi cho tuyến. Xóa lý do loại trừ để dùng căn cứ dòng cho phép.');
        if (hasAmpacity && (!(Number(allowed)>0) || !documentId || !edition || !locator || !installationConditions))
          throw Error('Để so dòng cho phép, nhập giới hạn dương, tài liệu, phiên bản, vị trí tra và điều kiện lắp đặt.');
        const next:Route={...chosen,...numbers,id,fromPortId:from,toPortId:to,expectedFromPortId:ef,expectedToPortId:et,points,source:val(form,'source'),boundary:val(form,'boundary'),
          ...(intent==='xy'||intent==='xyz'?{dimensionIntent:intent}:{}),
          referenceTemperatureC:reference ? Number(reference) : (chosen?.referenceTemperatureC ?? numbers.temperatureC),
          temperatureCoefficientPerK:coefficient ? Number(coefficient) : null,
          ampacityExclusion:exclusion||null,
          ampacityProfile:hasAmpacity?{allowedA:Number(allowed),documentId,edition,locator,installationConditions}:null};
        edit({...design,routes:chosen?design.routes.map(r=>r.id===id?next:r):[...design.routes,next]});onChoose(id);setCreating(false);setError('');
      }catch(reason){setError(String(reason));}
    }}>
      <label>Mã tuyến<input name="id" required defaultValue={chosen?.id} readOnly={!!chosen}/></label>
      <label>Cơ sở hình học<select name="dimensionIntent" defaultValue={chosen?.dimensionIntent??''}>
        {!chosen?.dimensionIntent&&<option value="">Theo dữ liệu tọa độ của tuyến</option>}
        <option value="xyz">Không gian XYZ · cần cao độ các điểm và cổng</option>
        <option value="xy">Mặt bằng XY · chỉ có tọa độ ngang</option>
      </select></label>
      {([['expectedFromPortId','Cổng đi thiết kế'],['expectedToPortId','Cổng đến thiết kế'],['fromPortId','Cổng đi thực tế'],['toPortId','Cổng đến thực tế']] as const).map(([key,label])=><label key={key}>{label}
        <select name={key} defaultValue={chosen?.[key]??''} required={key.startsWith('expected')}><option value="">Chưa đấu nối</option>{ports.map(p=><option key={p.id}>{p.id}</option>)}</select></label>)}
      {routeNumbers.map(([key,label])=><Field key={key} name={key} label={label} number initial={chosen?.[key]}/>)}
      <small>Dòng dương theo chiều cổng đi → cổng đến. Nhập dòng âm cho chiều ngược.</small>
      <label>Nhiệt độ tham chiếu của điện trở (°C)<input type="number" step="any" name="referenceTemperatureC" placeholder="Mặc định bằng nhiệt độ dây" defaultValue={chosen?.referenceTemperatureC??undefined}/></label>
      <Field name="temperatureCoefficientPerK" label="Hệ số nhiệt điện trở (1/K)" number required={false} initial={chosen?.temperatureCoefficientPerK??undefined}/>
      <Field name="boundary" label="Ranh giới đo điện" initial={chosen?.boundary}/>
      <Field name="source" label="Nguồn thông số cáp" initial={chosen?.source}/>
      <details open={!!(chosen?.ampacityProfile||chosen?.ampacityExclusion)}><summary>Căn cứ dòng cho phép</summary><div className="dw-fields">
        <Field name="allowedA" label="Dòng cho phép (A)" number required={false} initial={chosen?.ampacityProfile?.allowedA}/>
        <Field name="ampacityDocument" label="Tài liệu giới hạn dòng" required={false} initial={chosen?.ampacityProfile?.documentId}/>
        <Field name="ampacityEdition" label="Phiên bản tài liệu" required={false} initial={chosen?.ampacityProfile?.edition}/>
        <Field name="ampacityLocator" label="Vị trí tra giới hạn" required={false} initial={chosen?.ampacityProfile?.locator}/>
        <Field name="installationConditions" label="Điều kiện lắp đặt áp dụng" required={false} initial={chosen?.ampacityProfile?.installationConditions}/>
        <Field name="ampacityExclusion" label="Lý do ngoài phạm vi (chỉ khi hồ sơ loại trừ phép kiểm này)" required={false} initial={chosen?.ampacityExclusion??undefined}/>
      </div></details>
      <button className="button" type="submit">{chosen?'Áp dụng thông số tuyến':'Thêm tuyến'}</button>
      {error&&<span role="alert">{error}</span>}
    </form>
  </section>;
}
export function PointsEditor({design,edit,route,selectedIndex,locate}:{route:Route;selectedIndex?:number;locate:(index:number)=>void}&FormProps){
  function modify(points:Route['points']){edit({...design,routes:design.routes.map(r=>r.id===route.id?{...r,points}:r)});}
  const index=selectedIndex!==undefined && selectedIndex<route.points.length ? selectedIndex : undefined;
  const segment=Math.min(index??route.points.length-2,route.points.length-2);
  function insertPoint() {
    const a=route.points[segment], b=route.points[segment+1];
    if (!a || !b) return;
    const midpoint={xMm:(a.xMm+b.xMm)/2, yMm:(a.yMm+b.yMm)/2,
      ...(a.zMm!=null&&b.zMm!=null?{zMm:(a.zMm+b.zMm)/2}:{})};
    modify([...route.points.slice(0,segment+1),midpoint,...route.points.slice(segment+1)]);
    locate(segment+1);
  }
  return <div className="dw-editor"><h3>Điểm neo · {route.id}</h3><div className="dw-points">{route.points.map((p,i)=><form data-selected={index===i} key={i+'-'+JSON.stringify(p)} onSubmit={event=>{
    const data=entry(event); modify(route.points.map((point,n)=>n===i?{...point,xMm:num(data,'x'),yMm:num(data,'y'),...elevation(data)}:point));
  }}><strong><button type="button" aria-pressed={index===i} aria-label={'Định vị điểm neo P'+i} onClick={()=>locate(i)}>P{i}</button></strong><Field name="x" label={'X P'+i+' (mm)'} number initial={p.xMm}/><Field name="y" label={'Y P'+i+' (mm)'} number initial={p.yMm}/>
    <Field name="z" label={'Z P'+i+' (mm)'} number required={false} initial={p.zMm??undefined}/><button className="button" type="submit">Đặt P{i}</button></form>)}</div>
    {route.points.length>=2&&<button className="button" onClick={insertPoint} title={'Chèn tại trung điểm P'+segment+'–P'+(segment+1)}><Plus size={13}/>Chèn điểm neo</button>}
    {index!==undefined&&index>0&&index<route.points.length-1&&<button className="button" onClick={()=>{
      modify(route.points.filter((_,i)=>i!==index));locate(index-1);
    }}>Gỡ điểm P{index} khỏi bản nháp</button>}
  </div>;
}
