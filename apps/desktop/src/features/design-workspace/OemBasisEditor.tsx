import { useState, type FormEvent } from 'react';
import type { OemBasis } from './contracts';
import { oemTextFields, oemToleranceFields, readOemBasisForm } from './oemBasisForm';

export function OemBasisEditor({ basis, apply }: { basis?: OemBasis | null; apply: (basis: OemBasis) => void }) {
  const [error, setError] = useState('');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      apply(readOemBasisForm(new FormData(event.currentTarget)));
      setError('');
    } catch (reason) {
      setError(String(reason));
    }
  }

  return <details className="dw-editor">
    <summary>Đối chiếu OEM · {basis?.required ? 'Bắt buộc cho ca tính' : 'Không yêu cầu cho ca tính'}</summary>
    <p>Ghi khai báo cho đúng ca tính. Đối chiếu OEM cần biên bản xác nhận độc lập.</p>
    <form key={JSON.stringify(basis ?? null)} className="dw-fields" onSubmit={submit}>
      <label className="dw-check"><input type="checkbox" name="required" defaultChecked={basis?.required} />Yêu cầu đối chiếu OEM</label>
      {oemTextFields.map(([key, label, maxLength]) => <label key={key}>{label}
        <textarea name={key} rows={2} maxLength={maxLength} defaultValue={basis?.[key]} />
      </label>)}
      {oemToleranceFields.map(([key, label]) => <label key={key}>{label}
        <input type="number" name={key} min="0" step="any" defaultValue={basis?.[key] ?? ''} />
      </label>)}
      {error && <p role="alert">{error}</p>}
      <button className="button">Áp dụng cơ sở OEM</button>
    </form>
  </details>;
}
