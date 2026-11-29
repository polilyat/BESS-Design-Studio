import type { Snapshot } from '../contracts';
import type { Reading } from './contracts';

export function downloadJSON(name:string, data:unknown) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  const link=document.createElement('a');
  link.href=url;link.download=name;document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}

export function modelObjects(snapshot:Snapshot) {
  const {cells,routes,equipment,cadModel}=snapshot.design;
  return [...new Set([...cells,...routes,...equipment,...equipment.flatMap(e=>e.ports),...(cadModel?.instances??[])].map(x=>x.id))];
}

export function readingText(reading:Reading|undefined,unit:string) {
  return reading?.value!=null ? reading.value+' '+unit+(reading.quality==='suspect'?' · cần kiểm tra':'') : 'Thiếu mẫu';
}
