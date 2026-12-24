import { useEffect, useRef, useState, type Ref } from 'react';
import type { CadClearance, CadGeometry, CadPlaced } from './contracts';
import { problem } from './transport';
import { sectionFaces } from './cadSections';
import './cad-inspection.css';

type Props = {
  geometry: CadGeometry; selectionId?: string; onSelect: (id: string) => void;
  detailsRef?: Ref<HTMLDetailsElement>;
  measure?: (firstId: string, secondId: string) => Promise<CadClearance>;
};
type XY = [number, number];
type CutAxis = 'z' | 'y' | 'x';
const sectionAxes = {z:['X','Y'],y:['X','Z'],x:['Y','Z']} as const;
const format = new Intl.NumberFormat('vi-VN', {maximumFractionDigits: 3});
const pts = (polygon: XY[]) => polygon.map(point => point.join(',')).join(' ');
function projection(x: number, y: number, z: number): XY {
  return [(x - y) * Math.sqrt(3) / 2, (x + y) / 2 - z];
}

function explodedShape(part: CadPlaced, offset: number) {
  const z = part.worldOriginMm[2] + offset;
  const topZ = z + (part.sizeMm?.[2] ?? 0);
  const base = part.outlineMm.map(([x, y]) => projection(x, y, z));
  const top = part.outlineMm.map(([x, y]): XY => projection(x, y, topZ));
  const sides: XY[][] = [];
  part.outlineMm.forEach(([x, y], i, outline) => {
    const j = (i + 1) % outline.length;
    if ((outline[j][1] - y) > (outline[j][0] - x)) sides.push([base[i], base[j], top[j], top[i]]);
  });
  return {part, top, sides, contact:false, depth: part.outlineMm.reduce((sum, p) => sum + p[0] + p[1], 0) / top.length + z};
}

export function CadInspection({geometry, selectionId, onSelect, measure, detailsRef}: Props) {
  const parts = geometry.instances.filter(i => i.kind === 'part' && i.sizeMm);
  const [mode, setMode] = useState<'section' | 'explode'>('section');
  const [axis,setAxis] = useState<CutAxis>('z');
  const [cuts,setCuts] = useState(()=>{
    const firstPart = parts[0];
    const corners = firstPart?.outlineMm ?? [];
    const middle = (n:0|1) => corners.length ? corners.reduce((total,p)=>total+p[n],0)/corners.length : 0;
    return {z:String(firstPart?.worldOriginMm[2]??0), y:String(middle(1)), x:String(middle(0))};
  });
  const cut=cuts[axis];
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
  const sections = flat && validCut ? sectionFaces(ordered,axis,Number(cut)) : [];
  const byId = new Map(ordered.map(p=>[p.id,p]));
  const shapes = flat ? sections.map(face=>({part:byId.get(face.id)!,sides:[] as XY[][],
    top:face.polygon.map(([u,v]):XY=>[u,-v]),contact:face.contact})) :
    validSpacing ? ordered.map((part,i)=>explodedShape(part,i*Number(spacing))).sort((a,b)=>a.depth-b.depth) : [];
  const selectedFace = sections.find(face=>face.id===selectionId);
  const bounds = selectedFace && [0,1].map(n=>{
    const values=selectedFace.polygon.map(p=>p[n]);
    return [Math.min(...values),Math.max(...values)];
  });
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
      <button className="button" aria-pressed={flat} onClick={() => setMode('section')}>Mặt cắt</button>
      <button className="button" aria-pressed={!flat} onClick={() => setMode('explode')}>Tách cụm 3D</button>
    </nav>
    <div className="dw-fields">{flat
      ? <><label>Mặt phẳng cắt<select aria-label="Mặt phẳng cắt" value={axis} onChange={e=>setAxis(e.target.value as CutAxis)}>
          <option value="z">Ngang XY</option><option value="y">Đứng XZ</option><option value="x">Đứng YZ</option></select></label>
        <label>{axis==='z'?'Cao độ cắt (mm)':'Tọa độ cắt '+axis.toUpperCase()+' (mm)'}<input type="number" step="any" value={cut}
          onChange={e=>setCuts({...cuts,[axis]:e.target.value})}/></label></>
      : <label>Bước tách hiển thị (mm)<input type="number" min="0" step="any" value={spacing} onChange={e => setSpacing(e.target.value)}/></label>}
      <span>{flat ? shapes.length + ' cấu kiện giao mặt cắt' : 'Tách dọc trục Z theo thứ tự cao độ · tọa độ lắp giữ nguyên'}</span>
    </div>
    {points.length ? <svg className="cad-inspection-view" aria-label={flat ? 'Mặt cắt cấu kiện CAD' : 'Hình chiếu 3D tách cụm'} viewBox={[Math.min(...xs) - pad, Math.min(...ys) - pad, width + 2 * pad, height + 2 * pad].join(' ')}>
      {shapes.map(({part, sides, top,contact}) => <g role="button" tabIndex={0} key={part.id} data-contact={contact||undefined}
        aria-label={'Chọn cấu kiện ' + part.id} aria-pressed={selectionId === part.id}
        onClick={() => onSelect(part.id)} onKeyDown={e => { if (['Enter', ' '].includes(e.key)) {e.preventDefault(); onSelect(part.id);} }}>
        <title>{part.label} · {part.id}</title>
        {sides.map((face, i) => <polygon className="cad-side" key={i} points={pts(face)}/>)}
        {top.length===1 ? <circle className="cad-contact" cx={top[0][0]} cy={top[0][1]} r={pad/20}/> :
         top.length===2 ? <polyline className="cad-contact" points={pts(top)}/> : <polygon className="cad-top" points={pts(top)}/>}
      </g>)}
    </svg> : <p>{(flat ? validCut : validSpacing) ? 'Mặt phẳng này không giao cấu kiện.' : 'Nhập kích thước hợp lệ để xem hình.'}</p>}
    {selectedFace&&bounds&&<output aria-label="Tọa độ cấu kiện trên mặt cắt" className="cad-section-reading">
      <b>{selectedFace.id}</b> · {sectionAxes[axis].map((name,i)=>name+' '+format.format(bounds[i][0])+' … '+format.format(bounds[i][1])+' mm').join(' · ')}
      {selectedFace.contact&&' · Tiếp xúc biên'}
    </output>}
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
