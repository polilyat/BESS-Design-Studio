import type { CaseId, StudyData } from './studyTypes';

export function thermalSample(data: StudyData, caseId: CaseId, frameIndex: number, cellIndex: number) {
  if (!Number.isFinite(data.frameSeconds[frameIndex])) return null;
  const sample = data.thermalC[caseId][frameIndex]?.[cellIndex];
  return typeof sample === 'number' && Number.isFinite(sample) ? sample : null;
}

export function cellsOnSlice(data: StudyData) {
  return data.cellIds.flatMap((id, index) => {
    const center = data.cellCentersMm[index];
    if (!center || center[2] !== data.slice.positionMm) return [];
    return [{ id, index, x: center[0], y: center[1] }];
  });
}

export function frameThermal(data: StudyData, caseId: CaseId, frameIndex: number) {
  const cells = cellsOnSlice(data);
  const samples = cells.flatMap(({ id, index }) => {
    const value = thermalSample(data, caseId, frameIndex, index);
    return value === null ? [] : [{ id, value }];
  });
  const coverage = { sampleCount: samples.length, totalCount: cells.length };
  if (samples.length === 0 || samples.length !== cells.length) {
    return { ...coverage, min: null, max: null, delta: null, coldIds: [], hotIds: [] };
  }

  const values = samples.map(({ value }) => value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  return {
    ...coverage,
    min,
    max,
    delta: max - min,
    coldIds: samples.filter(({ value }) => value === min).map(({ id }) => id).sort(),
    hotIds: samples.filter(({ value }) => value === max).map(({ id }) => id).sort(),
  };
}

export function selectedExtrema(frame: ReturnType<typeof frameThermal>, kind: 'tmax'|'delta') {
  const hot = frame.hotIds.slice(0, 1);
  if (kind === 'tmax') return hot;
  return [...new Set([...hot, ...frame.coldIds.slice(0, 1)])];
}

export function globalThermal(data: StudyData, caseId: CaseId) {
  let peak: { value: number; frameIndex: number; cellIds: string[] } | null = null;
  let spread: { value: number; frameIndex: number; hotIds: string[]; coldIds: string[] } | null = null;
  let completeFrameCount = 0;
  for (const frameIndex of data.frameSeconds.keys()) {
    const { max, delta, hotIds, coldIds } = frameThermal(data, caseId, frameIndex);
    if (max === null || delta === null) continue;
    completeFrameCount++;
    if (!peak || max > peak.value) peak = { value: max, frameIndex, cellIds: hotIds };
    if (!spread || delta > spread.value) spread = { value: delta, frameIndex, hotIds, coldIds };
  }
  return { peak, spread, completeFrameCount };
}

export function thermalCriterion(value: number | null, threshold: number, stale: boolean) {
  if (stale) return 'stale';
  if (value === null) return 'missing';
  return value <= threshold ? 'pass' : 'fail';
}

export const thermalPlot = { width: 320, height: 202 };

export function sliceCamera(cells: ReturnType<typeof cellsOnSlice>) {
  const xs = cells.map(({ x }) => x);
  const ys = cells.map(({ y }) => y);
  const xMin = cells.length ? Math.min(...xs) : 0;
  const xMax = cells.length ? Math.max(...xs) : 0;
  const yMin = cells.length ? Math.min(...ys) : 0;
  const yMax = cells.length ? Math.max(...ys) : 0;
  const targetInterval = (Math.max(xMax - xMin, yMax - yMin) || 100) / 2;
  const magnitude = 10 ** Math.floor(Math.log10(targetInterval));
  const step = ([1, 2, 5, 10].find((factor) => factor * magnitude >= targetInterval) ?? 10) * magnitude;
  const xStart = Math.floor(xMin / step - 0.5);
  const xEnd = Math.ceil(xMax / step + 0.5);
  const yStart = Math.floor(yMin / step - 0.5);
  const yEnd = Math.ceil(yMax / step + 0.5);
  const spanX = (xEnd - xStart) * step;
  const spanY = (yEnd - yStart) * step;
  const scale = Math.min((thermalPlot.width - 78) / spanX, (thermalPlot.height - 46) / spanY);
  const plotWidth = spanX * scale;
  const plotHeight = spanY * scale;
  const left = (thermalPlot.width - plotWidth) / 2 + 8;
  const top = (thermalPlot.height - plotHeight) / 2 - 8;
  const point = (x: number, y: number) => ({
    x: left + (x - xStart * step) * scale,
    y: top + (yEnd * step - y) * scale,
  });
  return {
    left,
    top,
    plotWidth,
    plotHeight,
    point,
    xTicks: Array.from({ length: xEnd - xStart + 1 }, (_, index) => (xStart + index) * step),
    yTicks: Array.from({ length: yEnd - yStart + 1 }, (_, index) => (yStart + index) * step),
  };
}

const scaleColors = [
  [34, 74, 129], [44, 111, 159], [74, 165, 183], [171, 209, 205],
  [248, 211, 134], [238, 155, 79], [217, 88, 68], [158, 46, 68],
];
export const thermalScaleGradient = `linear-gradient(90deg, ${scaleColors.map((rgb) => `rgb(${rgb.join(' ')})`).join(', ')})`;

export function thermalSwatch(value: number, minC: number, maxC: number) {
  const ratio = Math.max(0, Math.min(1, (value - minC) / (maxC - minC)));
  const position = ratio * (scaleColors.length - 1);
  const low = Math.floor(position);
  const high = Math.ceil(position);
  const rgb = scaleColors[low].map((channel, index) => Math.round(channel + (scaleColors[high][index] - channel) * (position - low)));
  const luminance = rgb.map((channel) => {
    const value = channel / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  const brightness = luminance[0] * 0.2126 + luminance[1] * 0.7152 + luminance[2] * 0.0722;
  return { backgroundColor: `rgb(${rgb.join(' ')})`, color: brightness >= 0.179 ? '#000' : '#fff' };
}
