import type { DesignBasis, StandardReference } from './contracts';

export const basisFields = [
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

export const referenceFields = [
  ['standardId', 'Mã tiêu chuẩn', 120],
  ['edition', 'Ấn bản', 120],
  ['clause', 'Điều khoản', 120],
  ['source', 'Nguồn và vị trí tra cứu', 1200],
  ['applicabilityNote', 'Lý do và phạm vi áp dụng', 1200],
  ['accountableApprover', 'Người có trách nhiệm duyệt', 120],
  ['declaration', 'Tham chiếu văn bản xác nhận', 1200],
] as const;

const emptyBasis: Omit<DesignBasis, 'standards'> = {
  sourceKind: 'unknown', site: '', systemKind: '', operatingMode: '', measurementPoint: '',
  ownerRequirement: '', ownerRequirementSource: '', deviceConfiguration: '', deviceSource: '',
  operatingBoundaries: '',
};

export const emptyReference: StandardReference = {
  standardId: '', edition: '', clause: '', source: '', applicability: 'pending',
  applicabilityNote: '', accountableApprover: '', declaration: '',
};

export function readBasisForm(form: FormData, rowKeys: readonly number[]): { value: DesignBasis } | { error: string } {
  const value: DesignBasis = { ...emptyBasis, sourceKind: form.get('sourceKind') as DesignBasis['sourceKind'], standards: [] };
  for (const [key] of basisFields) value[key] = String(form.get(key) ?? '').trim();
  const used = new Set<string>();
  for (const key of rowKeys) {
    const row = { ...emptyReference, applicability: form.get(key + '-applicability') as StandardReference['applicability'] };
    for (const [field] of referenceFields) row[field] = String(form.get(key + '-' + field) ?? '').trim();
    if (!row.standardId) {
      return { error: 'Nhập mã cho từng tiêu chuẩn trong danh mục.' };
    }
    const reference = JSON.stringify([row.standardId, row.edition, row.clause].map(part => part.toLowerCase()));
    if (used.has(reference)) {
      return { error: 'Mỗi mã tiêu chuẩn, ấn bản và điều khoản chỉ được ghi một lần.' };
    }
    used.add(reference);
    value.standards.push(row);
  }
  return { value };
}
