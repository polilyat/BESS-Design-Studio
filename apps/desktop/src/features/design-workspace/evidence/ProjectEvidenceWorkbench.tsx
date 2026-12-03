import { useState, type ReactNode } from 'react';
import { ArrowLeft, MessageSquare } from 'lucide-react';
import type { Project, Snapshot, WorkspaceCall } from '../contracts';
import type { EvidenceSelection, TwinContext } from './contracts';
import { readingText } from './helpers';
import { SourcesViewer } from './SourcesViewer';
import { TwinViewer } from './TwinViewer';
import { TwinSampleExport } from './TwinSampleExport';
import './evidence.css';

export function ProjectEvidenceWorkbench({project,snapshot,call,mode,selection,onBack,chat}:{
  project:Project;snapshot:Snapshot;call:WorkspaceCall;mode:'twin'|'sources';selection?:EvidenceSelection|null;
  onBack:()=>void;chat:ReactNode;
}) {
  const [context,setContext]=useState<TwinContext|null>(null);
  const [sourceAsset,setSourceAsset]=useState<string|null>(null);
  const canEdit=project.role!=='viewer';
  const title=mode==='twin'?'Digital twin':'Nguồn kỹ thuật';
  return <main className="rs-workbench ev-workbench" aria-label={title}>
    <header className="rs-command"><button type="button" className="button" onClick={onBack}><ArrowLeft size={15}/>Workspace</button><h1>{title}</h1></header>
    <div className="rs-meta"><strong>{project.title}</strong><span>Hồ sơ {snapshot.revision} · thiết kế {snapshot.designRevision} · CAD {snapshot.cadRevision}</span></div>
    <div className="rs-columns">
      <div className="ev-canvas">{mode==='twin'
        ? <TwinViewer key={project.id} snapshot={snapshot} call={call} selection={selection} canEdit={canEdit} onContext={setContext}/>
        : <SourcesViewer key={project.id} snapshot={snapshot} call={call} assetIds={selection?[selection.id]:[]} canEdit={canEdit}/>}</div>
      <aside className="rs-chat" aria-label="Chat cạnh viewer">
        <header><MessageSquare size={17}/><h2>Chat</h2></header>
        <section className="ev-chat-context" aria-label="Ngữ cảnh kỹ thuật" aria-live="polite">
          <strong>{mode==='twin'&&context?context.binding.assetId:selection?.id??project.title}</strong>
          {mode==='twin'&&context&&<>
            <p>{context.binding.sensorId} · <time dateTime={context.frame.timestamp}>{context.frame.timestamp}</time></p>
            <p>{readingText(context.frame.measurements[context.binding.sensorId],context.binding.unit)}</p>
            <small>Thiết kế {context.replay.designRevision} · CAD {context.replay.cadRevision}</small>
            <small>{context.replay.sourceKind==='synthetic'?'Dữ liệu minh họa':context.replay.measurementSource}</small>
          </>}
        </section>
        {mode==='twin'&&context&&<>
          <TwinSampleExport projectId={project.id} revision={snapshot.revision} call={call} context={context}/>
          <button type="button" className="button" aria-expanded={sourceAsset===context.binding.assetId}
            onClick={()=>setSourceAsset(sourceAsset===context.binding.assetId?null:context.binding.assetId)}>
            Nguồn của {context.binding.assetId}
          </button>
          {sourceAsset===context.binding.assetId&&<SourcesViewer key={sourceAsset} snapshot={snapshot} call={call}
            assetIds={[sourceAsset]} canEdit={false} focusVersion={context.replay.sourceVersionId??undefined}/>}
        </>}
        {chat}
      </aside>
    </div>
  </main>;
}
