import { useRef, useState } from 'react';
import { entitySelection, errorMessage, request, type Operation, type Selection, type Snapshot } from '../../desktop';
import { ElectricalBom, ElectricalDiagram, ElectricalRules, RouteInspector } from '../electrical';
import type { ModuleState, ModuleWorkflow, SampleEndpointEdit } from './contracts';
import './electrical-sample.css';

export function useElectricalSample({ projectId, workflow, editable, openDiagram, save }: {
  projectId: string; workflow?: ModuleWorkflow | null; editable: boolean;
  openDiagram: () => void; save: (change: SampleEndpointEdit) => Promise<ModuleState>;
}) {
  const [selected, select] = useState<{ workflowId: string; object: Selection | null }>();
  const [result, setResult] = useState<{ hash: string; change: SampleEndpointEdit; study?: Snapshot; error?: string }>();
  const [saving, setSaving] = useState(false);
  const [inspectorVersion, resetInspector] = useState(0);
  const requestNumber = useRef(0);
  const snapshot = workflow?.snapshot;
  const draftHash = workflow?.draftHash;
  if (workflow?.kind !== 'electrical-sample' || !snapshot || !draftHash) return null;
  const { id: workflowId, revisionId: expectedRevisionId } = workflow;
  const preview = result?.hash === draftHash ? result : undefined;
  const study = preview?.study ?? snapshot;
  const selection = selected?.workflowId === workflowId ? selected.object : null;
  const checking = !!preview && !preview.study && !preview.error;
  const choose = (object: Selection | null) => select({ workflowId, object });

  function cancelPreview() {
    requestNumber.current++;
    setResult(undefined);
  }

  function check(operation: Operation) {
    if (!editable || operation.kind !== 'set_endpoint' || !draftHash) return;
    const change = { projectId, workflowId, expectedRevisionId, draftHash, operation };
    const sequence = ++requestNumber.current;
    setResult({ hash: draftHash, change });
    void request('studio_preview_sample_endpoint', change).then(
      (study) => { if (sequence === requestNumber.current) setResult({ hash: draftHash, change, study }); },
      (failure) => { if (sequence === requestNumber.current) setResult({ hash: draftHash, change, error: errorMessage(failure) }); },
    );
  }

  async function apply(operation: Operation) {
    if (!preview?.study || !editable || saving || operation.kind !== 'set_endpoint') return;
    const verified = preview.change.operation;
    if (verified.connectionId !== operation.connectionId || verified.end !== operation.end ||
        verified.portId !== operation.portId) return;
    setSaving(true);
    try {
      await save(preview.change);
      cancelPreview();
    } catch (failure) { setResult({ ...preview, error: errorMessage(failure) }); }
    finally { setSaving(false); }
  }

  const status = checking ? 'Đang kiểm tra đấu nối…' : preview?.study ? 'Kết quả xem trước' : 'Kết quả bản đang lưu';
  const notice = <><p className="subtle" role="status">{status}</p>
    {preview?.error && <p className="module-error" role="alert">{preview.error}</p>}</>;
  return {
    bom: workflow.netlist && <ElectricalBom netlist={workflow.netlist} bomCsv={workflow.bomCsv}
      selection={selection} choose={choose} />,
    diagram: <div className="electrical-sample">
      <ElectricalDiagram study={study} selection={selection} choose={choose} provisional={null} layout="diagram" />
      <div className="electrical-sample-inspector">{notice}
        <label>Chọn dây
          <select value={selection?.kind === 'connection' ? selection.id : ''} onChange={(event) => {
            choose(event.target.value ? { kind: 'connection', id: event.target.value } : null);
          }}>
            <option value="">Chọn trên sơ đồ</option>
            {study.connections.map((wire) => <option value={wire.id} key={wire.id}>{wire.label}</option>)}
          </select>
        </label>
        {!!preview && editable && <button className="button quiet" type="button" disabled={saving}
          onClick={() => { cancelPreview(); resetInspector((value) => value + 1); }}>Hủy xem trước</button>}
        <RouteInspector key={draftHash + ':' + inspectorVersion} study={snapshot} candidate={preview?.study ?? null} selection={selection}
          busy={!editable || saving} apply={apply} preview={check} cancelPreview={cancelPreview}
          previewing={checking} validated={preview?.study ? preview.change.operation : null} />
      </div>
    </div>,
    issues: <>{notice}<ElectricalRules rules={study.electricalRules} />
      <ul className="module-issues">{study.issues.map((issue) => {
        const target = entitySelection(study, issue.entityId);
        const object = target?.kind === 'connection' || !issue.portId
          ? target : entitySelection(study, issue.portId) ?? target;
        return <li key={issue.id}><button type="button" className="button quiet" disabled={!object}
          onClick={() => { choose(object); openDiagram(); }}>{issue.ruleId} · {issue.message}</button></li>;
      })}</ul></>,
  };
}
