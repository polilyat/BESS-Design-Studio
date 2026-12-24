import { useState } from 'react';
import inventory from '../../../../../specs/002-bess-commercial/screen-inventory.csv?raw';

const destinations={
  projects:'Danh sách dự án',recovery:'Sao lưu và phục hồi hồ sơ kỹ thuật',survey:'Khảo sát',cad:'Bố trí CAD',sld:'Sơ đồ SLD',cables:'Bảng cáp',equipment:'Thiết bị',
  conditions:'Điều kiện',checks:'Kiểm tra',review:'Phê duyệt và bàn giao',electrical:'Kết quả điện',
  thermal:'Kết quả nhiệt',twin:'Digital twin',sources:'Kho tri thức',jobs:'Job mô phỏng',chat:'Chat dự án',
} as const;
export type CatalogDestination=keyof typeof destinations;

// Each entry is a navigable operation in the project workspace. Specialized operations
// with only a related screen stay explicitly partial.
const links:Partial<Record<string,[CatalogDestination,boolean]>>={};
function register(target:CatalogDestination,exact:boolean,ids:string){
  for(const id of ids.split(' '))links[id]=[target,exact];
}
register('projects',true,'UI-04');
register('survey',false,'OP-06');
register('sld',true,'E09 E02');
register('sld',false,'ST-03');
register('cables',true,'E10 E11 E12 ST-04');
register('cables',false,'E06 E15 E32 UI-09 UI-14 UI-19 UI-20');
register('checks',true,'E14 ST-06');
register('checks',false,'E16 E17 E18 E37 RG-21 UI-24 ST-05 UI-08');
register('cad',true,'E27 ST-07');
register('cad',false,'E03 E04 E05 E08 E21 E22 E23 E24 E38 E39 ST-01 ST-02 ST-08');
register('equipment',false,'E01 KG-10');
register('conditions',false,'RG-01 RG-25 WF-11 WF-28');
register('recovery',false,'OP-07');
register('review',false,'E29 WF-04 WF-33 OP-05 OP-09');
register('electrical',false,'E20');
register('thermal',false,'WF-39');
register('jobs',false,'E33 E34 E35 E36 WF-03 WF-12 WF-16 OP-10');
register('twin',false,'E30 WF-19 KG-06');
register('sources',false,'E19 ST-09 ST-12 WF-18 WF-32 CH-04 KG-13 KG-14 RG-09 RG-11 RG-13');
register('chat',true,'CH-01');
register('chat',false,'UI-12');

function parseCsv(text:string){
  const rows:string[][]=[];
  let row:string[]=[],field='',quoted=false;
  for(let i=0;i<text.length;i++){
    const c=text[i];
    if(c==='"'){
      if(quoted&&text[i+1]==='"'){field+='"';i++;}else quoted=!quoted;
    }else if(c===','&&!quoted){row.push(field);field='';}
    else if(c==='\n'&&!quoted){row.push(field.replace(/\r$/,''));rows.push(row);row=[];field='';}
    else field+=c;
  }
  if(field||row.length){row.push(field);rows.push(row);}
  return rows.slice(1);
}
const screens=parseCsv(inventory).map(row=>({id:row[0],group:row[1],feature:row[2],title:row[3],action:row[5],condition:row[4],route:links[row[0]]}));
const normalize=(value:string)=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[đĐ]/g,'d').toLowerCase();

export function WorkspaceCatalog({onJump,locked,personal}:{personal:boolean;onJump:(route:CatalogDestination)=>void;locked:boolean}){
  const [search,setSearch]=useState(''),[scope,setScope]=useState('available');
  const query=normalize(search.trim());
  const projectScreens=personal?screens:screens.map(row=>row.route?.[0]==='recovery'?{...row,route:undefined}:row);
  const rows=projectScreens.filter(row=>(scope==='all'||!!row.route)&&(!query||normalize([row.id,row.group,row.feature,row.title,row.action].join(' ')).includes(query)));
  return <details className="dw-catalog"><summary>Danh mục nghiệp vụ</summary>
    <div className="dw-catalog-body"><div className="dw-fields">
      <label>Tìm nghiệp vụ<input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Mã màn, tên hoặc thao tác"/></label>
      <label>Phạm vi danh mục<select value={scope} onChange={e=>setScope(e.target.value)}><option value="available">Có đường mở trong dự án</option><option value="all">Toàn bộ 224 mục</option></select></label>
    </div><p role="status">{rows.length} / {screens.length} mục · workspace thiết kế</p>
    <div className="dw-catalog-list">{rows.map(r=><div key={r.id}><span><b>{r.id}</b> {r.title}<small>{r.action} · {r.group}</small></span>
      {r.route?<button className="button" disabled={locked} onClick={event=>{
        const menu=event.currentTarget.closest('details');if(menu)menu.open=false;
        onJump(r.route![0]);
      }}>{r.route[1]?'Mở':'Mở nghiệp vụ liên quan'} · {destinations[r.route[0]]}</button>
        :<small>Chưa có đường mở trong workspace này</small>}</div>)}</div></div>
  </details>;
}
