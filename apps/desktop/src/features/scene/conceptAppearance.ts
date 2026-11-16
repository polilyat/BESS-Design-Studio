import {
  Box3, BufferGeometry, CanvasTexture, Color, DataTexture, DoubleSide, Float32BufferAttribute, LinearFilter, LinearMipmapLinearFilter,
  Mesh, MeshBasicMaterial, MeshStandardMaterial, PlaneGeometry, RepeatWrapping, RGBAFormat, SRGBColorSpace, TextureLoader,
  UnsignedByteType,
} from 'three';
import palette from '../../../../../simulation/cad/concept-finish.json';
import decalUrl from '../../../../../simulation/cad/concept-decal.png';
import type { CadMesh, Part } from '../../desktop';

type Finish = [string, number, number, string];
const parts = palette.parts as unknown as Record<string, Finish>;
const kinds = palette.kinds as unknown as Record<string, Finish>;
const exteriorPrefix = 'cabinet-exterior-';
const triangularGrilles = new Set(['triangle-mesh', 'perforated-triangles']);
const grilleTextures = new Set(['diamond-mesh', 'horizontal-louvers', ...triangularGrilles]);
const explicitRenderColor = /(?:^|\s)render=(#[\da-f]{6})(?=\s|$)/i;

function finish(part: Part): Finish {
  const material = part.cad?.material ?? '';
  const renderColor = material.match(explicitRenderColor)?.[1];
  if (part.id.startsWith(exteriorPrefix)) {
    const coating = material.replace(explicitRenderColor, '').trimEnd()
      .match(/ (#[\da-f]{6})(?: texture=(diamond-mesh|horizontal-louvers|triangle-mesh|perforated-triangles)| ink=#[\da-f]{6})?$/i);
    if (coating) return [renderColor ?? coating[1], .10, .52,
      coating[2] && part.id.startsWith(exteriorPrefix + 'grille-') ? coating[2] : 'powder'];
  }
  const base = part.cad?.source.startsWith('https://') ? kinds['oem-component']
    : parts[part.id] ?? kinds[part.kind] ?? palette.default as Finish;
  return renderColor ? [renderColor, base[1], base[2], base[3]] : base;
}

export function conceptColor(part: Part) {
  return Number.parseInt(finish(part)[0].slice(1), 16);
}

const grains = new Map<string, DataTexture>();

function grain(pattern: string) {
  const cached = grains.get(pattern);
  if (cached) return cached;
  const grille = grilleTextures.has(pattern);
  const perforated = pattern === 'perforated-triangles';
  const size = perforated ? 256 : grille ? 64 : 32;
  const texels = new Uint8Array(size * size * 4);
  const angle = 2 * Math.PI / size;
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    if (grille) {
      const lines = triangularGrilles.has(pattern) ? [1.5 * x + y, 1.5 * x - y, 2 * y]
        : pattern === 'diamond-mesh' ? [x + y, x - y] : [y];
      const distance = Math.min(...lines.map((line) => Math.abs(4 * line / size - Math.round(4 * line / size))));
      let shade = .18 + .82 * Math.max(0, 1 - (distance / .18) ** 2);
      if (perforated) {
        const rail = Math.max(0, Math.min(1, (.085 - distance) / .035));
        const row = 56 * y / size;
        const column = 60 * x / size + .5 * (Math.floor(row) % 2);
        const center = Math.hypot(column % 1 - .5, row % 1 - .5);
        const hole = Math.max(0, Math.min(1, (.30 - center) / .10));
        const field = .47 - .28 * hole;
        shade = field + (1 - field) * rail;
      }
      const gray = Math.round(255 * shade);
      texels.set([gray, gray, gray, 255], (y * size + x) * 4);
      continue;
    }
    const seed = (x * 374761393 + y * 668265263) >>> 0;
    const fleck = ((Math.imul(seed ^ (seed >>> 13), 1274126177) >>> 20) / 4095) * 2 - 1;
    const relief = pattern === 'brushed' ? .62 * Math.sin(angle * (11 * y + x)) + .18 * fleck
      : pattern === 'powder' ? .6 * fleck + .2 * Math.sin(angle * (5 * x + 7 * y)) : .27 * fleck;
    const gray = Math.round(255 * (.87 + .14 * relief));
    texels.set([gray, gray, gray, 255], (y * size + x) * 4);
  }
  const texture = new DataTexture(texels, size, size, RGBAFormat, UnsignedByteType);
  texture.wrapS = texture.wrapT = RepeatWrapping;
  texture.magFilter = LinearFilter;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.needsUpdate = true;
  grains.set(pattern, texture);
  return texture;
}

export function conceptMaterial(part: Part, geometry: BufferGeometry, surfaceColors?: CadMesh['surfaceColors']) {
  const [color, metalness, roughness, pattern] = finish(part);
  const indices = geometry.getIndex();
  if (surfaceColors?.length && indices) {
    const colors = new Float32BufferAttribute(new Float32Array(geometry.getAttribute('position').count * 3), 3);
    const tint = new Color(color);
    for (let vertex = 0; vertex < colors.count; vertex++) colors.setXYZ(vertex, tint.r, tint.g, tint.b);
    for (const { start, count, color: value } of surfaceColors) {
      tint.setHex(value);
      for (let index = start; index < start + count; index++) colors.setXYZ(indices.getX(index), tint.r, tint.g, tint.b);
    }
    geometry.setAttribute('color', colors);
    return new MeshStandardMaterial({ side: DoubleSide, metalness, roughness, vertexColors: true });
  }
  const triangle = triangularGrilles.has(pattern);
  if (triangle || !geometry.hasAttribute('uv')) {
    if (triangle) geometry.computeBoundingBox();
    const bounds = triangle ? geometry.boundingBox : null;
    const pos = geometry.getAttribute('position');
    const normal = geometry.getAttribute('normal');
    const uv = new Float32Array(pos.count * 2);
    for (let i = 0; i < pos.count; i++) {
      const nx = Math.abs(normal.getX(i)), ny = Math.abs(normal.getY(i)), nz = Math.abs(normal.getZ(i));
      const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
      if (bounds) {
        const unitX = (x - bounds.min.x) / (bounds.max.x - bounds.min.x || 1);
        const unitY = (y - bounds.min.y) / (bounds.max.y - bounds.min.y || 1);
        const unitZ = (bounds.max.z - z) / (bounds.max.z - bounds.min.z || 1);
        const [u, v] = nx >= ny && nx >= nz ? [unitZ, unitY] : nz >= ny ? [unitX, unitY] : [unitX, unitZ];
        uv[2 * i] = u;
        uv[2 * i + 1] = v * 7 / 8;
        continue;
      }
      const worldX = x + part.position[0], worldY = y + part.position[1], worldZ = z + part.position[2];
      const [u, v] = nx >= ny && nx >= nz ? [-worldZ, worldY] : nz >= ny ? [worldX, worldY] : [worldX, -worldZ];
      uv[2 * i] = 4 * u;
      uv[2 * i + 1] = 4 * v;
    }
    geometry.setAttribute('uv', new Float32BufferAttribute(uv, 2));
  }
  const texture = grain(pattern);
  const grille = grilleTextures.has(pattern);
  return new MeshStandardMaterial({ color, side: DoubleSide, metalness, roughness: grille ? roughness : roughness / .87,
    map: grille ? texture : null, roughnessMap: grille ? null : texture, bumpMap: texture,
    bumpScale: pattern === 'satin' ? .00025 : .00055 });
}

let wordmark: ReturnType<TextureLoader['load']> | undefined;
const wordmarkListeners = new Set<() => void>();

function addExteriorBadge(part: Part, plate: Mesh, bounds: Box3) {
  const width = bounds.max.x - bounds.min.x;
  const height = bounds.max.y - bounds.min.y;
  if (width <= 0 || height <= 0 || !part.label.trim()) return;
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = Math.round(Math.min(512, Math.max(32, 512 * height / width)));
  const context = canvas.getContext('2d');
  if (!context) return;
  const color = conceptColor(part);
  const luminance = .21 * (color >> 16) + .72 * ((color >> 8) & 255) + .07 * (color & 255);
  const ink = part.cad?.material.match(/\bink=(#[\da-f]{6})\b/i)?.[1];
  context.fillStyle = ink ?? (luminance >= 160 ? '#202020' : '#ffffff');
  context.font = `600 ${.74 * canvas.height}px sans-serif`;
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(part.label, canvas.width / 2, canvas.height / 2, .84 * canvas.width);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  const material = new MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false });
  material.addEventListener('dispose', () => texture.dispose());
  const badge = new Mesh(new PlaneGeometry(width, height), material);
  badge.position.set((bounds.min.x + bounds.max.x) / 2, (bounds.min.y + bounds.max.y) / 2, bounds.max.z + .00015);
  plate.add(badge);
}

export function addConceptDecal(part: Part, door: Mesh<BufferGeometry, MeshStandardMaterial>, refresh: () => void) {
  const spec = palette.decal;
  const badge = part.id.startsWith(exteriorPrefix + 'badge-');
  if (!badge && (part.id !== spec.doorId || part.kind !== 'enclosure-door' || part.cad?.source.startsWith('https://'))) return;
  door.geometry.computeBoundingBox();
  const bounds = door.geometry.boundingBox;
  if (!bounds || bounds.isEmpty()) return;
  if (badge) return addExteriorBadge(part, door, bounds);
  if (!wordmark) {
    wordmark = new TextureLoader().load(decalUrl, () => {
      wordmarkListeners.forEach((listener) => listener());
      wordmarkListeners.clear();
    }, undefined, () => wordmarkListeners.clear());
    wordmark.colorSpace = SRGBColorSpace;
  }
  // The renderer draws on demand. Trigger a frame only while this door remains mounted.
  if (!wordmark.image) {
    const imageReady = () => { if (door.parent) refresh(); };
    wordmarkListeners.add(imageReady);
    door.geometry.addEventListener('dispose', () => { wordmarkListeners.delete(imageReady); });
  }
  const partWidth = bounds.max.x - bounds.min.x, partHeight = bounds.max.y - bounds.min.y;
  const width = Math.min(spec.maxWidth, spec.widthRatio * partWidth);
  const decal = new Mesh(new PlaneGeometry(width, width * spec.heightRatio),
    new MeshBasicMaterial({ map: wordmark, polygonOffset: true, polygonOffsetFactor: -1 }));
  decal.position.set((bounds.min.x + bounds.max.x) / 2, (bounds.min.y + bounds.max.y) / 2 + partHeight * spec.verticalOffset,
    bounds.max.z + spec.surfaceGap);
  door.add(decal);
}
