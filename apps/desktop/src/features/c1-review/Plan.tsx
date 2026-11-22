import { useState, type KeyboardEvent } from 'react';
import type { C1Analysis, Box, Point } from '../../shared/c1Review';
import { Assembly } from './Assembly';

const names = { 'rack-05':'Rack 05', 'pcs':'PCS 01', 'module-05':'Module 04' };
export function Plan({ analysis, selected, choose }: { analysis:C1Analysis; selected:string; choose:(id:string)=>void }) {
  const [view,setView]=useState<'xy'|'yz'|'3d'>('xy');
  const section=view==='yz';
  const scale=section?0.107:0.063;
  // The same scale applies to both axes. Both views are orthographic and expressed in millimetres.
  const x=(p:Point)=>section?65+p[1]*scale:130+(p[0]-4000)*scale;
  const y=(p:Point)=>section?306-p[2]*scale:285-p[1]*scale;
  function rectangle(b:Box) {
    const min:Point=[b.x0,b.y0,b.z0],max:Point=[b.x1,b.y1,b.z1];
    return {x:x(min),y:y(max),width:x(max)-x(min),height:y(min)-y(max)};
  }
  const role = (id:string) => ({
    role:'button', tabIndex:0, 'aria-label':id, 'aria-pressed':selected===id,
    onClick:()=>choose(id), onKeyDown:(e:KeyboardEvent)=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose(id);}}
  });
  const routePoints=analysis.route.vertices.map(p=>[x(p),y(p)].join(',')).join(' ');
  return <div><div className="c1-diagram" aria-label="Hình chiếu CAD">
    <button aria-pressed={view==='xy'} onClick={()=>setView('xy')}>Mặt bằng XY</button>
    <button aria-pressed={section} onClick={()=>setView('yz')}>Hình chiếu cạnh YZ</button>
    <button aria-pressed={view==='3d'} onClick={()=>setView('3d')}>Cụm 3D</button></div>
    {view==='3d'?<Assembly analysis={analysis} selected={selected} choose={choose}/>:<svg viewBox="0 0 620 324" className="c1-plan" aria-label={section?'Hình chiếu cạnh YZ':'Mặt bằng XY tại cao độ tuyến'}>
    <defs><pattern id="c1-grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0 H0 V24" className="c1-grid"/></pattern></defs>
    <rect width="620" height="324" fill="url(#c1-grid)"/>
    {analysis.obstacles.map(obstacle=><g key={obstacle.id} {...role(obstacle.id)}><title>{obstacle.label}</title>
      {obstacle.boxes.filter(b=>section||b.z0<=1200&&b.z1>=1200).map((b,i)=><rect key={i} {...rectangle(b)} className={selected===obstacle.id?'c1-obstacle selected':'c1-obstacle'}/>)}</g>)}
    {Object.entries(names).map(([id,label])=>{
      const b=analysis.equipment[id]; if(!b||id==='module-05'&&!section&&id!==selected)return null;
      const rect=rectangle(b);
      return <g key={id} {...role(id)}><rect {...rect} className={'c1-machine'+(selected===id?' selected':'')}/><text x={rect.x+rect.width/2} y={rect.y+(id==='rack-05'&&section?rect.height*0.8:rect.height/2)} textAnchor="middle">{label}</text></g>;
    })}
    <g {...role('dc-route-01')}><polyline points={routePoints} className="c1-line"/>
      <polyline points={routePoints} fill="none" stroke="transparent" strokeWidth="10"><title>dc-route-01</title></polyline></g>
    {Object.entries(analysis.ports).map(([id,p])=><g key={id} {...role(id)}>
      <title>{p.label}</title><circle cx={x(p.point)} cy={y(p.point)} r={selected===id?7:4} className="c1-pin"/>
    </g>)}
    {analysis.conflicts.map(c=><g key={c.objectId} {...role(c.objectId)}>
      <circle cx={x(c.point)} cy={y(c.point)} r={selected===c.objectId?10:7} className="c1-hit"/><title>{c.locator}</title></g>)}
    <text x="14" y="19">{section?'YZ':'XY · z = 1.200 mm'}</text><text x="606" y="316" textAnchor="end">C1 / mm</text>
  </svg>}</div>;
}
