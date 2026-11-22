import { number } from '../../desktop';
import type { C1Analysis } from '../../shared/c1Review';

type Thermal = C1Analysis['thermal'];
export type ThermalMetric = 'max' | 'delta';

export function cellName(id: string) {
  return id.replace(/^pouch-/, 'Pouch ');
}

export function ThermalSection({ thermal, metric, choose }: {
  thermal: Thermal; metric: ThermalMetric; choose: (metric: ThermalMetric) => void;
}) {
  const max = metric === 'max';
  const pass = max ? thermal.maxPass : thermal.deltaPass;
  const cells = Object.entries(thermal.temperatureC);
  return <section className="c1-thermal" aria-label="Viewer mặt cắt nhiệt E38">
    <header><div><small>E38 · {thermal.timeS} s</small><h3>Mặt cắt ba cell</h3></div>
      <div className="c1-diagram" aria-label="Đại lượng nhiệt">
        <button aria-pressed={max} onClick={() => choose('max')}>Tmax</button>
        <button aria-pressed={!max} onClick={() => choose('delta')}>ΔT</button>
      </div></header>
    <div className="c1-section-cells" role="list" aria-label="Các cell trong mô phỏng">
      {cells.map(([id, temperature]) => {
        const hot = id === thermal.maxCell;
        const cold = !max && id === thermal.minCell;
        const label = hot ? 'Nóng nhất' : cold ? 'Lạnh nhất' : '';
        return <div role="listitem" key={id} className="c1-section-cell" data-extreme={hot ? 'hot' : cold ? 'cold' : undefined}>
          <small>{cellName(id)}</small><strong>{number(temperature)} °C</strong>
          <span>{label}</span>
        </div>;
      })}
    </div>
    <p aria-live="polite"><strong>{max ? 'Tmax' : 'ΔT'} {number(max ? thermal.tMaxC : thermal.deltaTK)} {max ? '°C' : 'K'}</strong>
      {' · '}{cellName(thermal.maxCell)}{!max && ' ↔ ' + cellName(thermal.minCell)}
      {' · '}Ngưỡng {number(max ? thermal.maxLimitC : thermal.deltaLimitK)} {max ? '°C' : 'K'}
      {' · '}<b className={pass ? 'c1-ok' : 'c1-warn'}>{pass ? 'Đạt' : 'Cảnh báo'}</b></p>
    <details><summary>Nguồn dữ liệu nhiệt</summary><small>{thermal.source}</small></details>
  </section>;
}
