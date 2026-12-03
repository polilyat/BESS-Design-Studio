import { useEffect,useState } from 'react';
import type { ExportFormat,ExportReceipt,Snapshot } from './contracts';
import { fileHash } from './verifiedExport';
import { LocalRecovery } from './LocalRecovery';

export function DeliveryPanel({snapshot,download,locked,receipt,role,personal,recoveryVisit}:{snapshot:Snapshot;
  download:(format:ExportFormat,sourceRevision:number)=>void;locked:boolean;receipt?:ExportReceipt;role:string;personal:boolean;recoveryVisit:number}){
  const [revision,setRevision]=useState(String(snapshot.revision));
  const [format,setFormat]=useState<ExportFormat>('html');
  const [match,setMatch]=useState('');
  useEffect(()=>setMatch(''),[receipt]);
  const valid=/^\d+$/.test(revision)&&Number.isSafeInteger(Number(revision))&&Number(revision)<=snapshot.revision;
  return <section aria-label="Giao nhận hồ sơ" className="dw-editor">
    <h3>Giao nhận hồ sơ</h3>
    <div className="dw-fields">
      <label>Phiên bản cần xuất<input type="number" min={0} max={snapshot.revision} step={1} value={revision} onChange={e=>setRevision(e.target.value)}/></label>
      <label>Định dạng hồ sơ<select value={format} onChange={e=>setFormat(e.target.value as ExportFormat)}>
        <option value="html">Báo cáo HTML</option><option value="pdf">Báo cáo PDF</option>
        <option value="step">Cụm cơ khí STEP</option><option value="scad">Khối tham số OpenSCAD</option>
        <option value="json">Hồ sơ JSON</option><option value="dxf">Bản vẽ DXF</option><option value="bom-csv">Bảng vật tư CSV</option>
      </select></label>
    </div>
    {!valid&&<p role="alert">Chọn phiên bản từ 0 đến {snapshot.revision}.</p>}
    <button className="button" disabled={locked||!valid} onClick={()=>download(format,Number(revision))}>Xuất phiên bản đã chọn</button>
    {receipt?.projectId===snapshot.projectId&&<div className="dw-delivery-receipt"><strong>{receipt.filename} · R{receipt.revision}</strong>
      <p>{receipt.byteLength.toLocaleString('vi-VN')} byte · SHA-256 <code>{receipt.sha256}</code></p>
      <label>Đối chiếu tệp đã tải<input type="file" onChange={async e=>{
        const file=e.target.files?.[0];if(!file)return;
        try{const ok=file.size===receipt.byteLength&&await fileHash(await file.arrayBuffer())===receipt.sha256;
          setMatch(ok?'Tệp khớp biên nhận.':'Tệp khác biên nhận.');}
        catch{setMatch('Không đọc được tệp cần đối chiếu.');}
      }}/></label>{match&&<p role="status">{match}</p>}
    </div>}
    {personal&&<LocalRecovery visit={recoveryVisit} projectId={snapshot.projectId} revision={snapshot.revision} locked={locked}/>}
    <details><summary>Quyền và chẩn đoán</summary>
      <p>{personal?'Hồ sơ cá nhân trên máy · hai vai ký diễn tập.':'Dự án dùng chung · vai trò '+role+'.'}</p>
      <p>Tệp chẩn đoán chỉ chứa phiên bản, trạng thái kiểm, số lượng và khả năng kết xuất PDF trên máy phục vụ.</p>
      <button className="button" disabled={locked} onClick={()=>download('diagnostic-json',snapshot.revision)}>Tải chẩn đoán đã lọc</button>
    </details>
  </section>;
}
