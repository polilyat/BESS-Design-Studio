import type { OemBasis } from './contracts';

export const oemTextFields = [
  ['documentId', 'Mã tài liệu OEM', 120],
  ['edition', 'Ấn bản OEM', 120],
  ['sourceLocator', 'Nguồn và vị trí tra cứu', 1200],
  ['usePermission', 'Căn cứ quyền sử dụng', 1200],
  ['operatingConditions', 'Cấu hình thiết bị và điều kiện vận hành', 1200],
  ['measurementBoundary', 'Đối tượng, vị trí và ranh giới đo', 1200],
  ['measurementSource', 'Nguồn số đo đối chiếu', 1200],
  ['instrumentation', 'Thiết bị đo, đặt đầu dò và hiệu chuẩn', 1200],
  ['measurementUnits', 'Đơn vị nguồn và quy đổi', 120],
  ['toleranceSource', 'Biên bản chốt dung sai trước khi so', 1200],
  ['independentReviewer', 'Người kiểm độc lập dự kiến', 120],
] as const;

export const oemToleranceFields = [
  ['maxTmaxErrorK', 'Dung sai sai lệch Tmax (K)'],
  ['maxSpreadErrorK', 'Dung sai sai lệch ΔT (K)'],
] as const;

export function readOemBasisForm(form: FormData): OemBasis {
  const text = (key: string) => String(form.get(key) ?? '').trim();
  const terms = Object.fromEntries(oemTextFields.map(([key]) => [key, text(key)])) as
    Pick<OemBasis, (typeof oemTextFields)[number][0]>;
  const tolerance = (key: string) => {
    const number = text(key);
    if (!number) return null;
    const value = Number(number);
    if (!Number.isFinite(value) || value < 0) throw new Error('Nhập dung sai không âm hoặc để trống.');
    return value;
  };
  return { ...terms, required: form.get('required') === 'on',
    maxTmaxErrorK: tolerance('maxTmaxErrorK'), maxSpreadErrorK: tolerance('maxSpreadErrorK') };
}
