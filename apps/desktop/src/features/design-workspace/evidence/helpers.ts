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

// The core accepts offset ISO timestamps with up to six fractional digits.
function instantKey(stamp:string) {
  const match=stamp.match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/);
  if(!match||match[1].startsWith('0000-'))return null;
  // Validate the written calendar fields before converting the offset to UTC.
  const localClock=new Date(match[1]+'Z');
  if(!Number.isFinite(localClock.getTime())||localClock.toISOString().slice(0,19)!==match[1])return null;
  const milliseconds=Date.parse(stamp);
  const utcYear=new Date(milliseconds).getUTCFullYear();
  if(!Number.isFinite(utcYear)||utcYear<1||utcYear>9999)return null;
  const fraction=(match[2]??'').padEnd(6,'0');
  return BigInt(milliseconds)*1000n+BigInt(fraction.slice(3));
}

export function replayFrameIndex(frames:ReadonlyArray<{timestamp:string}>, time?:string) {
  if(time===undefined)return frames.length?0:-1;
  const wanted=instantKey(time);
  return wanted===null?-1:frames.findIndex(frame=>instantKey(frame.timestamp)===wanted);
}

export function replayElapsedSeconds(first:string, current:string) {
  const start=instantKey(first), end=instantKey(current);
  if(start===null||end===null)throw Error('Thời điểm replay không hợp lệ.');
  return Number(end-start)/1_000_000;
}
