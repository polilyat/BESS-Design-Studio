import { Cable, ChevronDown, CircuitBoard, ExternalLink, ListTree, Maximize2, ZoomIn } from 'lucide-react';
import { useId, useMemo, useState } from 'react';
import type { KeyboardEvent, MouseEvent } from 'react';
import {
  electricalSeries,
  electricalSignals,
  electricalValue,
  nearestElectricalFrame,
  zoomTime,
} from './electricalSeries';
import type { ElectricalSignal, TimeWindow } from './electricalSeries';
import type { CaseId, SignalKey, StudyData, StudySelection } from './studyTypes';
import './electricalStudy.css';

type ElectricalStudyProps = {
  data: StudyData;
  frameIndex: number;
  onFrame: (frameIndex: number) => void;
  selection: StudySelection;
  onSelect: (selection: StudySelection) => void;
  onOpenCable: (routeId: string) => void;
  stale: boolean;
  caseId: CaseId;
};

const exactNumber = new Intl.NumberFormat('vi-VN', { useGrouping: false, maximumSignificantDigits: 21 });
const axisNumber = new Intl.NumberFormat('vi-VN', { maximumSignificantDigits: 4 });
const chartHeight = 40;
const plotPaddingY = 4;

function ElectricalPlot({
  signal, series, value, second, window, selected, keysHint, onPick, onKey,
}: {
  signal: ElectricalSignal;
  series: ReturnType<typeof electricalSeries>;
  value: number | null;
  second: number;
  window: TimeWindow;
  selected: boolean;
  keysHint: string;
  onPick: (event: MouseEvent<HTMLButtonElement>) => void;
  onKey: (event: KeyboardEvent<HTMLButtonElement>) => void;
}) {
  const duration = window.end - window.start;
  const x = (time: number) => duration ? 100 * (time - window.start) / duration : 50;
  const y = (sample: number) =>
    chartHeight - plotPaddingY - (chartHeight - 2 * plotPaddingY) * (sample - series.min) / (series.max - series.min);
  const cursorX = x(second);

  return (
    <div className="study-electric-plot-row" data-signal={signal.key} data-selected={selected}>
      <div className="study-electric-plot-label">
        <strong>{signal.symbol} <small>{signal.unit}</small></strong>
        <span>{signal.label}</span>
      </div>
      <div className="study-electric-plot-axis" aria-hidden="true">
        <span>{axisNumber.format(series.max)}</span>
        <span>{axisNumber.format(series.min)}</span>
      </div>
      <button
        type="button"
        className="study-electric-plot"
        aria-pressed={selected}
        aria-label={`Đồ thị ${signal.label}, ${exactNumber.format(second)} s, ${value == null ? 'thiếu mẫu' : `${exactNumber.format(value)} ${signal.unit}`}`}
        aria-describedby={keysHint}
        onClick={onPick}
        onKeyDown={onKey}
      >
        <svg viewBox={`0 0 100 ${chartHeight}`} preserveAspectRatio="none" aria-hidden="true">
          {[plotPaddingY, chartHeight / 2, chartHeight - plotPaddingY].map(position => (
            <line key={position} className="study-electric-plot-grid" x1="0" y1={position} x2="100" y2={position} />
          ))}
          <line className="study-electric-plot-cursor" x1={cursorX} x2={cursorX} y1="0" y2={chartHeight} />
          {series.segments.map(segment => segment.length > 1 && (
            <polyline
              key={segment[0].second}
              className="study-electric-plot-trace"
              points={segment.map(sample => `${x(sample.second)},${y(sample.value)}`).join(' ')}
            />
          ))}
        </svg>
        <span className="study-electric-plot-marks" aria-hidden="true">
          {series.samples.filter(sample => sample.second >= window.start && sample.second <= window.end).map(sample => (
            <span
              key={sample.second}
              className="study-electric-plot-point"
              data-cursor={sample.second === second}
              style={{ left: `${x(sample.second)}%`, top: `${100 * y(sample.value) / chartHeight}%` }}
            />
          ))}
        </span>
        {value == null && <span className="study-electric-plot-missing" aria-hidden="true">Thiếu mẫu</span>}
      </button>
    </div>
  );
}

