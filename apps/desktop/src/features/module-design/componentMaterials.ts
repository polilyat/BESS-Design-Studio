export const materialFamily = (value: string) => /^(?:chưa xác nhận|không áp dụng|—|-)?$/i.test(value.trim()) ? null : value;

// These values describe the named reference grades under the source conditions.
const references = [
  { grade: '6061-T6', pattern: /\b6061[- ]T6\b/i, publisher: 'Kaiser Aluminum', standard: 'UNS A96061',
    url: 'https://online.kaiseraluminum.com/depot/PublicProductInformation/Document/1015/Kaiser_Aluminum_6061_Sheet_Coil_and_Plate.pdf',
    basis: 'Tấm và cuộn · 20 °C', properties: [['Khối lượng riêng', '2.700 kg/m³'], ['Dẫn nhiệt', '167 W/(m·K)']] },
  { grade: 'C11000', pattern: /\bC11000\b/i, publisher: 'Copper Development Association', standard: 'UNS C11000',
    url: 'https://alloys.copper.org/alloy/C11000',
    basis: 'Đồng ETP · 20 °C', properties: [['Khối lượng riêng', '8.910 kg/m³'], ['Dẫn nhiệt', '391 W/(m·K)'], ['Mô đun đàn hồi', '117,2 GPa']] },
  { grade: '304 / 1.4301', pattern: /\b(?:AISI\s+304|S30400|1\.4301)\b/i, publisher: 'Outokumpu', standard: 'EN 10088-1',
    url: 'https://otke-cdn.outokumpu.com/-/media/files/products/core/outokumpu-core-range-datasheet.pdf',
    basis: 'Thép không gỉ · 20 °C', properties: [['Khối lượng riêng', '7.900 kg/m³'], ['Dẫn nhiệt', '15 W/(m·K)'], ['Mô đun đàn hồi', '200 GPa']] },
];

export function materialReference(material: string) {
  return references.find(({ pattern }) => pattern.test(material));
}
