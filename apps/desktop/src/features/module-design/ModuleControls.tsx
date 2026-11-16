import { useEffect, useState } from 'react';
import { errorMessage, request } from '../../desktop';
import type { ModuleControlArtifacts } from './contracts';

function download(name: string, contents: string) {
  const url = URL.createObjectURL(new Blob([contents], { type: 'text/plain;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ModuleControls({ projectId, workflowId, heatAvailable, concept }: {
  projectId: string; workflowId: string; heatAvailable: boolean; concept?: boolean;
}) {
  const [files, setFiles] = useState<ModuleControlArtifacts>();
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    void request('studio_get_module_controls', { projectId, workflowId }).then((result) => {
      if (active) setFiles(result);
    }, (failure) => { if (active) setError(errorMessage(failure)); });
    return () => { active = false; };
  }, [projectId, workflowId]);
  return <section className="module-card module-results" aria-label="Điều khiển tham chiếu">
    <h3>{concept ? 'Kịch bản BMS/EMS' : 'Điều khiển tham chiếu 2S1P'}</h3>
    {error && <p role="alert">{error}</p>}
    {files && <>
      <div className="module-actions">
        <button className="button" onClick={() => download('StudioReferenceControl.st', files.structuredText)}>Tải Structured Text</button>
        <button className="button" onClick={() => download('studio_reference_control.m', files.matlabFunction)}>Tải hàm MATLAB</button>
        <button className="button" onClick={() => download('module-io.csv', files.ioCsv)}>Tải bảng I/O</button>
        {files.netlist && <button className="button" onClick={() => download('module-netlist-' + workflowId + '.json',
          JSON.stringify(files.netlist, null, 2))}>Tải netlist Simscape</button>}
        {heatAvailable && <button className="button" onClick={async () => {
          try {
            const data = await request('studio_get_module_heat', { projectId, workflowId });
            download('module-heat-' + workflowId + '.json', JSON.stringify(data, null, 2));
          } catch (failure) { setError(errorMessage(failure)); }
        }}>Tải nguồn nhiệt theo cell</button>}
      </div>
      <details><summary>Kịch bản điều khiển</summary>
        <table><thead><tr><th>Kịch bản</th><th>Trạng thái</th><th>Công suất (W)</th></tr></thead>
          <tbody>{files.scenarios.map(({ label, expected }) => <tr key={label}><td>{label}</td>
            <td>{['Chờ', 'Vận hành', 'Lỗi'][expected.State]}</td><td>{expected.PowerCommand}</td></tr>)}</tbody>
        </table>
      </details>
    </>}
  </section>;
}
