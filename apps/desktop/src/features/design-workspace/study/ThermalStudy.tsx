import { useMemo, type KeyboardEvent } from 'react';
import type { CaseId, StudyData, StudySelection } from './studyTypes';
import {
  cellsOnSlice, frameThermal, globalThermal, selectedExtrema, sliceCamera, thermalCriterion,
  thermalPlot, thermalSample, thermalScaleGradient, thermalSwatch,
} from './thermalStudyMath';
import './thermalStudy.css';

type ThermalStudyProps = {
  data: StudyData;
  frameIndex: number;
  caseId: CaseId;
  compare: boolean;
  selection: StudySelection;
  onSelect: (value: StudySelection) => void;
  stale: boolean;
};

type SliceCell = ReturnType<typeof cellsOnSlice>[number];
type FrameSummary = ReturnType<typeof frameThermal>;
type CaseSummary = ReturnType<typeof globalThermal>;
type Camera = ReturnType<typeof sliceCamera>;
type Legend = readonly [number, number] | null;

const numberFormat = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 4, useGrouping: false });
const numberText = (value: number) => numberFormat.format(value);
const temperature = (value: number | null) => value === null ? 'Thiếu mẫu' : `${numberText(value)} °C`;
const statusText = { pass: 'Đạt', fail: 'Vượt ngưỡng', missing: 'Thiếu dữ liệu', stale: 'Phiên bản cũ' };
const statusSymbol = { pass: '✓', fail: '!', missing: '–', stale: '–' };

function cellLabel(caseId: CaseId, cellId: string, value: number | null) {
  return `${cellId} · Ca ${caseId} · ${temperature(value)}`;
}

function Slice({ data, displayedCase, cells, camera, frameIndex, selection, onSelect, frame, legend }: {
  data: StudyData; displayedCase: CaseId; cells: SliceCell[]; camera: Camera; frameIndex: number;
  selection: StudySelection; onSelect: ThermalStudyProps['onSelect']; frame: FrameSummary; legend: Legend;
}) {
  const right = camera.left + camera.plotWidth;
  const bottom = camera.top + camera.plotHeight;
  return <div className="thermal-study-plot" aria-label={`Mặt cắt ca ${displayedCase}`} role="group">
    <svg viewBox={`0 0 ${thermalPlot.width} ${thermalPlot.height}`} aria-hidden="true"
      className="thermal-study-grid">
      <rect className="thermal-study-grid-fill" x={camera.left} y={camera.top} width={camera.plotWidth} height={camera.plotHeight}/>
      {camera.xTicks.map((tick) => {
        const { x } = camera.point(tick, 0);
        return <g key={tick}>
          <line x1={x} x2={x} y1={camera.top} y2={bottom + 4}/>
          <text x={x} y={bottom + 16} textAnchor="middle">{numberText(tick)}</text>
        </g>;
      })}
      {camera.yTicks.map((tick) => {
        const { y } = camera.point(0, tick);
        return <g key={tick}>
          <line x1={camera.left - 4} x2={right} y1={y} y2={y}/>
          <text x={camera.left - 8} y={y} dominantBaseline="middle" textAnchor="end">{numberText(tick)}</text>
        </g>;
      })}
      <path className="thermal-study-axes" d={`M ${camera.left} ${camera.top} V ${bottom} H ${right}`}/>
      <text className="thermal-study-axis-label" x={camera.left - 8} y={Math.max(camera.top - 6, 10)} textAnchor="end">Y ↑</text>
      <text className="thermal-study-axis-label" x={right + 9} y={bottom - 4}>X →</text>
    </svg>
    {cells.map(({ id, index, x, y }) => {
      const point = camera.point(x, y);
      const value = thermalSample(data, displayedCase, frameIndex, index);
      const selected = selection?.ids.includes(id) ?? false;
      const hot = id === frame.hotIds[0] && (selection?.kind === 'tmax' || selection?.kind === 'delta');
      const cold = id === frame.coldIds[0] && selection?.kind === 'delta';
      const role = hot && cold ? 'MAX/MIN' : hot ? 'MAX' : cold ? 'MIN' : undefined;
      const label = cellLabel(displayedCase, id, value);
      return <button type="button" className="thermal-study-marker" key={id}
        data-missing={value === null} data-cell-id={id} aria-pressed={selected}
        aria-label={role ? `${label} · ${role}` : label} title={`${label} · X ${numberText(x)}, Y ${numberText(y)} mm`}
        style={{ left: `${100 * point.x / thermalPlot.width}%`, top: `${100 * point.y / thermalPlot.height}%`,
          ...(value !== null && legend ? thermalSwatch(value, ...legend) : {}) }}
        onClick={() => onSelect({ kind: 'cell', ids: [id], caseId: displayedCase })}>
        <span>{id}</span><strong>{value === null ? '–' : numberText(value)}</strong>
        {role && <span className="thermal-study-point-role" aria-hidden="true">{role}</span>}
      </button>;
    })}
    {cells.length === 0 && <p className="thermal-study-no-cells" role="status">Mặt cắt này chưa có tâm cell.</p>}
  </div>;
}

