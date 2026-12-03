import type { ExportFormat, ExportReceipt, WorkspaceCalls } from './contracts';

const media:Record<ExportFormat,string>={pdf:'application/pdf',html:'text/html;charset=utf-8',json:'application/json',
  'diagnostic-json':'application/json',dxf:'image/vnd.dxf','bom-csv':'text/csv;charset=utf-8',step:'model/step',scad:'text/plain;charset=utf-8'};

export async function fileHash(bytes:ArrayBuffer){
  const digest=await crypto.subtle.digest('SHA-256',bytes);
  return Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');
}

export async function downloadVerifiedExport(file:WorkspaceCalls['export_design_workspace']['result'],
  format:ExportFormat,projectId:string,revision:number):Promise<ExportReceipt>{
  const bytes=file.encoding==='base64'?Uint8Array.from(atob(file.content),ch=>ch.charCodeAt(0)):new TextEncoder().encode(file.content);
  if(file.projectId!==projectId||file.revision!==revision||bytes.length!==file.byteLength||await fileHash(bytes.buffer)!==file.sha256){
    throw Error('Tệp trả về không khớp dự án, phiên bản hoặc SHA-256 của biên nhận. Hãy mở lại bản đã lưu.');
  }
  const url=URL.createObjectURL(new Blob([bytes],{type:media[format]}));
  const link=document.createElement('a');
  link.href=url;link.download=file.filename;document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
  return {projectId,revision,filename:file.filename,byteLength:bytes.length,sha256:file.sha256};
}
