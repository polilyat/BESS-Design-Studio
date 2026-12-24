import { number, type SolverResult, type SolverSeries } from '../../desktop';
import { ThermalPreview } from './ThermalPreview';
import './simulations.css';

const verification = { pass: 'Đạt kiểm chứng', fail: 'Không đạt kiểm chứng', insufficient: 'Chưa đủ cơ sở' };

function Plot({ series }: { series: SolverSeries }) {
  const [[firstX, firstY]] = series.points;
  let xMin = firstX, xMax = firstX, yMin = firstY, yMax = firstY;
  for (const [x, y] of series.points) {
    xMin = Math.min(xMin, x); xMax = Math.max(xMax, x);
    yMin = Math.min(yMin, y); yMax = Math.max(yMax, y);
  }
  const project = (value: number, min: number, max: number) => max === min ? 0.5 : (value - min) / (max - min);
  const points = series.points.map(([x, y]) => (42 + 263 * project(x, xMin, xMax)) + ',' + (86 - 75 * project(y, yMin, yMax))).join(' ');
  const tick = (value: number) => Number(value.toPrecision(4)).toString();
  const title = series.label + ' (' + series.yUnit + ')';
  return <figure className="simulation-chart">
    <figcaption>{title}</figcaption>
    <svg viewBox="0 0 320 114" role="img" aria-label={title + ' theo ' + series.xUnit}>
      <path className="simulation-axis" d="M42 11V86H305 M42 48H305" />
      <polyline points={points} />
      <text x="38" y="15" textAnchor="end">{tick(yMax)}</text>
      <text x="38" y="89" textAnchor="end">{tick(yMin)}</text>
      <text x="42" y="102">{tick(xMin)}</text>
      <text x="305" y="102" textAnchor="end">{tick(xMax)} {series.xUnit}</text>
    </svg>
  </figure>;
}

export function SimulationResult({ result, runId, revisionId, inputSha256, draftHash, cylindricalCells = false, charts = 'all', statusLabel = 'Đã chạy xong' }: {
  result: SolverResult; runId: string; revisionId: string; inputSha256?: string | null; draftHash?: string | null; cylindricalCells?: boolean;
  charts?: 'all' | 'summary'; statusLabel?: string;
}) {
  const cells = result.thermalCells;
  const cellIds = new Set(cells?.map(({ id }) => id));
  const thermalSeries = result.series.filter((line) => line.points.length > 0 && cellIds.has(line.id) && line.yUnit === '°C');
  const plots = result.series.filter(({ points }) => points.length);
  return <div className="simulation-result" data-testid={'result-' + result.solver}>
    <div className="simulation-result-bar"><span className="tag">{statusLabel}</span><span className="mono">{result.solverVersion} · {result.fixtureId}</span></div>
    {!!cells?.length && !!thermalSeries.length && <ThermalPreview key={runId} cells={cells} series={thermalSeries}
      cylindricalCells={cylindricalCells} title={draftHash ? 'Nhiệt độ từng cell theo thời gian' : undefined} />}
    <dl className="simulation-metrics">
      {result.metrics.map(({ label, value, unit }, i) => <div key={label + i}><dt>{label}</dt><dd>{typeof value === 'number' ? number(value) : value} {unit}</dd></div>)}
    </dl>
    <h3>Kiểm chứng và dữ liệu đối chiếu</h3>
    <ul className="simulation-checks">
      {result.checks.map((check) => <li key={check.id} data-status={check.status}><span className="tag">{verification[check.status]}</span><span><strong>{check.label}</strong><small>{check.detail}</small></span></li>)}
    </ul>
    <div className="simulation-charts">{(charts === 'summary' ? plots.filter(({ id }) => !id.includes('-cell-')).slice(0, 8) : plots)
      .map((series) => <Plot key={series.id} series={series} />)}</div>
    {charts === 'summary' && <details><summary>Chuỗi dữ liệu từng cell</summary>
      <button type="button" className="button" onClick={() => {
        const url = URL.createObjectURL(new Blob([JSON.stringify(plots)], { type: 'application/json' }));
        const link = document.createElement('a');
        link.href = url;
        link.download = runId + '.json';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }}>Tải dữ liệu JSON</button>
    </details>}
    <details><summary>Nguồn và dấu vết lần chạy</summary>
      <dl className="simulation-run-trace">
        <div><dt>Revision lúc chạy</dt><dd><code>{revisionId}</code></dd></div>
        <div><dt>ID lượt chạy</dt><dd><code>{runId}</code></dd></div>
        {inputSha256 && <div><dt>SHA-256 đầu vào:</dt><dd><code>{inputSha256}</code></dd></div>}
        {draftHash && <div><dt>SHA-256 bản nháp</dt><dd><code>{draftHash}</code></dd></div>}
        {result.runtime?.moduleBlock && <div><dt>Khối Battery Builder</dt><dd><code>{result.runtime.moduleBlock}</code></dd></div>}
        {result.runtime?.breakerBlock && <div><dt>Khối Simscape Electrical</dt><dd><code>{result.runtime.breakerBlock}</code></dd></div>}
      </dl>
      <ul>{result.provenance.map(({ title, url }, index) => <li key={url + index}>{title} · <code>{url}</code></li>)}</ul>
    </details>
  </div>;
}