function Metric({ name, unit, value, limit, ids, caseId, selected, kind, stale, onSelect }: {
  name: string; unit: string; value: number | null; limit: number; ids: string[];
  caseId: CaseId; selected: boolean; kind: 'tmax' | 'delta'; stale: boolean; onSelect: ThermalStudyProps['onSelect'];
}) {
  const status = thermalCriterion(value, limit, stale);
  return <button type="button" className="thermal-study-metric" disabled={value === null} data-status={status}
    aria-label={`${name} ca ${caseId}${value === null ? '' : `, ${numberText(value)} ${unit}, ${ids.join(' / ')}`}, ngưỡng ${numberText(limit)} ${unit}, ${statusText[status]}`}
    aria-pressed={selected} onClick={() => onSelect({ kind, caseId, ids })}>
    <span className="thermal-study-metric-name">{name} <span>≤ {numberText(limit)} {unit}</span></span>
    <strong>{value === null ? '–' : `${numberText(value)} ${unit}`}</strong>
    <span className="thermal-study-metric-status"><span aria-hidden="true">{statusSymbol[status]}</span> {statusText[status]}</span>
    {ids.length > 0 && <span className="thermal-study-metric-ids">{ids.join(' / ')}</span>}
  </button>;
}

function EntireCase({ data, summary }: { data: StudyData; summary: CaseSummary }) {
  const { peak, spread, completeFrameCount } = summary;
  const at = (frameIndex: number) => `${numberText(data.frameSeconds[frameIndex])} s`;
  return <div className="thermal-study-run">
    <span className="thermal-study-run-label">{completeFrameCount === data.frameSeconds.length
      ? 'Cực trị toàn ca' : `Cực trị từ ${completeFrameCount}/${data.frameSeconds.length} khung đủ mẫu`}</span>
    {peak && spread ? <div className="thermal-study-run-values">
      <span>Tmax <b>{numberText(peak.value)} °C</b> · {peak.cellIds.join(' / ')} · {at(peak.frameIndex)}</span>
      <span>ΔT lớn nhất <b>{numberText(spread.value)} K</b> · {spread.hotIds.join(', ')} / {spread.coldIds.join(', ')} · {at(spread.frameIndex)}</span>
    </div> : <span>Chưa đủ mẫu để xác định cực trị.</span>}
  </div>;
}

