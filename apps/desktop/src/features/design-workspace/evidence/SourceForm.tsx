import { useState, type FormEvent } from 'react';
import type { Snapshot } from '../contracts';
import type { SourceInput, SourceSummary } from './contracts';
import { modelObjects } from './helpers';

export function SourceForm({snapshot,selection,latest,busy,onSave}:{
  snapshot:Snapshot;selection:string[];latest?:SourceSummary;busy:boolean;onSave:(data:SourceInput)=>Promise<void>;
}) {
  const objects=modelObjects(snapshot);
  const [assetIds,setAssetIds]=useState<string[]>(latest?.assetIds??selection.filter(id=>objects.includes(id)));
  const [status,setStatus]=useState<SourceInput['status']>('active');
  async function save(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data=new FormData(e.currentTarget);
    await onSave({
      documentId:String(data.get('documentId')),editionKey:String(data.get('editionKey')),edition:String(data.get('edition')),
      title:String(data.get('title')),publisher:String(data.get('publisher')),locator:String(data.get('locator')),
      sourceSha256:String(data.get('sourceSha256')??'').trim().toLowerCase()||undefined,
      scope:String(data.get('scope')),license:String(data.get('license')),effectiveDate:String(data.get('effectiveDate')),
      replacesVersionId:latest?.versionId??null,status,access:data.get('access')==='engineering'?'engineering':'project',
      exportAllowed:data.has('exportAllowed'),excerpt:String(data.get('excerpt')??'').trim()||null,assetIds,
    });
  }
  const pattern='[A-Za-z0-9][A-Za-z0-9_.\\-]{0,79}';
  return <form className="ev-form" onSubmit={e=>void save(e)} aria-label="Khai báo nguồn">
    <fieldset disabled={busy}>
      <legend>{latest?'Bản thay cho '+latest.versionId:'Tài liệu dự án'}</legend>
      <div className="ev-fields">
        <label>Mã tài liệu<input name="documentId" required pattern={pattern} readOnly={!!latest} defaultValue={latest?.documentId}/></label>
        <label>Mã phiên bản<input name="editionKey" required pattern={pattern}/></label>
        <label>Ấn bản<input name="edition" required maxLength={1200}/></label>
        <label>Ngày hiệu lực<input name="effectiveDate" required type="date" min={latest?.effectiveDate}/></label>
        <label>Tên tài liệu<input name="title" required maxLength={1200} defaultValue={latest?.title}/></label>
        <label>Đơn vị phát hành<input name="publisher" required maxLength={1200} defaultValue={latest?.publisher}/></label>
        <label>Trang / bảng / điều khoản<input name="locator" required maxLength={1200} defaultValue={latest?.locator}/></label>
        <label>SHA-256 tệp nguồn (tùy chọn)<input name="sourceSha256" pattern="[a-fA-F0-9]{64}" maxLength={64}/></label>
        <label>Phạm vi sử dụng<input name="scope" required maxLength={1200} defaultValue={latest?.scope}/></label>
        <label>Quyền hoặc giấy phép<input name="license" required maxLength={1200} defaultValue={latest?.license}/></label>
        <label>Quyền đọc<select name="access" defaultValue={latest?.access??'project'}><option value="project">Thành viên dự án</option><option value="engineering">Nhóm kỹ thuật</option></select></label>
        {latest&&<label>Hiệu lực<select value={status} onChange={e=>setStatus(e.target.value as SourceInput['status'])}><option value="active">Bản thay thế</option><option value="withdrawn">Thu hồi nguồn</option></select></label>}
        <label className="ev-inline"><input type="checkbox" name="exportAllowed" defaultChecked={latest?.exportAllowed??false}/>Cho phép xuất đoạn trích</label>
      </div>
      {!!objects.length&&<label>Đối tượng áp dụng (bỏ trống để áp dụng toàn dự án)
        <select multiple size={Math.min(4,objects.length)} value={assetIds} onChange={e=>setAssetIds(Array.from(e.target.selectedOptions,o=>o.value))}>
          {objects.map(id=><option key={id}>{id}</option>)}
        </select>
      </label>}
      <label>{status==='withdrawn'?'Lý do thu hồi':'Đoạn trích có quyền sử dụng'}
        <textarea name="excerpt" rows={4} required maxLength={24000}/>
      </label>
      <button type="submit" className="button primary">Lưu phiên bản nguồn</button>
    </fieldset>
  </form>;
}