export function ElectricalStudy({
  data, frameIndex, onFrame, selection, onSelect, onOpenCable, stale, caseId,
}: ElectricalStudyProps) {
  const { electrical: result, frameSeconds: frames } = data;
  const { routeId, from, to } = result;
  const [zoomWindow, setZoomWindow] = useState<TimeWindow>();
  const keysHint = useId();
  const plots = useMemo(() => electricalSignals.map(signal => ({
    signal,
    series: electricalSeries(result, frames, signal.key),
  })), [result, frames]);
  const activeFrame = Math.max(0, Math.min(frameIndex, frames.length - 1));
  const second = frames[activeFrame] ?? 0;
  const bounds = { start: frames[0] ?? 0, end: frames.at(-1) ?? 0 };
  const window = zoomWindow
    && (second < zoomWindow.start || second > zoomWindow.end
      ? zoomTime(bounds, second)
      : zoomWindow) || bounds;
  const canZoom = bounds.end > bounds.start;
  const routeSelected = selection?.caseId === caseId && selection.ids[0] === routeId;
  const signalSelected = routeSelected && selection?.kind === 'signal' ? selection.signal : undefined;
  const terminalSelected = routeSelected && selection?.kind === 'route' ? selection.ids[1] : undefined;
  const routeOnlySelected = routeSelected && !signalSelected && !terminalSelected;

  function pickRoute(terminal?: string) {
    onSelect({ kind: 'route', ids: terminal ? [routeId, terminal] : [routeId], caseId });
  }

  function pickSignal(signal: SignalKey) {
    onSelect({ kind: 'signal', ids: [routeId], caseId, signal });
  }

  function pickFrame(index: number) {
    const time = frames[index];
    if (time === undefined) return;
    if (zoomWindow && (time < window.start || time > window.end)) setZoomWindow(zoomTime(bounds, time));
    onFrame(index);
  }

  function pickPlot(event: MouseEvent<HTMLButtonElement>, signal: SignalKey) {
    pickSignal(signal);
    if (event.detail === 0) return;
    const plot = event.currentTarget.getBoundingClientRect();
    const time = window.start + (window.end - window.start) * (event.clientX - plot.left) / plot.width;
    const frame = nearestElectricalFrame(frames, time, window);
    if (frame !== undefined) pickFrame(frame);
  }

  function moveCursor(event: KeyboardEvent<HTMLButtonElement>, signal: SignalKey) {
    let frame: number;
    switch (event.key) {
      case 'ArrowLeft': frame = Math.max(0, activeFrame - 1); break;
      case 'ArrowRight': frame = Math.min(frames.length - 1, activeFrame + 1); break;
      case 'Home': frame = 0; break;
      case 'End': frame = frames.length - 1; break;
      default: return;
    }
    event.preventDefault();
    pickSignal(signal);
    pickFrame(frame);
  }

  return (
    <section
      className="study-electrical"
      aria-label="Kết quả điện"
      onKeyDown={event => {
        if (event.key === 'Escape' && routeSelected) {
          event.stopPropagation();
          onSelect(null);
        }
      }}
    >
      <details className="study-electric-tree" open>
        <summary><ListTree size={15} aria-hidden="true" /> Thiết bị và tín hiệu <ChevronDown size={14} aria-hidden="true" /></summary>
        <div className="study-electric-tree-terminals">
          {[from, to].map((terminal, index) => (
            <button
              key={index}
              type="button"
              title={terminal}
              aria-pressed={terminalSelected === terminal}
              onClick={() => pickRoute(terminal)}
            >
              <CircuitBoard size={13} aria-hidden="true" />
              <span>{terminal}</span>
            </button>
          ))}
        </div>
        <details className="study-electric-tree-branch" open>
          <summary><Cable size={14} aria-hidden="true" /> <span>Tuyến {routeId}</span> <ChevronDown size={14} aria-hidden="true" /></summary>
          <button type="button" aria-pressed={routeOnlySelected} onClick={() => pickRoute()}>
            <span className="study-electric-tree-symbol">DC</span> <span>Chọn tuyến</span>
          </button>
          {electricalSignals.map(signal => (
            <button
              key={signal.key}
              type="button"
              data-signal={signal.key}
              aria-pressed={signalSelected === signal.key}
              onClick={() => pickSignal(signal.key)}
            >
              <span className="study-electric-tree-symbol">{signal.symbol}</span>
              <span>{signal.label}</span>
            </button>
          ))}
        </details>
      </details>

      <div className="study-electric-view">
        <section className="study-electric-schematic" aria-label="Sơ đồ một sợi">
          <header className="study-electric-section-heading">
            <h3>Sơ đồ một sợi</h3>
            <button type="button" className="study-electric-control" onClick={() => onOpenCable(routeId)}>
              Mở Bảng cáp <ExternalLink size={13} aria-hidden="true" />
            </button>
          </header>
          <div className="study-electric-sld" data-selected={routeSelected}>
            <button type="button" className="study-electric-terminal" aria-pressed={terminalSelected === from} onClick={() => pickRoute(from)}>
              <span>Đầu tuyến</span><strong>{from}</strong>
            </button>
            <div className="study-electric-sld-connection">
              <button
                type="button"
                className="study-electric-sld-route"
                aria-pressed={routeOnlySelected}
                aria-label={`Chọn tuyến ${routeId}`}
                onClick={() => pickRoute()}
              >{routeId}</button>
            </div>
            <button type="button" className="study-electric-terminal" aria-pressed={terminalSelected === to} onClick={() => pickRoute(to)}>
              <span>Cuối tuyến</span><strong>{to}</strong>
            </button>
          </div>
        </section>

        <section className="study-electric-waveform">
          <header className="study-electric-section-heading">
            <h3>Tín hiệu theo thời gian</h3>
            <button
              type="button"
              className="study-electric-control"
              aria-label={zoomWindow ? 'Hiện toàn khoảng thời gian' : 'Phóng to thời gian 2×'}
              disabled={!canZoom}
              onClick={() => setZoomWindow(zoomWindow ? undefined : zoomTime(bounds, second))}
            >
              {zoomWindow ? <Maximize2 size={14} aria-hidden="true" /> : <ZoomIn size={14} aria-hidden="true" />}
              {zoomWindow ? 'Toàn khoảng' : 'Phóng 2×'}
            </button>
          </header>
          <span className="study-electric-sr" id={keysHint}>
            Dùng phím mũi tên trái và phải để đổi mẫu, Home và End để về đầu hoặc cuối ca, Escape để bỏ chọn tín hiệu.
          </span>

          {frames.length > 0 ? (
            <>
              <div className="study-electric-plots">
                {plots.map(({ signal, series }) => (
                  <ElectricalPlot
                    key={signal.key}
                    signal={signal}
                    series={series}
                    window={window}
                    second={second}
                    value={electricalValue(result, signal.key, activeFrame)}
                    selected={signalSelected === signal.key}
                    keysHint={keysHint}
                    onPick={event => pickPlot(event, signal.key)}
                    onKey={event => moveCursor(event, signal.key)}
                  />
                ))}
                <div className="study-electric-time-axis" aria-label="Trục thời gian">
                  <span>{axisNumber.format(window.start)} s</span>
                  {window.start !== window.end && <span>{axisNumber.format(window.end)} s</span>}
                </div>
              </div>
              <table className="study-electric-values">
                <caption>
                  Mẫu tại <strong>{exactNumber.format(second)} s</strong>
                  {stale && <span className="study-electric-stale">· Kết quả thuộc phiên bản cũ</span>}
                </caption>
                <thead>
                  <tr><th scope="col">Tín hiệu</th><th scope="col">Đơn vị</th><th scope="col">Giá trị</th></tr>
                </thead>
                <tbody>
                  {electricalSignals.map(signal => {
                    const value = electricalValue(result, signal.key, activeFrame);
                    const selected = signalSelected === signal.key;
                    return (
                      <tr key={signal.key} data-signal={signal.key} data-selected={selected} onClick={() => pickSignal(signal.key)}>
                        <th scope="row">
                          <button type="button" aria-pressed={selected}>
                            <span className="study-electric-table-mark" aria-hidden="true" />
                            {signal.label}
                          </button>
                        </th>
                        <td>{signal.unit}</td>
                        <td>{value == null ? <span className="study-electric-missing">Thiếu mẫu</span> : exactNumber.format(value)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </>
          ) : <p className="study-electric-empty">Chưa có mẫu theo thời gian.</p>}
        </section>
      </div>
    </section>
  );
}
