import { useEffect, useRef, useState, type Ref } from 'react';
import type { CadClearance, CadGeometry, CadPlaced } from './contracts';
import { problem } from './transport';
import './cad-inspection.css';

type Props = {
  geometry: CadGeometry; selectionId?: string; onSelect: (id: string) => void;
  detailsRef?: Ref<HTMLDetailsElement>;
  measure?: (firstId: string, secondId: string) => Promise<CadClearance>;
};
type XY = [number, number];
const format = new Intl.NumberFormat('vi-VN', {maximumFractionDigits: 3});
const pts = (polygon: XY[]) => polygon.map(point => point.join(',')).join(' ');
function projection(x: number, y: number, z: number): XY {
  return [(x - y) * Math.sqrt(3) / 2, (x + y) / 2 - z];
}

function shape(part: CadPlaced, offset: number, flat: boolean) {
  const z = part.worldOriginMm[2] + offset;
  const topZ = z + (part.sizeMm?.[2] ?? 0);
  const base = part.outlineMm.map(([x, y]) => projection(x, y, z));
  const top = part.outlineMm.map(([x, y]): XY => flat ? [x, -y] : projection(x, y, topZ));
  const sides: XY[][] = [];
  if (!flat) {
    part.outlineMm.forEach(([x, y], i, outline) => {
      const j = (i + 1) % outline.length;
      if ((outline[j][1] - y) > (outline[j][0] - x)) sides.push([base[i], base[j], top[j], top[i]]);
    });
  }
  return {part, top, sides, depth: part.outlineMm.reduce((sum, p) => sum + p[0] + p[1], 0) / top.length + z};
}

export function CadInspection({geometry, selectionId, onSelect, measure, detailsRef}: Props) {
  const parts = geometry.instances.filter(i => i.kind === 'part' && i.sizeMm);
  const [mode, setMode] = useState<'section' | 'explode'>('section');
  const [cut, setCut] = useState(String(parts[0]?.worldOriginMm[2] ?? 0));
  const [spacing, setSpacing] = useState('150');
  const [first, setFirst] = useState(parts[0]?.id ?? '');
  const [second, setSecond] = useState(parts[1]?.id ?? '');
  const [reading, setReading] = useState<CadClearance>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef(0);
  useEffect(() => () => { request.current++; }, []);
  const selectPair = (id: string, setter: (s: string) => void) => {
    request.current++; setReading(undefined); setError(''); setBusy(false); setter(id);
  };
  if (!parts.length) return null;
  const flat = mode === 'section';
  const ordered = [...parts].sort((a, b) => a.worldOriginMm[2] - b.worldOriginMm[2] || a.id.localeCompare(b.id));
  const validCut = cut.trim() !== '' && Number.isFinite(Number(cut));
  const validSpacing = spacing.trim() !== '' && Number.isFinite(Number(spacing)) && Number(spacing) >= 0;
  const shapes = ordered.flatMap((part, i) => {
    const z = part.worldOriginMm[2];
    if (flat && (!validCut || Number(cut) < z || Number(cut) > z + part.sizeMm![2])) return [];
    if (!flat && !validSpacing) return [];
    return [shape(part, flat ? 0 : i * Number(spacing), flat)];
  }).sort((a, b) => a.depth - b.depth);
  const points = shapes.flatMap(s => [...s.top, ...s.sides.flat()]);
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const width = Math.max(...xs) - Math.min(...xs), height = Math.max(...ys) - Math.min(...ys);
  const pad = Math.max(width, height, 1) * .08;
  async function read() {
    if (!measure || first === second || !first || !second) return;
    const id = ++request.current;
    setBusy(true); setError(''); setReading(undefined);
    try { const value = await measure(first, second); if (id === request.current) setReading(value); }
    catch (failure) { if (id === request.current) setError(problem(failure)); }
    finally { if (id === request.current) setBusy(false); }
  }
  return <details ref={detailsRef} className="dw-editor cad-inspection">
    <summary>Kiểm tra hình học CAD</summary>
    <nav aria-label="Chế độ kiểm tra CAD">
      <button className="button" aria-pressed={flat} onClick={() => setMode('section')}>Mặt cắt ngang</button>
      <button className="button" aria-pressed={!flat} onClick={() => setMode('explode')}>Tách cụm 3D</button>
    </nav>
    <div className="dw-fields">{flat
      ? <label>Cao độ cắt (mm)<input type="number" step="any" value={cut} onChange={e => setCut(e.target.value)}/></label>
      : <label>Bước tách hiển thị (mm)<input type="number" min="0" step="any" value={spacing} onChange={e => setSpacing(e.target.value)}/></label>}
      <span>{flat ? shapes.length + ' cấu kiện giao mặt cắt' : 'Tách dọc trục Z theo thứ tự cao độ · tọa độ lắp giữ nguyên'}</span>
    </div>
    {points.length ? <svg className="cad-inspection-view" aria-label={flat ? 'Mặt cắt cấu kiện CAD' : 'Hình chiếu 3D tách cụm'} viewBox={[Math.min(...xs) - pad, Math.min(...ys) - pad, width + 2 * pad, height + 2 * pad].join(' ')}>
      {shapes.map(({part, sides, top}) => <g role="button" tabIndex={0} key={part.id}
        aria-label={'Chọn cấu kiện ' + part.id} aria-pressed={selectionId === part.id}
        onClick={() => onSelect(part.id)} onKeyDown={e => { if (['Enter', ' '].includes(e.key)) {e.preventDefault(); onSelect(part.id);} }}>
        <title>{part.label} · {part.id}</title>
        {sides.map((face, i) => <polygon className="cad-side" key={i} points={pts(face)}/>)}
        <polygon className="cad-top" points={pts(top)}/>
      </g>)}
    </svg> : <p>{(flat ? validCut : validSpacing) ? 'Mặt phẳng này không giao cấu kiện.' : 'Nhập kích thước hợp lệ để xem hình.'}</p>}
    {parts.length > 1 && <div className="cad-measure">
      <div className="dw-fields">
        {([['Cấu kiện A', first, setFirst], ['Cấu kiện B', second, setSecond]] as const).map(([label, value, setter]) =>
          <label key={label}>{label}<select value={value} onChange={e => selectPair(e.target.value, setter)}>
            {parts.map(p => <option key={p.id} value={p.id}>{p.id}</option>)}
          </select></label>)}
        <button className="button" disabled={!measure || busy || !first || !second || first === second}
          onClick={() => void read()}>Đo khoảng hở</button>
      </div>
      {!measure && <p>Lưu phiên bản để đo khoảng hở giữa hai cấu kiện.</p>}
      {error && <p role="alert">{error}</p>}
      {measure && reading && <output><b>{format.format(reading.distanceMm)} mm</b> · {reading.clash ? 'Giao thể tích' : reading.distanceMm === 0 ? 'Tiếp xúc' : 'Khoảng cách ngắn nhất giữa hai bề mặt'}
        <small>XY {format.format(reading.horizontalMm)} mm · Z {format.format(reading.verticalMm)} mm · CAD {reading.cadRevision}</small>
      </output>}
    </div>}
  </details>;
}
