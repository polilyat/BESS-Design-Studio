import { useRef, useState, type FormEvent } from 'react';
import type { DesignBasis, StandardReference } from './contracts';

const sourceKinds = {
  unknown: 'Chưa xác định nguồn',
  synthetic: 'Hồ sơ mẫu / giả định',
  declared: 'Hồ sơ do dự án khai báo',
} satisfies Record<DesignBasis['sourceKind'], string>;

const basisFields = [
  ['site', 'Địa điểm công trình', 1200],
  ['systemKind', 'Loại hệ thống', 120],
  ['operatingMode', 'Chế độ vận hành', 1200],
  ['measurementPoint', 'Điểm đấu nối / đo đếm', 1200],
  ['ownerRequirement', 'Yêu cầu chủ đầu tư', 1200],
  ['ownerRequirementSource', 'Nguồn yêu cầu chủ đầu tư', 1200],
  ['deviceConfiguration', 'Thiết bị và cấu hình', 1200],
  ['deviceSource', 'Nguồn thiết bị / cấu hình', 1200],
  ['operatingBoundaries', 'Giới hạn vận hành, đơn vị và điều kiện', 1200],
] as const;

const referenceFields = [
  ['standardId', 'Mã tiêu chuẩn', 120],
  ['edition', 'Ấn bản', 120],
  ['clause', 'Điều khoản', 120],
  ['source', 'Nguồn và vị trí tra cứu', 1200],
  ['applicabilityNote', 'Lý do và phạm vi áp dụng', 1200],
  ['accountableApprover', 'Người có trách nhiệm duyệt', 120],
  ['declaration', 'Tham chiếu văn bản xác nhận', 1200],
] as const;

const emptyBasis: DesignBasis = {
  sourceKind: 'unknown', site: '', systemKind: '', operatingMode: '', measurementPoint: '',
  ownerRequirement: '', ownerRequirementSource: '', deviceConfiguration: '', deviceSource: '',
  operatingBoundaries: '', standards: [],
};

const emptyReference: StandardReference = {
  standardId: '', edition: '', clause: '', source: '', applicability: 'pending',
  applicabilityNote: '', accountableApprover: '', declaration: '',
};

export function BasisEditor({ basis, apply }: { basis?: DesignBasis | null; apply: (basis: DesignBasis) => void }) {
  return (
    <details className="dw-editor">
      <summary>Cơ sở thiết kế · {basis ? sourceKinds[basis.sourceKind] : 'Chưa khai báo'}</summary>
      <p>Dữ kiện còn thiếu có thể để trống. Ghi mã tài liệu, phiên bản và vị trí tra cứu cho các nguồn đã có.</p>
      <BasisForm key={JSON.stringify(basis ?? null)} basis={basis} apply={apply} />
    </details>
  );
}

function BasisForm({ basis, apply }: { basis?: DesignBasis | null; apply: (basis: DesignBasis) => void }) {
  const [rows, setRows] = useState((basis?.standards ?? []).map((standard, key) => ({ key, standard })));
  const nextKey = useRef(rows.length);
  const [error, setError] = useState('');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const value: DesignBasis = { ...emptyBasis, sourceKind: form.get('sourceKind') as DesignBasis['sourceKind'] };
    for (const [key] of basisFields) value[key] = String(form.get(key) ?? '').trim();
    const used = new Set<string>();
    for (const { key } of rows) {
      const row = { ...emptyReference, applicability: form.get(key + '-applicability') as StandardReference['applicability'] };
      for (const [field] of referenceFields) row[field] = String(form.get(key + '-' + field) ?? '').trim();
      if (!row.standardId) {
        setError('Nhập mã cho từng tiêu chuẩn trong danh mục.');
        return;
      }
      const reference = JSON.stringify([row.standardId, row.edition, row.clause].map(part => part.toLowerCase()));
      if (used.has(reference)) {
        setError('Mỗi mã tiêu chuẩn, ấn bản và điều khoản chỉ được ghi một lần.');
        return;
      }
      used.add(reference);
      value.standards.push(row);
    }
    setError('');
    apply(value);
  }

  return (
    <form onSubmit={submit}>
      <div className="dw-fields">
        <label>Nguồn cơ sở thiết kế
          <select name="sourceKind" defaultValue={basis?.sourceKind ?? 'unknown'}>
            {Object.entries(sourceKinds).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
          </select>
        </label>
        {basisFields.map(([key, label, maxLength]) => (
          <label key={key}>{label}<textarea name={key} rows={2} maxLength={maxLength} defaultValue={basis?.[key]} /></label>
        ))}
      </div>
      <h4>Tiêu chuẩn theo công trình</h4>
      <p>Ghi phạm vi do bộ môn xác định cùng tham chiếu văn bản của người có thẩm quyền.</p>
      {rows.map(({ key, standard }, index) => (
        <fieldset className="dw-editor" key={key}>
          <legend>{standard.standardId || 'Mục tiêu chuẩn ' + (index + 1)}</legend>
          <div className="dw-fields">
            {referenceFields.map(([field, label, maxLength]) => (
              <label key={field}>{label}
                <input name={key + '-' + field} defaultValue={standard[field]} maxLength={maxLength} required={field === 'standardId'} />
              </label>
            ))}
            <label>Phạm vi áp dụng
              <select name={key + '-applicability'} defaultValue={standard.applicability}>
                <option value="pending">Chưa xác định</option>
                <option value="applies">Áp dụng theo khai báo</option>
                <option value="does-not-apply">Ngoài phạm vi theo khai báo</option>
              </select>
            </label>
            <button type="button" className="button" onClick={() => setRows(rows => rows.filter(row => row.key !== key))}>Bỏ mục {index + 1}</button>
          </div>
        </fieldset>
      ))}
      {error && <p role="alert">{error}</p>}
      <div className="dw-fields">
        <button type="button" className="button" disabled={rows.length >= 128} onClick={() => {
          const key = nextKey.current++;
          setRows(rows => [...rows, { key, standard: emptyReference }]);
        }}>Thêm tiêu chuẩn</button>
        <button className="button">Áp dụng cơ sở thiết kế</button>
      </div>
    </form>
  );
}
