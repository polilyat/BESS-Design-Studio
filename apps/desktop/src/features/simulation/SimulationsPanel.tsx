import { BatteryCharging, Play, Thermometer, Waves } from 'lucide-react';
import { useEffect, useState } from 'react';
import { errorMessage, request, type SimulationRun, type Solver } from '../../desktop';
import './simulations.css';
import { SimulationResult } from './SimulationResult';

const labs = {
  pybamm: { label: 'PyBaMM', description: 'Điện và nhiệt của một cell · Chen2020', button: 'Chạy PyBaMM', Icon: BatteryCharging },
  openfoam: { label: 'OpenFOAM', description: 'Dòng tầng giữa hai tấm song song · so với nghiệm giải tích', button: 'Chạy OpenFOAM', Icon: Waves },
  simscape: { label: 'Simscape', description: 'MATLAB Windows · dẫn nhiệt giữa ba cell mẫu', button: 'Chạy Simscape', Icon: Thermometer },
} satisfies Record<Solver, { label: string; description: string; button: string; Icon: typeof Waves }>;

export function SimulationsPanel({ target }: { target?: { id: string; sequence: number } }) {
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [starting, setStarting] = useState<Solver | null>(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<Solver>('pybamm');
  const [targetRun, setTargetRun] = useState(target?.id);
  const [exactResult, setExactResult] = useState<SimulationRun>();
  const [loaded, setLoaded] = useState(false);
  const running = runs.some(({ state }) => state === 'running');

  useEffect(() => {
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const list = await request('get_simulations', {});
        if (!disposed) { setRuns(list); setError(''); setLoaded(true); }
      } catch (failure) {
        if (!disposed) setError(errorMessage(failure));
      }
      if (!disposed && (running || starting)) timer = setTimeout(poll, 650);
    }
    void poll();
    return () => { disposed = true; clearTimeout(timer); };
  }, [running, starting, target?.sequence]);

  useEffect(() => {
    setTargetRun(target?.id);
    setExactResult(undefined);
    if (!target?.id) return;
    let alive = true;
    setLoaded(false);
    void request('get_simulation_result', { runId: target.id }).then((result) => {
      if (alive) setExactResult(result);
    }, (failure) => {
      if (alive) setError(errorMessage(failure));
    }).finally(() => { if (alive) setLoaded(true); });
    return () => { alive = false; };
  }, [target]);

  async function start(solver: Solver) {
    if (starting) return;
    setTargetRun(undefined);
    setStarting(solver);
    setSelected(solver);
    setError('');
    try {
      const run = await request('start_simulation', { solver });
      setRuns((previous) => [...previous.filter((item) => item.solver !== solver), run]);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setStarting(null);
    }
  }

  const bySolver = Object.fromEntries(Object.keys(labs).map((key) => [key, runs.filter(({ solver }) => solver === key)
    .reduce<SimulationRun | undefined>((latest, item) => !latest || latest.startedAt < item.startedAt ? item : latest, undefined)])) as Partial<Record<Solver, SimulationRun>>;
  const run = targetRun ? runs.find(({ id }) => id === targetRun) ?? exactResult : bySolver[selected];
  const displayed = run?.solver ?? selected;
  const result = run?.state === 'completed' ? run.result : null;
  return <section className="panel-scroll simulation-panel" aria-label="Các ca mô phỏng">
    <div className="simulation-intro">
      <div><h2>Ca kiểm Solver</h2><p>Fixture tham chiếu độc lập với thiết kế 40HC. Kết quả kiểm chứng số không thay thế số đo độc lập.</p></div>
      <span className="tag demo">PHÒNG THỬ</span>
    </div>
    <div className="simulation-labs">
      {(Object.keys(labs) as Solver[]).map((solver) => {
        const { label, description, button, Icon } = labs[solver];
        const state = bySolver[solver]?.state;
        return <div key={solver} className={'simulation-lab' + (solver === displayed ? ' current' : '')}>
          <button className="simulation-label" type="button" aria-pressed={solver === displayed} onClick={() => { setTargetRun(undefined); setSelected(solver); }}>
            <Icon size={17} /><span><strong>{label}</strong><small>{description}</small></span>
          </button>
          <button className="button" type="button" disabled={!!starting || state === 'running'} onClick={() => { void start(solver); }}>
            <Play size={13} /> {state === 'running' || starting === solver ? 'Đang chạy…' : button}
          </button>
        </div>;
      })}
    </div>
    {error && <p role="alert" className="simulation-message">{error}</p>}
    {(!run || run.state === 'running') && <p role="status" className="simulation-message">
      {!loaded ? 'Đang tải kết quả mô phỏng…' : run ? 'Đang chuẩn bị môi trường hoặc chạy solver. Lần đầu có thể cần tải phụ thuộc.'
        : targetRun ? 'Không tìm thấy lượt chạy ' + targetRun + ' trong dự án.' : 'Chưa có lượt chạy cho ca đang chọn.'}
    </p>}
    {run?.state === 'failed' && <div role="alert" className="simulation-message failed"><strong>Chạy solver thất bại</strong><pre>{run.error}</pre></div>}
    {run?.state === 'completed' && result && <SimulationResult result={result} runId={run.id} revisionId={run.studyRevisionId} inputSha256={run.inputSha256} />}
  </section>;
}
