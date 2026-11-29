import type { SignalKey, StudyData } from './studyTypes';

export const electricalSignals = [
  { key: 'currentA', symbol: 'I', label: 'Dòng điện', unit: 'A' },
  { key: 'sourceV', symbol: 'U', label: 'Điện áp nguồn', unit: 'V' },
  { key: 'dropV', symbol: 'ΔV', label: 'Sụt áp', unit: 'V' },
  { key: 'lossW', symbol: 'Pₗₒₛₛ', label: 'Tổn hao', unit: 'W' },
] as const satisfies ReadonlyArray<{ key: SignalKey; symbol: string; label: string; unit: string }>;

export type ElectricalSignal = typeof electricalSignals[number];
export type TimeWindow = { start: number; end: number };
type ElectricalResult = StudyData['electrical'];
type Point = { second: number; value: number };

export function electricalValue(result: ElectricalResult, key: SignalKey, frame: number) {
  if ((key === 'dropV' || key === 'lossW') && !Number.isFinite(result.currentA[frame])) {
    return null;
  }
  const value = result[key][frame];
  return Number.isFinite(value) ? value : null;
}

export function electricalSeries(
  result: ElectricalResult,
  frames: readonly number[],
  key: SignalKey,
) {
  const segments: Point[][] = [];
  const samples: Point[] = [];
  let segment: Point[] | undefined;
  let min = 0;
  let max = 0;
  frames.forEach((second, frame) => {
    const value = electricalValue(result, key, frame);
    if (value == null) {
      segment = undefined;
      return;
    }
    if (!segment) {
      segment = [];
      segments.push(segment);
    }
    const point = { second, value };
    segment.push(point);
    samples.push(point);
    min = Math.min(min, value);
    max = Math.max(max, value);
  });
  return { segments, samples, min, max: min === max ? 1 : max };
}

export function zoomTime(bounds: TimeWindow, center: number): TimeWindow {
  const span = (bounds.end - bounds.start) / 2;
  const start = Math.min(Math.max(center - span / 2, bounds.start), bounds.end - span);
  return { start, end: start + span };
}

export function nearestElectricalFrame(frames: readonly number[], time: number, window: TimeWindow) {
  let nearest: number | undefined;
  let distance = Infinity;
  frames.forEach((second, index) => {
    if (second < window.start || second > window.end) return;
    const candidate = Math.abs(second - time);
    if (candidate < distance) {
      nearest = index;
      distance = candidate;
    }
  });
  return nearest;
}
