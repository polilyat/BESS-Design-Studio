import { useState, type FormEvent } from 'react';
import type { ModuleRequirements } from './contracts';

const defaults: ModuleRequirements = { initialSoc: 0.8, dischargeCurrentA: 2.5, ambientTemperatureC: 25, durationS: 120 };

export function ModuleRequirementsForm({ initial = defaults, pending, propose }: {
  initial?: ModuleRequirements; pending: boolean; propose: (requirements: ModuleRequirements) => void;
}) {
  const [formError, setFormError] = useState('');
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (key: string) => Number(form.get(key));
    const requirements = { initialSoc: field('soc') / 100, dischargeCurrentA: field('current'),
      ambientTemperatureC: field('temperature'), durationS: field('duration') };
    const { initialSoc, dischargeCurrentA, durationS } = requirements;
    if (initialSoc <= 0.2 || dischargeCurrentA <= 0 || initialSoc - dischargeCurrentA * durationS / 18000 < 0.2) {
      setFormError('Cần dòng xả dương và SOC cuối ca từ 20%. Tăng SOC ban đầu hoặc giảm tải hay thời gian.');
      return;
    }
    setFormError('');
    propose(requirements);
  }

  return <form className="module-requirements" onSubmit={submit}>
    <label>SOC ban đầu (%)<input name="soc" type="number" defaultValue={initial.initialSoc * 100} min={20} max={90} step="any" required /></label>
    <label>Dòng xả (A)<input name="current" type="number" defaultValue={initial.dischargeCurrentA} min={0} max={5} step="any" required /></label>
    <label>Nhiệt độ môi trường (°C)<input name="temperature" type="number" defaultValue={initial.ambientTemperatureC} min={15} max={35} step="any" required /></label>
    <label>Thời gian xả (s)<input name="duration" type="number" defaultValue={initial.durationS} min={10} max={1800} step={1} required /></label>
    {formError && <p role="alert" className="module-error">{formError}</p>}
    <button type="submit" className="button primary" disabled={pending}>Tạo đề xuất</button>
  </form>;
}
