import { DoorOpen, Fan, Layers, MoveHorizontal, RotateCw } from 'lucide-react';
import type { ConceptMotion } from '../scene';

export type MotionOption = {
  id: string;
  label: string;
  motion: ConceptMotion;
  status: 'pass' | 'fail' | 'unverified';
  note?: string;
  blocked?: boolean;
};

const mechanisms = [
  { kind: 'hinge', label: 'Cửa', icon: DoorOpen },
  { kind: 'slide', label: 'Khay pin', icon: MoveHorizontal },
  { kind: 'explode', label: 'Tháo vỏ và tách cell', icon: Layers },
  { kind: 'spin', label: 'Quạt', icon: Fan },
  { kind: 'screw', label: 'Cơ cấu ren', icon: RotateCw },
] as const;

const statusLabels = {
  pass: 'Kiểm tra chuyển động đạt',
  fail: 'Kiểm tra chuyển động phát hiện lỗi',
  unverified: 'Xem thử chuyển động. Chưa xác minh khoảng hở.',
};

export function ConceptMotionControls({ options, active, playbackLabel, onChoose, onPlayback, onReset }: {
  options: MotionOption[];
  active?: MotionOption;
  playbackLabel: string;
  onChoose: (option: MotionOption) => void;
  onPlayback: () => void;
  onReset: () => void;
}) {
  if (!options.length) return null;
  return <div className="concept-motion-controls" role="group" aria-label="Chuyển động cơ cấu">
    {mechanisms.map(({ kind, label, icon: Icon }) => {
      const choices = options.filter(({ motion }) => motion.kind === kind);
      if (!choices.length) return null;
      const [only] = choices;
      if (choices.length === 1) return <button key={kind} type="button" className="button quiet" title={only.label}
        aria-pressed={active?.id === only.id} onClick={() => onChoose(only)}><Icon size={15} /> {label}</button>;
      return <select key={kind} className="button quiet" aria-label={label}
        value={active && choices.some(({ id }) => active.id === id) ? active.id : ''}
        onChange={(event) => {
          const choice = choices.find(({ id }) => id === event.target.value);
          if (choice) onChoose(choice);
        }}>
        <option disabled value="">{label}</option>
        {choices.map(({ id, label: caption }) => <option key={id} value={id}>{caption}</option>)}
      </select>;
    })}
    {active && <>
      {!active.blocked && <button type="button" className="button quiet" onClick={onPlayback}>{playbackLabel}</button>}
      <button type="button" className="button quiet" onClick={onReset}>Đặt lại tư thế</button>
      <span role="status" className="concept-motion-status" data-status={active.status}>
        {statusLabels[active.status]}{active.note && <> · {active.note}</>}
      </span>
    </>}
  </div>;
}
