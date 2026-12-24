import { useRef, useState, type FormEvent } from 'react';
import type { DesignBasis } from './contracts';
import { basisFields, emptyReference, readBasisForm, referenceFields } from './basisForm';

const sourceKinds = {
  unknown: 'Chưa xác định nguồn',
  synthetic: 'Hồ sơ mẫu / giả định',
  declared: 'Hồ sơ do dự án khai báo',
} satisfies Record<DesignBasis['sourceKind'], string>;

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
    const result = readBasisForm(new FormData(event.currentTarget), rows.map(({ key }) => key));
    if ('error' in result) {
      setError(result.error);
      return;
    }
    setError('');
    apply(result.value);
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