export function ThermalStudy({ data, frameIndex, caseId, compare, selection, onSelect, stale }: ThermalStudyProps) {
  const cells = useMemo(() => cellsOnSlice(data), [data]);
  const camera = useMemo(() => sliceCamera(cells), [cells]);
  const caseSummaries = useMemo(() => ({ A: globalThermal(data, 'A'), B: globalThermal(data, 'B') }), [data]);
  const cases: CaseId[] = compare ? ['A', 'B'] : [caseId];
  const [minC, maxC] = data.slice.legendC;
  const legend: Legend = Number.isFinite(minC) && Number.isFinite(maxC) && maxC > minC ? [minC, maxC] : null;
  const second = data.frameSeconds[frameIndex];
  const timeLabel = Number.isFinite(second) ? `${numberText(second)} s` : 'Chưa có mốc thời gian';
  const isSelected = (currentCase: CaseId, id: string) => selection?.caseId === currentCase && selection.ids.includes(id);
  function clearSelection(event: KeyboardEvent<HTMLElement>) {
    if (event.key === 'Escape' && selection !== null) {
      event.preventDefault();
      event.stopPropagation();
      onSelect(null);
    }
  }

  return <section className="thermal-study" aria-label="Kết quả nhiệt" onKeyDown={clearSelection}>
    <header className="thermal-study-header">
      <div className="thermal-study-heading">
        <h3>Mặt cắt {data.slice.axis.toUpperCase()} = {numberText(data.slice.positionMm)} mm</h3>
        <span>{data.rackId} · Tâm cell · X/Y (mm) · {timeLabel}</span>
      </div>
      <div className="thermal-study-legend" aria-label={legend ? `Thang nhiệt cố định từ ${minC} đến ${maxC} độ C` : 'Thiếu thang nhiệt'}>
        <span>Thang nhiệt cố định (°C)</span>
        {legend ? <>
          <div className="thermal-study-scale" style={{ backgroundImage: thermalScaleGradient }}/>
          <div className="thermal-study-ticks">{Array.from({ length: 5 }, (_, index) => minC + (maxC - minC) * index / 4)
            .map((tick, index) => <span key={index}>{numberText(tick)}</span>)}</div>
        </> : <span>Thiếu thang nhiệt</span>}
      </div>
    </header>
    {stale && <p className="thermal-study-alert" role="status">Kết quả thuộc phiên bản thiết kế hoặc CAD cũ.</p>}
    <div className="thermal-study-cases" data-compare={compare}>
      {cases.map((displayedCase) => {
        const frame = frameThermal(data, displayedCase, frameIndex);
        const selected = selection?.caseId === displayedCase ? selection : null;
        const hasAllSamples = frame.totalCount > 0 && frame.sampleCount === frame.totalCount;
        const hot = selectedExtrema(frame, 'tmax');
        const pair = selectedExtrema(frame, 'delta');
        const ties = [
          frame.hotIds.length > 1 ? `Tmax ${frame.hotIds.join(', ')}` : null,
          frame.coldIds.length > 1 ? `Tmin ${frame.coldIds.join(', ')}` : null,
        ].filter(Boolean);
        return <section key={displayedCase} className="thermal-study-case" data-active={caseId === displayedCase}
          aria-label={`Ca ${displayedCase} tại ${timeLabel}`}>
          <header className="thermal-study-case-header">
            <h4>Ca {displayedCase}</h4>
            <span data-missing={!hasAllSamples}>{frame.sampleCount}/{frame.totalCount} cell có mẫu{hasAllSamples ? '' : ' · Thiếu dữ liệu'}</span>
          </header>
          <Slice data={data} displayedCase={displayedCase} cells={cells} camera={camera} frameIndex={frameIndex}
            selection={selected} onSelect={onSelect} frame={frame} legend={legend}/>
          <div className="thermal-study-metrics" aria-label={`Cực trị tại ${timeLabel}`} role="group">
            <Metric name="Tmax" unit="°C" value={frame.max} limit={data.limits.maxC} ids={hot}
              caseId={displayedCase} selected={selected?.kind === 'tmax'} kind="tmax" stale={stale} onSelect={onSelect}/>
            <Metric name="ΔT" unit="K" value={frame.delta} limit={data.limits.deltaK} ids={pair}
              caseId={displayedCase} selected={selected?.kind === 'delta'} kind="delta" stale={stale} onSelect={onSelect}/>
          </div>
          {ties.length > 0 && <p className="thermal-study-ties">Đồng hạng · {ties.join(' · ')}. Khi định vị, chọn ID đầu theo thứ tự chữ.</p>}
          <EntireCase data={data} summary={caseSummaries[displayedCase]}/>
        </section>;
      })}
    </div>
    {compare && <p className="thermal-study-case-difference">{data.caseDifference}</p>}
    <div className="thermal-study-table-wrap">
      <table className="thermal-study-table">
        <caption>Nhiệt độ theo cell · {timeLabel}</caption>
        <thead><tr><th scope="col">Cell</th><th scope="col">X (mm)</th><th scope="col">Y (mm)</th>
          {cases.map((displayedCase) => <th scope="col" key={displayedCase}>Ca {displayedCase} (°C)</th>)}
        </tr></thead>
        <tbody>{cells.map(({ id, index, x, y }) => <tr key={id} data-selected={cases.some((displayedCase) => isSelected(displayedCase, id))}>
          <th scope="row">{id}</th><td>{numberText(x)}</td><td>{numberText(y)}</td>
          {cases.map((displayedCase) => {
            const value = thermalSample(data, displayedCase, frameIndex, index);
            const label = cellLabel(displayedCase, id, value);
            return <td key={displayedCase}>
              <button type="button" className="thermal-study-table-cell" title={label} aria-label={label}
                aria-pressed={isSelected(displayedCase, id)} data-missing={value === null}
                onClick={() => onSelect({ kind: 'cell', ids: [id], caseId: displayedCase })}>
                {value === null ? 'Thiếu mẫu' : numberText(value)}
              </button>
            </td>;
          })}
        </tr>)}</tbody>
      </table>
    </div>
  </section>;
}
