import { Color, DoubleSide, MeshStandardMaterial } from 'three';
import type { Part } from '../../desktop';

export function assemblyMaterial(part: Part, fallback: number) {
  const material = (part.cad?.material ?? '').normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
  const kind = part.kind.toLowerCase();
  const [color, metalness, roughness] = kind === 'cell' ? [0x527893, 0.45, 0.35]
    : kind === 'bmu-cover' ? [0xc7c8bc, 0.34, 0.52]
    : /^pack-\d+-dc-positive$/.test(part.id) ? [0xde702c, 0.10, 0.45]
    : /^pack-\d+-dc-negative$/.test(part.id) ? [0x283039, 0.10, 0.52]
    : part.id.endsWith('-lid-front-skirt') ? [0x546674, 0.44, 0.44]
    : /dong|copper/.test(material) || /busbar/.test(kind) ? [0xcd8d55, 0.77, 0.31]
    : /fr.?4|pcb/.test(material) || /bms|bmu/.test(kind) ? [0x197957, 0.07, 0.48]
    : /gioang|cao su|rubber|epdm/.test(material) || /seal|gasket/.test(kind) ? [0x33425a, 0.01, 0.85]
    : /cach dien|poly|silicone|mica/.test(material) || /insulat/.test(kind) ? [0xb18655, 0.03, 0.69]
    : /nhom|alumin/.test(material) || /fastener|hinge/.test(kind) ? [0xabb5c4, 0.58, 0.34]
    : /powder|son/.test(material) || /panel|lid/.test(kind) ? [0x8295aa, 0.18, 0.57]
    : /steel|thep/.test(material) ? [0x92a2b3, 0.55, 0.43]
    : [fallback, 0.12, 0.64];
  return new MeshStandardMaterial({ color, roughness, metalness, side: DoubleSide });
}

export function assemblyTemperature(value: number, low: number, high: number) {
  const fraction = Math.max(0, Math.min(1, (value - low) / Math.max(0.1, high - low)));
  return new Color().setHSL(0.64 * (1 - fraction), 0.85, 0.54);
}
